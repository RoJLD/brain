"""The cockpit's slow reads, each at its own cadence (wi-brain-tui-probe-cadence; docs/cockpit.md): a mixin of
brain.cockpit's Cockpit.

  stacks    the stacks and the code index      a fifth of ``--probe`` (1 min at the default 5)
  alerts    the alerts, the main checkouts     ``--probe``
  denials   the transcripts' denied calls      ``--probe``
  machine   this machine's dependency probes, the branch's impact   ``--probe``
  audit     the audit's findings               three times ``--probe`` (15 min)
  digest    the journals' last day             when a journal changes, or another day starts

``r``, ``--once`` and a scope never probed read every source. Each project is measured on its own and shown as soon as it
is, and between two projects a picked scope stops the run: what was not measured stays due. What was measured is kept in
``<BRAIN_HOME>/cache/cockpit-probes.json``, so that the next cockpit shows it at once with its age
(wi-brain-tui-first-paint), then measures again. Polling only: a file watch by the system would add a dependency for
ticks that cost some 20 ms.
"""

from __future__ import annotations

import json
import time
from datetime import date, datetime, timezone

from . import alerts, auditcache, paths, queue, stateio, status, transcript

SHARES = {"stacks": 0.2, "alerts": 1.0, "denials": 1.0, "machine": 1.0, "audit": 3.0}   # of --probe
SOURCES = ("denials", "machine", "stacks", "audit", "alerts", "digest")
BY_PROJECT = ("stacks", "audit", "alerts", "digest")
KEPT_V = 1
KEPT_MAX_S = 7 * 86400.0   # older than this, what was kept says nothing any more


def kept_file():
    return paths.brain_home() / "cache" / "cockpit-probes.json"


class Probing:
    """What :class:`brain.cockpit.Cockpit` measures at each probe."""

    def _probes_init(self) -> None:
        self.probes: dict[str, dict] = {}        # project -> what its last probe measured, and when
        self.measured: dict[str, dict] = {}      # project -> the same as read, which the alerts are computed from
        self.probed_src: dict[tuple, float] = {}  # (project or "", source) -> when it was last measured (monotonic)
        self.probe_every = 300.0                 # --probe: each source's share of it (SHARES)
        self.journal_sigs: dict[str, tuple] = {}
        self.cost = {"tick": None, "probe": None, "sources": ()}   # seconds, of the last of each
        self.interrupted = lambda: False         # the app's: a scope was picked, the run stops between two projects

    def _source_due(self, project: str, source: str) -> float:
        """Seconds before ``source`` is due again for ``project``; 0 when it is, or was never measured."""
        at = self.probed_src.get((project, source))
        return 0.0 if at is None else max(0.0, at + self.probe_every * SHARES[source] - time.monotonic())

    def _digest_sig(self, p) -> tuple:
        from .cockpit import signature
        return (date.today().isoformat(), signature([j for j in p.journals if j.is_file()]))

    def _digest_due(self, p) -> bool:
        return self.journal_sigs.get(p.name) != self._digest_sig(p)

    def sources_due(self) -> set[str]:
        """The sources whose turn came, for a project of the scope (or for the machine)."""
        out = {s for s in SHARES if any(not self._source_due(n, s) for n in self._names_of(s))}
        return out | ({"digest"} if any(self._digest_due(p) for p in self.found) else set())

    def due_in(self) -> float:
        """Seconds before the next source is due."""
        return min((self._source_due(n, s) for s in SHARES for n in self._names_of(s)), default=self.probe_every)

    def _names_of(self, source: str) -> list[str]:
        return [p.name for p in self.found] if source in BY_PROJECT else [""]

    def needs_probe(self) -> bool:
        """A project in scope that no probe measured yet."""
        return any((p.name, "alerts") not in self.probed_src for p in self.found)

    def probe(self, now: datetime | None = None, sources: set[str] | None = None) -> None:
        """The slow panels, by source (None: every one, for every project of the scope); a source that is not asked keeps
        what it last measured. The alerts come from what was measured (as brain status and brain alerts compute them) and
        the scheduler, read once."""
        from . import depprobes
        from .cockpit import branch_impact
        now, started, found = now or datetime.now(timezone.utc), time.perf_counter(), self.found
        every = sources is None
        want = set(SOURCES) if every else set(sources)
        if "denials" in want:
            self.progress = {"what": "the denied calls", "n": 0, "total": len(found)}
            self.scanned = queue.scan(queue.DAYS)
            self._stamp("", "denials")
        if "machine" in want:
            self.progress = {"what": "the dependency probes", "n": 0, "total": 1}
            self.dep_probes = depprobes.run()   # first: the brain's alerts below read this run
        todo = [(p, s) for p in found for s in [self._todo(p, want, every)] if s]
        ctx = self._context(found) if any(s & {"stacks", "alerts"} for _, s in todo) else None
        for i, (p, mine) in enumerate(todo, 1):
            if self.interrupted():   # the scope picked meanwhile comes first; the rest stays due
                break
            self.progress = {"what": p.name, "n": i, "total": len(todo)}
            self._between()
            self._measure(p, mine, ctx, transcript.iso(now))
        if "machine" in want and not self.interrupted():
            self.progress = {"what": "the branch's impact", "n": 0, "total": 1}
            self.impact = branch_impact(self.here, self.root)
            self._stamp("", "machine")
        self._probed_panels(now)
        if "denials" in want:
            self._set(queue=self._queue())
        self.cost.update(probe=time.perf_counter() - started, sources=tuple(s for s in SOURCES if s in want))

    def _todo(self, p, want: set[str], every: bool) -> set[str]:
        """The sources of ``want`` to measure for ``p``: all of them, or those due; a project never measured, every one."""
        if every or p.name not in self.measured:
            return set(BY_PROJECT)
        return {s for s in want if s in SHARES and s in BY_PROJECT and not self._source_due(p.name, s)} | (
            {"digest"} if "digest" in want and self._digest_due(p) else set())

    def _context(self, found) -> tuple:
        """What every project's measure reads once: the stacks, the code index, the main checkouts, the scheduler."""
        stack_reg, index = status._probes(self.root, False)
        return (stack_reg, index, alerts.checkouts(self.root), alerts.read_scheduler(status._alert_configs(found)),
                alerts.state_load())

    def _measure(self, p, sources: set[str], ctx: tuple | None, at: str) -> None:
        from .cockpit import AUDIT_TOP, digest_of
        old = self.probes.get(p.name) or {}
        m = self.measured.setdefault(p.name, {})
        if "audit" in sources:
            m["audit"] = status.audit_of(p, detail=AUDIT_TOP)
            auditcache.write(p, m["audit"])
        if "alerts" in sources:
            stack_reg, index, scope, sched, last = ctx
            m.update(status.probed(p, stack_reg, index, scope))
        elif "stacks" in sources:
            m.update(status.states_of(p, ctx[0], ctx[1]))
        if sources & {"alerts", "stacks"}:
            self._last_ok(p.name, m, at)
        new = dict(old)
        if "alerts" in sources:
            new["alerts"] = {"project": p.name, **status.alerts_of(p, m, stack_reg, sched, last)}
        if "audit" in sources:
            new["audit"] = {"project": p.name, **m["audit"]}
        if sources & {"alerts", "stacks"}:
            new["health"] = {"project": p.name, "stacks": m["stacks"], "code_index": m["code_index"]}
        if "digest" in sources:
            self.journal_sigs[p.name] = self._digest_sig(p)
            new["digest"] = digest_of(p)
        if "alerts" in sources or "at" not in new:
            new["at"] = at   # the age shown is the alerts'
        self.probes[p.name] = new
        for s in sources | ({"stacks"} if "alerts" in sources else set()):
            self._stamp(p.name, s)

    def _stamp(self, project: str, source: str) -> None:
        self.probed_src[(project, source)] = time.monotonic()

    # --- kept on disk ---

    def restore(self) -> bool:
        """What the last cockpit of this machine measured, shown until it is measured again (the interactive cockpit:
        ``--once`` and ``--json`` print what this run measured and nothing else)."""
        got = stateio.load(kept_file(), known=KEPT_V, aside=False)
        if got.status != "ok" or got.data.get("root") != str(self.root or ""):
            return False
        now = datetime.now(timezone.utc)
        for name, m in (got.data.get("probes") or {}).items():
            at = status_time(m.get("at")) if isinstance(m, dict) else None
            if name in self.choices and at and (now - at).total_seconds() < KEPT_MAX_S \
                    and {"alerts", "audit", "health", "digest"} <= set(m):
                self.probes[name] = m
        self._probed_panels()
        return bool(self.probes)

    def keep(self) -> None:
        """Written once the probe is drawn; a write that fails changes nothing on screen."""
        try:
            stateio.write_atomic(kept_file(), json.dumps(
                {"v": KEPT_V, "root": str(self.root or ""), "probes": self.probes}, ensure_ascii=False) + "\n")
        except (OSError, TypeError, ValueError):
            pass


def status_time(text) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)

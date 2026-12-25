"""The rest of a pin PR's mechanical part, after the pin itself (wi-brain-pin-pr-one-pass, first slice; docs/release.md,
« 4. The pin and the machines »): what ``brain release pin vX.Y.Z --write`` runs once ``config.json`` and the shim are
at the tag, in this order, stopping at the first step that fails (brain.release.Step and apply, as ``brain release
prepare`` runs its own):

1. **features**: the statuses the release's changelog gives the brain's features (:func:`feature_moves`);
2. **adr**: the pin's ADR, « Engine pinned at vX.Y.Z », the facts filled, the judgement (why, what would reopen it, the
   target compatibility) written TODO;
3. **journal**: its journal entry, under the same title, with the Upgrade steps left to make;
4. **sync**: ``brain sync --offline``, which renders everything the pin and the steps before it move: the plugins, the
   agents' files, the graph's views, FEATURES.md and docs/reference/ once the brain keeps it. It refuses an engine that
   is not the pin's: the command then stops there, and the tag's engine resumes it.

Nothing records the progress: each step reads on disk whether it is done, so the same command resumes an interrupted
run, and says from where. A log's entry counts as written when its title says « pinned at vX.Y.Z »: keep those words
when you complete it. The statuses are settled once the pin's record is written: a status the review lowers after that
stands. A pin the default branch holds already gets no status and no record: only the views are rendered again.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass, field

from .release import PinPlan, ReleaseError, Runner, Step, apply

RUNNER: Runner = subprocess.run
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*[A-Za-z0-9]")   # an item's id in the changelog's prose
HEADING = re.compile(r"^## (\d+\.\d+\.\d+) — [^—]* — (.+)$")
WARNING = re.compile(r"^(?:brain: )?(?:warning|note): ")


@dataclass
class Moves:
    """What the release's changelog says of the brain's features."""
    to_set: list[tuple[str, str, str]] = field(default_factory=list)   # (feature, its status, its new one)
    left: list[str] = field(default_factory=list)                      # named, not moved, and why


def _moving(p: PinPlan) -> bool:
    """The branch moves the pin: its default branch holds an earlier one."""
    return bool(p.base) and p.base != p.tag


def _project(p: PinPlan):
    from . import resume
    return resume.project_for(p.root)


def _store(p: PinPlan):
    """The brain's first graph store, None when it has none."""
    from . import projects
    store = projects.stores_of(_project(p))[0]
    return store if (store / "schema.yaml").is_file() else None


def feature_moves(p: PinPlan) -> Moves:
    """The statuses of the features the release delivers. A feature counts when the changelog's sections after the old
    pin name an item that ``delivers`` it, or give its status (``feat-x: have``). Its items decide: all done, ``have``;
    one named and done with others left, ``partial``. As for a merged PR (brain.features.refusal), a status never goes
    down and only the repo that delivers the feature speaks for it; a ``no`` is the owner's."""
    from . import features, graph
    store, out = _store(p), Moves()
    if store is None or not p.lines or not features.has_type(graph.load_schema(store)):
        return out
    m = features.load_store(store, coverage=False)
    text = "\n".join(p.lines)
    named, said = set(TOKEN.findall(text)), dict(features.named(text))
    delivers = features.delivering(store, m.features)
    for fid, node in sorted(m.features.items()):
        old = str(node.get("status") or "")
        items = {i: str((m.nodes.get(i) or {}).get("status") or "?") for t, i in m.into.get(fid, []) if t == "delivers"}
        items = {i: s for i, s in items.items() if s != "dropped"}
        if old in ("have", "no") or not (fid in said or named & set(items)):
            continue
        still = [f"{i} {s}" for i, s in sorted(items.items()) if s != "done"]
        new = said.get(fid) or ("have" if not still else
                                "partial" if any(items[i] == "done" for i in named & set(items)) else old)
        why = features.refusal(delivers[fid], old, p.repo.rsplit("/", 1)[-1], new)
        if why:
            out.left.append(f"{fid} stays {old}: {why}")
        elif new != old:
            out.to_set.append((fid, old, new))
        else:
            out.left.append(f"{fid} stays {old}: {', '.join(still) or 'the changelog says so'}")
    return out


def _title(p: PinPlan) -> str:
    return f"Engine pinned at {p.tag}"


def _recorded(p: PinPlan, log, kind: str) -> bool | None:
    """Whether the decision log or the journal holds the pin's entry; None when there is no such log."""
    from . import notes
    if log is None or not (log.is_file() or notes.fragmented(log)):
        return None
    pinned = re.compile(rf"\bpinned at {re.escape(p.tag)}(?!\d|\.\d)", re.I)
    return any(pinned.search(s["title"]) for s in notes.log_sections(log, kind))


def _themes(p: PinPlan) -> str:
    found = [m for m in map(HEADING.match, p.lines or []) if m]
    return "; ".join(f"{m.group(1)}, « {m.group(2).strip()} »" for m in found)


def _features_step(p: PinPlan, settled: bool) -> Step:
    if p.lines is None:
        return Step("features", f"skip     features: {p.upgrade_note}; set their statuses by hand (brain features "
                                "set)", "skip")
    moves = feature_moves(p)
    shown = ", ".join(f"{f} {old} -> {new}" for f, old, new in moves.to_set)
    left = "".join(f"\n  left   {x}" for x in moves.left)
    if settled:
        return Step("features", "same     features: settled, the pin's record is written"
                    + (f" (the changelog would say {shown})" if shown else ""), "same")
    if not shown:
        return Step("features", f"same     features: no status to set from the changelog{left}", "same")

    def write() -> str:
        from . import features, graph
        store = _store(p)
        try:
            for fid, _, new in moves.to_set:
                features.set_feature(store, fid, [f"status={new}"])
        except (features.FeatureError, graph.GraphError) as exc:
            raise ValueError(str(exc)) from exc
        return ""
    return Step("features", f"edit     features: {shown}{left}", call=write)


def _adr_step(p: PinPlan, brain: list[str]) -> Step:
    themes = _themes(p)
    context = f"{p.tag} is released and signed; the brain ran {p.base}." + (f" It brings {themes}." if themes else "")
    decision = (f"`engine.pin` moves from {p.base} to {p.tag}. TODO: the keys turned on and the stores declared in the "
                "same PR.")
    return Step("adr", f"run      adr: « {_title(p)} », its why, revisit and target compatibility left TODO",
                argv=[*brain, "adr", "new", _title(p), "--context", context, "--decision", decision, "--scope",
                      "the engine this brain runs, on every machine, until its next pin"])


def _journal_step(p: PinPlan, journal) -> Step:
    themes = _themes(p)
    lines = [f"{p.tag} pinned here, from {p.base}" + (f": {themes}." if themes else "."),
             *(f"Upgrade step to make: {s}" for s in p.upgrade),
             "TODO: what the owner runs next, in order."]

    def write() -> str:
        from . import notes
        try:
            notes.journal_add(journal, lines, title=_title(p))
        except notes.NotesError as exc:
            raise ValueError(str(exc)) from exc
        return ""
    return Step("journal", f"edit     journal: « {_title(p)} », what the owner runs next left TODO", call=write)


def _record_steps(p: PinPlan, brain: list[str]) -> list[Step]:
    project = _project(p)
    has_adr = _recorded(p, project.decisions, "adr")
    has_entry = _recorded(p, project.journal, "journal")
    out = [_features_step(p, bool(has_adr if has_adr is not None else has_entry))]
    for name, has, make in (("adr", has_adr, lambda: _adr_step(p, brain)),
                            ("journal", has_entry, lambda: _journal_step(p, project.journal))):
        if has is None:
            out.append(Step(name, f"skip     {name}: the brain keeps none", "skip"))
        else:
            out.append(Step(name, f"same     {name}: it says « pinned at {p.tag} »", "same") if has else make())
    return out


def steps(p: PinPlan, runner: Runner | None = None, brain: list[str] | None = None) -> list[Step]:
    """The steps after the pin, each with its state on disk: todo, same (done) or skip (nothing here for it).
    ReleaseError when the store or a log does not read."""
    from . import features, graph, notes, skew
    brain = [*(brain or [sys.executable, "-m", "brain"]), "--root", str(p.root)]
    if _store(p) is None:
        why = "the brain has no graph store"
        return [Step(n, f"skip     {n}: {why}", "skip") for n in ("features", "adr", "journal", "sync")]
    if _moving(p):
        try:
            out = _record_steps(p, brain)
        except (features.FeatureError, graph.GraphError, notes.NotesError, graph._yaml().YAMLError) as exc:
            raise ReleaseError(f"the brain's store or logs do not read: {exc} (nothing written)") from exc
    else:
        why = f"the default branch holds {p.tag} already" if p.base else "the pin this branch left cannot be read"
        out = [Step(n, f"skip     {n}: {why}", "skip") for n in ("features", "adr", "journal")]
    off = skew.problems(p.tag, skew.running())
    out.append(Step("sync", "run      sync: brain sync --offline (the plugins, the agents' files, the views, "
                            "docs/reference/ once kept)"
                    + (f"; it will refuse this engine: {'; '.join(off)}" if off else ""),
                    argv=[*brain, "sync", "--offline"]))
    return out


def resumed(p: PinPlan, todo: list[Step]) -> str:
    """Where an interrupted run stopped, '' when this is the first one or nothing is left: config.json is at the tag,
    the default branch is not."""
    first = next((s.name for s in todo if s.state == "todo"), "")
    return f"resume   from {first}: the steps before it are done" if first and _moving(p) and p.prev == p.tag else ""


def _say(row: dict) -> None:
    """One step's outcome as it ends: a failure with its output, else the warnings it gave."""
    print(f"{row['step']:<9}{row['outcome']}", flush=True)
    text = row.get("output") or ""
    if not row["outcome"].startswith("failed"):
        text = "\n".join(x for x in text.splitlines() if WARNING.match(x))
    if text:
        print("  " + text.replace("\n", "\n  "))


def run(p: PinPlan, todo: list[Step], runner: Runner | None = None) -> int:
    """The steps run in order, each said as it ends; 1 when one failed, with where the run stopped. The brain's own
    config.json is the one they read, whatever $BRAIN_CONFIG names here."""
    env = {**os.environ, "BRAIN_CONFIG": str(p.file)}
    rows = apply(p.root, todo, runner or RUNNER, env=env, say=_say)
    stopped = next((r["step"] for r in rows if r["outcome"].startswith("failed")), "")
    if stopped:
        print(f"stopped  at {stopped}: once its reason is dealt with, the same command resumes there")
    return 1 if stopped else 0

"""The brain's loops as data (wi-brain-loops-view; LC-9 of spec-brain-product-lifecycle §3.9, GE-2 of
spec-brain-graph-engineering §3.2; docs/loops.md).

A brain's root holds ``loops.yaml`` (``schemas/loops.schema.json``): every loop it runs, at each time scale (micro in
a session, meso between items, macro over the week, the era, the lifecycle stage), with what starts it (a trigger or
a period), its owner, its budget, its stop condition, what it may do and its last run::

  v: 1
  loops:
    - id: weekly-digest
      what: the week's digest, sent on Monday
      scale: macro
      period: 1w
      owner: the alerts pass
      budget: {usd: 0.5}
      stop: one digest per week; none when nothing changed
      may: propose
      last_run: 2026-12-07
      runs_in: brain digest --send (a scheduled command)

``may`` is ``propose`` (a PR, a DDR, a message: never a write of its own) or ``gesture`` (the one gesture the owner
decided in advance: ``gesture`` names it, ``decided_by`` the ADR). No loop writes the graph by itself. A loop that
optimises adds the measured-loop contract (GE-2): ``metric`` (name, direction), ``evaluator`` (what, a pinned
``sha``, outside its surface), ``surface``, ``keep``, ``pattern`` (one of Building effective agents' five) and its
``trial_log``.

The loops stay code (skills, scheduled commands, workflow scripts: ``runs_in`` points at it); this module only reads
the file, judges it and renders it. There is no runner: ``brain loop run`` waits until two loops use the contract.

- :func:`read` loads and judges the file: an error for a loop without a stop condition or a budget (one limit at
  least), without a trigger or a period, a ``gesture`` loop without ``gesture`` and ``decided_by``, a duplicate id or
  a schema error; an unknown key is a note in read mode (kept) and an error in strict mode (CI); a ``v`` above
  :data:`FORMAT` leaves the file unread, with a warning ("brain update").
- :func:`missed` lists the macro loops whose last run is older than :data:`MISSED` periods: ``brain loops``,
  ``brain check`` (a warning) and ``brain alerts`` (source ``loop``) say them.
- :func:`view` renders ``notes/loops_graph.md``, written by ``brain loops --write`` and ``brain sync``; ``brain
  check`` names it when stale. It shows dates, never ages, so it changes only when the file does.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import graph, schema

FILE = "loops.yaml"
VIEW = "notes/loops_graph.md"
WRITER = "brain loops --write"
FORMAT = 1
SCALES = ("micro", "meso", "macro", "era", "stage")
LIMITS = ("usd", "tokens", "minutes", "trials")
MISSED = 2   # LC-9: a macro loop alerts once it missed two periods
PERIOD_RE = re.compile(r"^([1-9][0-9]*)(m|h|d|w)$")
UNITS = {"m": 60, "h": 3600, "d": 86400, "w": 604800}
# a last_run as the schema accepts it: a day, then an optional time, seconds, fraction and offset
WHEN_RE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})(?:[T ]([0-9]{2}):([0-9]{2})(?::([0-9]{2})(?:\.([0-9]+))?)?"
                     r"(Z|[+-][0-9]{2}:?[0-9]{2})?)?")


@dataclass
class Report:
    """What :func:`read` found: the loops (the file's mappings, unknown keys kept), the errors that make ``brain
    check`` fail, the warnings and notes, and whether the file is there."""
    loops: list[dict] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    present: bool = False


def applies(root: Path) -> bool:
    """Whether ``root`` holds a loops file."""
    return (root / FILE).is_file()


def period_seconds(text) -> int | None:
    """The seconds of a period (``15m``, ``1d``, ``1w``); None when it is not one."""
    m = PERIOD_RE.match(str(text or "").strip())
    return int(m.group(1)) * UNITS[m.group(2)] if m else None


def last_run(text) -> datetime | None:
    """The time of a ``last_run`` (a day: its start, UTC; a time without an offset: UTC); None when it is not a real
    day or time. Parsed here, every form the schema accepts (an offset with or without its colon, a fraction of any
    length), alike on every Python the engine supports: 3.10's ``datetime.fromisoformat`` refuses some of them."""
    raw = text.isoformat() if isinstance(text, (date, datetime)) else str(text or "").strip()
    m = WHEN_RE.fullmatch(raw)
    if not m:
        return None
    y, mo, d, h, mi, s, frac, off = m.groups()
    try:
        tz = timezone.utc
        if off and off != "Z":
            sign = 1 if off[0] == "+" else -1
            tz = timezone(sign * timedelta(hours=int(off[1:3]), minutes=int(off[-2:])))
        return datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0), int(s or 0),
                        int((frac or "0")[:6].ljust(6, "0")), tzinfo=tz)
    except ValueError:   # 2026-02-30, 25:00, an offset of a day or more
        return None


def _label(loop: dict, i: int) -> str:
    lid = loop.get("id")
    return f"loop {lid}" if isinstance(lid, str) and lid else f"loops[{i}]"


def problems(loop: dict, i: int = 0) -> list[str]:
    """The rules a schema cannot say, for one loop: its stop condition, its budget, what starts it, a gesture's
    decision."""
    out, who = [], _label(loop, i)
    stop = loop.get("stop")
    if not (isinstance(stop, str) and stop.strip()):
        out.append(f"{who}: no stop condition (stop): a loop says when it stops (docs/loops.md)")
    budget = loop.get("budget")
    if not (isinstance(budget, dict) and any(budget.get(k) is not None for k in LIMITS)):
        out.append(f"{who}: no budget (budget: one of {', '.join(LIMITS)} at least): a loop says what it may spend "
                   "(docs/loops.md)")
    if not loop.get("trigger") and not loop.get("period"):
        out.append(f"{who}: neither a trigger nor a period: say what starts it")
    if isinstance(loop.get("last_run"), str) and WHEN_RE.fullmatch(loop["last_run"]) and \
            last_run(loop["last_run"]) is None:   # the schema's form, but no such day or time: the alert would go blind
        out.append(f"{who}: last_run {loop['last_run']!r} is not a real day or time")
    if loop.get("may") == "gesture":
        for key, what in (("gesture", "the gesture it applies"), ("decided_by", "the ADR that decided it")):
            if not loop.get(key):
                out.append(f"{who}: may: gesture without {key} ({what}): a loop applies only a gesture the owner "
                           "decided in advance, else it proposes")
    return out


LEFT_UNREAD = "(its loops are left unread)"


def judge(data, strict: bool | None = None) -> Report:
    """The report of a loops file's data (:func:`read` without the file)."""
    rep = Report(present=True)
    if not isinstance(data, dict):
        rep.errors.append(f"{FILE}: expected a mapping with v and loops, got {type(data).__name__}")
        return rep
    refused = schema.newer(FILE, data.get("v"), FORMAT)
    if refused:   # a newer brain's file: its meaning may have changed, so none of it is read
        rep.warnings.append(f"{refused} {LEFT_UNREAD}")
        return rep
    data = _texts(data)
    _schema_findings(data, schema.mode() == schema.STRICT if strict is None else strict, rep)
    rows = data.get("loops") if isinstance(data.get("loops"), list) else []
    rep.loops = [lp for lp in rows if isinstance(lp, dict)]   # another entry: the schema said it
    rep.errors += _rule_errors(rows, rep.loops)
    return rep


def _schema_findings(data: dict, strict: bool, rep: Report) -> None:
    """The schema's errors into ``rep``; an unknown key an error when ``strict``, else a note (kept)."""
    errors, unknown = schema.validate("loops", data, schema.READ)
    rep.errors += [f"{FILE}: {_where(e)}" for e in errors]
    for u in unknown:
        rep.errors += schema.tolerate(f"{FILE}: {_where(u)}", strict, rep.warnings)


def _where(message: str) -> str:
    """A schema message without the schema's own name in front (``loops.loops[0].stop: ...`` -> ``loops[0].stop:
    ...``; ``loops: missing 'v'`` -> ``missing 'v'``)."""
    return message.removeprefix("loops").lstrip(".:").lstrip()


def _rule_errors(rows: list, loops: list[dict]) -> list[str]:
    """Each loop's :func:`problems` (indexed in ``rows``), then the ids used twice."""
    out = [f"{FILE}: {p}" for i, loop in enumerate(rows) if isinstance(loop, dict) for p in problems(loop, i)]
    ids = [lp["id"] for lp in loops if isinstance(lp.get("id"), str)]
    return out + [f"{FILE}: loop {lid}: its id is used twice" for lid in sorted({x for x in ids if ids.count(x) > 1})]


def _texts(data: dict) -> dict:
    """``data`` with each loop's ``last_run`` as text: YAML reads an unquoted day or time as a date, the schema a
    string."""
    if not isinstance(data.get("loops"), list):
        return data
    return {**data, "loops": [{**lp, "last_run": _day(lp["last_run"])}
                              if isinstance(lp, dict) and isinstance(lp.get("last_run"), (date, datetime))
                              else lp for lp in data["loops"]]}


def read(root: Path, strict: bool | None = None) -> Report:
    """Load and judge ``root``'s loops file; an empty report when there is none."""
    f = root / FILE
    if not f.is_file():
        return Report()
    try:
        data = graph.load_yaml_file(f)
    except (OSError, ValueError, OverflowError, RecursionError, graph._yaml().YAMLError) as exc:   # said, never a
        # crash: an impossible date (last_run: 2026-02-30) is PyYAML's ValueError, not a YAMLError
        return Report(errors=[f"{FILE}: unreadable YAML: {' '.join(str(exc).split())}"], present=True)
    return judge(data, strict)


def missed(loops: list[dict], now: datetime | None = None) -> list[dict]:
    """The macro loops whose last run is :data:`MISSED` periods old or more: one row each (``key`` ``loop:<id>``,
    ``subject``, ``periods``, ``message``). A loop without a period or a readable last run is not watched."""
    now = now or datetime.now(timezone.utc)
    out = []
    for loop in loops:
        if loop.get("scale") != "macro":
            continue
        secs, last = period_seconds(loop.get("period")), last_run(loop.get("last_run"))
        if not secs or last is None:
            continue
        periods = int((now - last).total_seconds() // secs)
        if periods >= MISSED:
            lid = str(loop.get("id") or "?")
            out.append({"key": f"loop:{lid}", "subject": lid, "periods": periods,
                        "message": f"macro loop {lid} missed {periods} periods of {loop['period']} (last run "
                                   f"{_day(loop.get('last_run'))}): run it, or record its last run in {FILE}"})
    return out


def check_store(root: Path, name: str, stale) -> int:
    """``brain check``'s step for ``root``'s loops file: its lines printed, its view added to ``stale``
    (brain.views.Stale) when it differs; 1 on an error."""
    if not applies(root):
        return 0
    lines, rc = check_lines(root)
    for line in lines:
        print(line)
    if view_stale(root, name):
        stale.add(VIEW, f"brain sync (or {WRITER})")
    return rc


def sync_lines(root: Path, name: str) -> list[str]:
    """``brain sync``'s step: the view written when the file is there, readable by this engine (:func:`owned`), and
    the view differs; the line it prints."""
    return [f"view: {VIEW} written"] if owned(root) and write_view(root, name) else []


def owned(root: Path) -> bool:
    """Whether ``root``'s loops file is there and not a newer brain's (a higher ``v``): that brain's view is left as
    it wrote it, neither rewritten nor called stale."""
    if not applies(root):
        return False
    try:
        data = graph.load_yaml_file(root / FILE)
    except (OSError, ValueError, OverflowError, RecursionError, graph._yaml().YAMLError):
        return True   # unreadable: brain check says why; the view says it too
    return not (isinstance(data, dict) and schema.newer(FILE, data.get("v"), FORMAT))


def check_lines(root: Path) -> tuple[list[str], int]:
    """``brain check``'s lines for ``root``'s loops file and its exit (1 on an error)."""
    rep = read(root)
    if not rep.present:
        return [], 0
    lines = [f"error: {e}" for e in rep.errors] + [f"warning: {w}" for w in rep.warnings]
    lines += [f"warning: {r['message']}" for r in missed(rep.loops)]
    return lines, 1 if rep.errors else 0


# --- the view ---

def _day(v) -> str:
    return v.isoformat() if isinstance(v, (date, datetime)) else str(v or "")


def _cell(v) -> str:
    text = " ".join(_day(v).split()) if not isinstance(v, (list, tuple)) else ", ".join(" ".join(str(x).split())
                                                                                         for x in v)
    return (text or "-").replace("\\", "\\\\").replace("|", "\\|")


def _code(lid: str) -> str:
    """An id as a code cell, on one line and without a backquote or a bar."""
    return f"`{' '.join(lid.split()).replace('`', '').replace('|', '/')}`"


def _limits(b) -> str:
    if not isinstance(b, dict):
        return ""
    parts = [f"{b[k]} {k}" if k != "usd" else f"${b[k]}" for k in LIMITS if b.get(k) is not None]
    if isinstance(b.get("per_trial"), dict) and _limits(b["per_trial"]):
        parts.append(f"per trial {_limits(b['per_trial'])}")
    return ", ".join(parts)


def _start(loop: dict) -> str:
    bits = [f"every {loop['period']}" if loop.get("period") else "", str(loop.get("trigger") or "")]
    return "; ".join(b for b in bits if b)


def _may(loop: dict) -> str:
    if loop.get("may") != "gesture":
        return str(loop.get("may") or "")
    return f"gesture {loop.get('gesture') or '?'} ({loop.get('decided_by') or '?'})"


def _scale_table(scale: str, rows: list[dict]) -> list[str]:
    out = [f"## {scale.capitalize()} ({len(rows)})", "",
           "| Loop | What | Starts | Owner | Budget | Stop | May | Last run | Runs in |",
           "|---|---|---|---|---|---|---|---|---|"]
    out += [f"| {_code(lp['id'])} | {_cell(lp.get('what'))} | {_cell(_start(lp))} | {_cell(lp.get('owner'))} | "
            f"{_cell(_limits(lp.get('budget')))} | {_cell(lp.get('stop'))} | {_cell(_may(lp))} | "
            f"{_cell(lp.get('last_run'))} | {_cell(lp.get('runs_in'))} |" for lp in rows]
    return out + [""]


def _measured_row(lp: dict) -> str:
    m, ev = lp.get("metric"), lp.get("evaluator")
    metric = f"{m.get('name', '?')} ({m.get('direction', '?')})" if isinstance(m, dict) else m
    evaluator = ev if not isinstance(ev, dict) else (f"{ev.get('what', '?')} @ {ev['sha']}" if ev.get("sha")
                                                     else ev.get("what"))
    return (f"| {_code(lp['id'])} | {_cell(metric)} | {_cell(evaluator)} | {_cell(lp.get('surface'))} | "
            f"{_cell(lp.get('keep'))} | {_cell(lp.get('pattern'))} | {_cell(lp.get('trial_log'))} |")


def view(root: Path, name: str = "") -> str:
    """The loops as a board (``notes/loops_graph.md``): one table per scale, then the measured loops' contracts.
    Dates only, never ages: it changes only when the file does."""
    rep = read(root, strict=False)
    out = [f"# Loops — {name}" if name else "# Loops", "",
           f"GENERATED by `{WRITER}` (and `brain sync`) from `{FILE}`. Do not edit: change `{FILE}`. Each loop stays",
           "code (Runs in); no loop writes the graph by itself: it proposes, or applies the one gesture an ADR names.",
           f"A macro loop {MISSED} periods past its last run raises an alert (`brain loops`, `brain alerts`).", ""]
    if rep.errors or rep.warnings:
        out += [f"{len(rep.errors)} error(s) and {len(rep.warnings)} warning(s) in `{FILE}`: `brain loops --check`.",
                ""]
    loops = sorted((lp for lp in rep.loops if isinstance(lp.get("id"), str)), key=lambda lp: lp["id"])
    for scale in SCALES:
        rows = [lp for lp in loops if lp.get("scale") == scale]
        out += _scale_table(scale, rows) if rows else []
    measured = [lp for lp in loops if lp.get("metric")]
    if measured:
        out += [f"## Measured loops ({len(measured)})", "",
                "| Loop | Metric | Evaluator | Surface | Keep | Pattern | Trial log |", "|---|---|---|---|---|---|---|"]
        out += [_measured_row(lp) for lp in measured] + [""]
    return "\n".join(out + ([] if loops else ["No loop declared.", ""]))


def write_view(root: Path, name: str = "") -> bool:
    """Write ``notes/loops_graph.md``; whether it changed."""
    f = root / VIEW
    text = view(root, name)
    if f.is_file() and f.read_text(encoding="utf-8") == text:
        return False
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8", newline="\n")
    return True


def view_stale(root: Path, name: str = "") -> bool:
    """Whether the view differs from what :func:`write_view` would write (missing included), once the file exists
    and is not a newer brain's."""
    if not owned(root):
        return False
    f = root / VIEW
    return not f.is_file() or f.read_text(encoding="utf-8") != view(root, name)

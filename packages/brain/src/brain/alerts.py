"""Project alerts live in the Brain (wi-brain-project-alerts; the owner 2026-10-30, a project's ADR #92): each project's
alerts in its section of the cockpit (``brain status --project p``, ``brain alerts [--project p | --all]``), sent
through the notification channels (brain.notify) per level. Every source is read at zero token:

  scheduler  the Windows Task Scheduler's tasks under the folders a project declares (one PowerShell call per pass):
             missed passes against the task's cadence, killed, failed, disabled, a permanent task not running, and a
             task that ran without leaving its proof in the exec ledger (silent);
  ledger     the exec events of ``brain timed`` (brain.timing) as the proof of a task's runs, for a task the
             scheduler does not run (``tasks: {name: {every, ledger}}``); and a declared event path that is not read
             while no run of a task was (key ``events:unreadable:<path>``, info, then warn after a day;
             brain.alertdoubt), since such a task does not ring meanwhile;
  stack      a watched stack (``watch: true``) or a stack the project names under ``alerts: stacks:`` DOWN or STALE;
             the project's ``stacks:`` that cannot be read (key ``stacks:unreadable``, warn; brain.stackreads): none of
             its stacks is watched meanwhile, the other projects' are;
  code-index a repo of the project's code index STALE, NOT INDEXED, MISSING or unreadable;
  audit      the audit debt above the counts of the project's written audit view (notes/audit.md);
  events     the alert events of the project (kind ``alert`` of ``schemas/event.schema.json``: ``brain alerts raise |
             resolve`` and :func:`emit` write them to ``$BRAIN_HOME/ledger/alert-<yyyy-mm>.jsonl``; a project's own
             folders under ``alerts: events:`` hold the same lines), folded by key, and its error events (kind
             ``error``), open until a later successful run of their task or for ERROR_HOURS;
  file       the project's own Markdown alert files (a project's ``notes/alerts.md`` until its writers move to
             events: ``## <date> — <writer>`` then ``WARN|FAIL  source:key  message`` lines; each writer's latest
             block is open, for FILE_DAYS);
  engine     the engine's own errors (brain.selftime, ``ledger/engine/error-<yyyy-mm>.jsonl``): a hook or a command
             that caught the same exception ENGINE_FAILS (3) times in the last 24 hours, at level error for a hook
             (a guard that fails lets the call through) and warn for a command; and a hook Claude Code killed at its
             timeout in the last 24 hours, read from the transcripts' hook_cancelled entries (key
             ``hook-timeout:<script>[-<argument>]``, error for a guard and inject-rules, warn otherwise:
             :func:`hook_timeout_alerts`); carried by the brain's own project (the one named brain, or whose root
             is the personal brain).
  session    a master past 80 % of its budget that still has live children (the budget watch's master state,
             brain.budget; ST-4): warn, error from 90 %; carried as engine is.
  child      a child session stalled mid-lot (brain.childwatch, wi-brain-child-stalled-alert): not archived, silent
             CHILD_HOURS (3) or more, waiting on no one, with work unfinished (files modified, commits pushed nowhere,
             a PR open): key ``child:<id>``. Its process stopped (mid-turn, on an API error or a usage refusal, or no
             transcript here): error when commits or files are nowhere but in its folder, warn when its work is
             pushed; info when its turn ended cleanly. A folder git cannot read keeps the alert as last known;
             carried as engine is; probed, never with ``--quick``.
  probe      this machine's dependency probes (brain.depprobes, config.json ``probes``) that are not OK: key
             ``probe:<name>``, at the probe's level; carried as engine is. The pass (``brain alerts`` without
             ``--quick``) runs them; a view reads their last run.
  checkout   each main checkout of the project's repos (a worktree's: its main checkout) with modified or untracked
             files (``git --no-optional-locks status --porcelain``, CHECKOUT_TIMEOUT, CHECKOUT_IGNORED left out):
             warn, key ``checkout:<repo>``, naming the first files and the last session whose working folder it was
             (the ledger's SessionStart events); one git cannot read is info under the same key, or keeps its last
             known alert when it was dirty. One checkout spanned by several projects is read once and carried by
             one: the project whose root it is, else the first that lists it. Sessions write in worktrees: a file
             left in a main checkout trips the next pull or merge there (wi-brain-main-checkout-clean). Probed by
             ``brain alerts``, ``brain status`` and the cockpit's probe (brain.status.probed), never with
             ``--quick``.
  branch     each repo of the project with branches NOT merged into its default branch and idle config.json
             ``branches.idle_days`` (14) days or more (brain.branches, wi-brain-branch-health): warn, key
             ``branches:<repo>``, naming the oldest with their last commit and their PR (one gh call per such
             repo); git's refs as last fetched, no network otherwise. A repo several projects span is carried by the
             project whose root it is, else the first of the run, as a checkout is. Probed where the checkouts are, never with ``--quick``.
  premise    what ``brain sync`` would write and has not (brain.premiseeval, wi-brain-premise-evaluator): a checkable
             Assumption whose check now says another status (key ``premise:<id>``) and a met premise trigger not
             filed yet as a revisit DDR (key ``premise:<trigger key>``): info (TG-3: a decision goes to the queue,
             never a wake-up; ``levels: {premise: ...}`` otherwise). Read offline, nothing written; never with
             ``--quick``.
  sampler    the machine's sampler (``brain sample --tick``, brain.sampletick) installed on this machine and silent for
             a quarter of an hour of awake time (brain.schedule.watch_sampler): warn, key ``sampler:silent``, carried
             by the project that declares the schedule; a machine that only declares it is brain schedule list's to
             say. Read from a file, with ``--quick`` too.
  ready      an item free to start: its last prerequisite was met in the last 3 days, an engine change once the
             pinned release holds it (brain.ready, wi-brain-dependency-ready-alert): info, key ``ready:<item>``
             (``levels: {ready: ...}``), in a wave or in none. Read from the stores' files and git, every store of
             the registry once a run; never with ``--quick``.
  green-pr   the open PRs of the registry's repos that are green, reviewed and without conflict, and that no one merges
             (brain.greenprs, wi-brain-green-pr-waiting): one alert, key ``green-prs``, warn once one has waited an
             hour, with each one's wait and whose word it needs; info when none is known to wait and a repo could not
             be read; carried as engine is. The pass (``brain alerts`` without ``--quick``) asks gh, a repo that was
             read not again for half an hour, one that was not at each pass; a view reads the last readings.
  loop       a macro loop of the root's loops.yaml whose last run is two periods old or more (brain.loops, LC-9):
             warn, key ``loop:<id>`` (``levels: {loop: ...}``); read offline, the root's owner only.

A source that was not read (an error, a timeout, a file or a repo that is not on this machine, ``--quick``, a view that
does not measure it) says nothing of its alerts: those the last pass left open stay open as it left them, in every view,
neither resolved nor rung again (brain.alertgaps), and an error names its source (``unread``). A source that was read
and no longer holds an alert closes it. While an event file or path is not read, an alert the passes have closed since
its last opening is not rung again, nor a task whose proofs may all be there (brain.alertdoubt).

A task alerts after MISSED (2) missed passes (the owner, 2026-10-30: a 15-minute task after 30 minutes), its own
``missed:`` otherwise: a pass is missed when no run started within the cadence plus a grace (a tenth of it, 1 to 15
minutes); one missed pass is shown at level info (late), never sent unless info is routed. The cadence is ``every:``,
else the scheduler's triggers (the shortest repetition running a day or more, else the trigger's days or weeks); a
running task is never missed. ``brain alerts --notify`` is the pass a scheduled task runs: it compares the open alerts
with the last pass (``$BRAIN_HOME/alerts/state.json``), sends each new alert, each one whose level rose and each one
whose send failed or was throttled through ``brain notify`` at its level with its key, sends ``resolved`` at info for a delivered one
that closed (``expired, never resolved`` for one whose event left the ledger's two months), and appends each change to
``$BRAIN_HOME/alerts/alert-<yyyy-mm>.jsonl`` (the history, same schema).
Nothing leaves the machine without a ``notify:`` route (none until the owner has chosen the notification server), and
``$BRAIN_NOTIFY=off`` sends nothing (the tests run so). A route whose channels all lack their variable (an unset
``$BRAIN_NTFY_TOPIC``) sends nothing either: the pass says so in one line, records ``unset``, and sends those alerts
at the first pass that finds the variable set. Each pass also records itself (``_pass`` in the state: when, where,
the unset variables): the dead-man of brain.schedule reads it, since a silent pass cannot report its own silence.
The Task Scheduler is read on Windows only: elsewhere its folders are skipped, as with ``--quick``.
A declared task whose schedule of the same name (the project's ``schedules:``, brain.schedule) names other machines is
left to those, unless its runs there are read here (:func:`tasks_here`).

The registry (projects.yaml), inline or a YAML file relative to the project's root::

  acme:
    alerts:
      scheduler: ['\\acme\\']           # Task Scheduler folders: every task under them is watched
      exits: {1: warn, 10: ok}          # what a task's exit codes mean (default: 0 ok, any other error)
      tasks:                            # per task: every (15m, 1h, 1d), missed, level, ledger, running
        acme-recorder: {running: true} # a permanent process: an alert when it is not running
        cycle: {every: 1d, ledger: 'cycle L*'}   # proven by the exec ledger only
      stacks: [gitnexus]                # stacks whose DOWN or STALE is an alert (watched ones always are)
      files: [notes/alerts.md]          # Markdown alert files, relative to the root
      events: ['E:/data/marketdata/_events']   # folders or files of alert, error and exec events (JSONL)
      levels: {code-index: info, audit: warn}  # a source's level instead of its default
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import socket
import stat
import subprocess
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Mapping

from . import faults, graph, notify, paths, projects, quiet, stateio, timing

if TYPE_CHECKING:
    from .alertgaps import Gaps   # imported when a project is read: it is made of this module's parts

LEVELS = notify.LEVELS
RANK = {lvl: i for i, lvl in enumerate(LEVELS)}
MISSED = 2            # the owner, 2026-10-30: a 15-minute task alerts after 2 missed passes (30 minutes)
GRACE_PART, GRACE_MIN, GRACE_MAX = 0.1, 60.0, 900.0  # a tenth of the cadence, 1 to 15 minutes
FILE_DAYS = 7         # a writer's latest block of a Markdown alert file stays open this long
ERROR_HOURS = 24      # an error event without a later successful run of its task
ENGINE_FAILS = 3      # the engine's errors of one task and class in ERROR_HOURS that raise an alert
MONTHS = 2            # the event files read: this month's and the one before
KEY_MAX = 200         # an alert's key at most (event.schema.json)
SHOWN = 3            # alerts named in brain status's row
SOURCES = ("scheduler", "ledger", "stack", "code-index", "audit", "events", "file", "engine", "session", "probe",
           "checkout", "branch", "premise", "loop", "child", "sampler", "ready", "green-pr")
CHECKOUT_TIMEOUT = 10.0   # seconds a main checkout's git status may take
CHECKOUT_SHOWN = 3        # the files a dirty checkout's alert names
MASTER_HOURS = 6      # a master the session tree does not know: its watch state written this recently is a live one's
KEYS = {"scheduler", "exits", "tasks", "stacks", "files", "events", "levels"}
TASK_KEYS = {"every", "missed", "level", "ledger", "running"}
EXIT_LEVELS = ("ok", *LEVELS)
DURATION = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(s|m|min|h|d|w)\s*$")
UNITS = {"s": 1, "m": 60, "min": 60, "h": 3600, "d": 86400, "w": 604800}
ISO_DURATION = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")
TERMINATED, INTERRUPTED = 0x41306, 0xC000013A
# The Task Scheduler's own results (winerror.h, SCHED_*, as an ops error catalogue lists them): (what, level),
# None for a result that says nothing is wrong. An exit code below 0x10000 is read through ``exits:``.
RESULTS = {
    0x41300: ("ready", None), 0x41301: ("running", None), 0x41302: ("disabled", "warn"),
    0x41303: ("not run yet", None), 0x41304: ("no more runs scheduled", "warn"),
    TERMINATED: ("terminated (killed at its time limit or by hand)", "error"),
    0x8004131F: ("an instance was already running", None), 0x800710E0: ("refused: already running", None),
    0x80070420: ("already running", None), 0x800704DD: ("not logged on", "warn"),
    INTERRUPTED: ("interrupted (Ctrl+C or logoff)", "error"), 0x80070002: ("file not found", "error"),
    0x8007010B: ("invalid working directory", "error"),
}
DEFAULT_LEVEL = {"stack": {"DOWN": "error", "STALE": "warn"},
                 "code-index": {"STALE": "info", "NOT INDEXED": "info", "MISSING": "warn", "ERROR": "warn"}}
FILE_LEVEL = {"INFO": "info", "WARN": "warn", "WARNING": "warn", "FAIL": "error", "ERROR": "error",
              "CRITICAL": "critical"}
FILE_HEAD = re.compile(r"^##\s+(\d{4}-\d{2}-\d{2})(?:[ T](\d{2}:\d{2}(?::\d{2})?))?\s*(?:[—–-]+\s*(.*))?$")
FILE_LINE = re.compile(r"^\s*(INFO|WARN|WARNING|FAIL|ERROR|CRITICAL)\s{2,}(\S+)\s{2,}(.+?)\s*$")
AUDIT_LINE = re.compile(r"^\*\*[^*:]+: P0 (\d+), P1 (\d+), P2 (\d+)\.\*\*\s*$", re.M)


class AlertsError(Exception):
    """A bad alerts: entry in the registry (exit code 2)."""


def clean_key(text: str) -> str:
    """An alert's key as the event schema takes it, each run of spaces written ``-``: a key is made of a task's or a
    repo's name, which may hold one. Refused by the schema, it stopped the pass at the history: its alerts were sent,
    not recorded, and sent again by the next pass."""
    return "-".join(_text(text).split())[:KEY_MAX]


def _text(value: str) -> str:
    """``value`` as a UTF-8 file can hold it: half of a surrogate pair (``"\\ud800"`` in another program's JSON, a
    file name Linux could not decode) is written ``?``, or no file, log or console takes the alert."""
    return value.encode("utf-8", "replace").decode("utf-8")


@dataclass
class Alert:
    project: str
    key: str           # stable within the project: task:<name>:missed, stack:<name>, freshness:returns_matic...
    level: str         # info, warn, error, critical
    source: str        # one of SOURCES
    subject: str       # the task, stack, repo or data source it is about
    message: str
    since: str = ""    # when it started, when known (UTC, ISO)
    code: int | str | None = None

    def __post_init__(self):
        self.key = clean_key(self.key)
        self.subject, self.message = _text(self.subject), _text(self.message)
        self.code = _text(self.code) if isinstance(self.code, str) else self.code

    def to_json(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, "")}


@dataclass
class Task:
    name: str
    every: float | None = None   # seconds
    missed: int = MISSED
    level: str = "error"
    ledger: str = ""             # fnmatch pattern on the exec events' task
    running: bool = False


@dataclass
class Config:
    project: str
    scheduler: list[str] = field(default_factory=list)
    exits: dict[int, str] = field(default_factory=dict)
    tasks: dict[str, Task] = field(default_factory=dict)
    stacks: list[str] = field(default_factory=list)
    files: list[Path] = field(default_factory=list)
    events: list[Path] = field(default_factory=list)
    levels: dict[str, str] = field(default_factory=dict)


# --- time ---

def _now() -> datetime:
    return faults.now()


def _ts(text) -> datetime | None:
    if not isinstance(text, str) or len(text) < 10:
        return None
    try:
        dt = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _short(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%MZ")


def seconds(value) -> float:
    """15m, 1h, 1d, 2w, 90s, or a number of minutes; raises ValueError."""
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        return float(value) * 60
    m = DURATION.match(str(value))
    if not m or float(m.group(1)) <= 0:
        raise ValueError(f"{value!r}: a duration such as 15m, 1h, 1d, 2w")
    return float(m.group(1)) * UNITS[m.group(2)]


def every_text(s: float) -> str:
    for unit, n in (("w", 604800), ("d", 86400), ("h", 3600), ("min", 60)):
        if s >= n and s % n == 0:
            return f"{int(s // n)} {unit}"
    return f"{int(s)} s"


def iso_seconds(text) -> float | None:
    """PT15M, P1D, PT1H30M (a trigger's repetition) in seconds; None when empty or not one."""
    m = ISO_DURATION.match(str(text or ""))
    if not text or not m or not any(m.groups()):
        return None
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return float(d * 86400 + h * 3600 + mi * 60 + s)


# --- the registry entry ---

def _entry(p: projects.Project) -> dict:
    raw = p.alerts
    if raw is None:
        return {}
    if isinstance(raw, str):
        f = p.root / raw
        if not f.is_file():
            raise AlertsError(f"{p.name}: alerts file {raw} not found under {p.root}")
        try:
            raw = graph.load_yaml_file(f) or {}
        except graph.unreadable() as exc:
            raise AlertsError(f"{p.name}: alerts file {raw} does not load: {' '.join(str(exc).split())}") from None
    if not isinstance(raw, dict):
        raise AlertsError(f"{p.name}: alerts: must be a mapping or a YAML file")
    unknown = set(map(str, raw)) - KEYS
    if unknown:
        raise AlertsError(f"{p.name}: alerts: unknown key(s) {', '.join(sorted(unknown))} "
                          f"(known: {', '.join(sorted(KEYS))})")
    return raw


def _list(value, where: str) -> list[str]:
    value = [value] if isinstance(value, str) else value if value is not None else []
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise AlertsError(f"{where}: a list of strings")
    return list(value)


def _path(text: str, root: Path) -> Path:
    p = Path(os.path.expandvars(os.path.expanduser(text)))
    return p if p.is_absolute() else root / p


def _level(value, where: str) -> str:
    if value not in LEVELS:
        raise AlertsError(f"{where}: a level ({', '.join(LEVELS)}), got {value!r}")
    return value


def _task(project: str, name: str, conf) -> Task:
    where = f"{project}: alerts task {name!r}"
    conf = conf or {}
    if not isinstance(conf, dict):
        raise AlertsError(f"{where}: a mapping of {', '.join(sorted(TASK_KEYS))}")
    unknown = set(map(str, conf)) - TASK_KEYS
    if unknown:
        raise AlertsError(f"{where}: unknown key(s) {', '.join(sorted(unknown))} (known: {', '.join(sorted(TASK_KEYS))})")
    t = Task(str(name))
    if "every" in conf:
        try:
            t.every = seconds(conf["every"])
        except ValueError as exc:
            raise AlertsError(f"{where}: every: {exc}") from None
    if "missed" in conf:
        if not isinstance(conf["missed"], int) or isinstance(conf["missed"], bool) or conf["missed"] < 1:
            raise AlertsError(f"{where}: missed is a number of passes, 1 or more")
        t.missed = conf["missed"]
    if "level" in conf:
        t.level = _level(conf["level"], f"{where}: level")
    if "ledger" in conf:
        if not isinstance(conf["ledger"], str) or not conf["ledger"]:
            raise AlertsError(f"{where}: ledger is a pattern on the exec events' task (cycle L*)")
        t.ledger = conf["ledger"]
    if "running" in conf:
        if not isinstance(conf["running"], bool):
            raise AlertsError(f"{where}: running is true or false")
        t.running = conf["running"]
    return t


def config(p: projects.Project) -> Config:
    """The project's alerts: entry, checked; raises AlertsError."""
    e = _entry(p)
    cfg = Config(p.name)
    cfg.scheduler = _list(e.get("scheduler"), f"{p.name}: alerts scheduler")
    exits = e.get("exits") or {}
    if not isinstance(exits, dict):
        raise AlertsError(f"{p.name}: alerts exits: a mapping of exit code -> ok or a level")
    for code, what in exits.items():
        if not isinstance(code, int) or isinstance(code, bool) or what not in EXIT_LEVELS:
            raise AlertsError(f"{p.name}: alerts exits: {code!r}: {what!r} (an exit code -> one of "
                              f"{', '.join(EXIT_LEVELS)})")
        cfg.exits[code] = what
    tasks = e.get("tasks") or {}
    if not isinstance(tasks, dict):
        raise AlertsError(f"{p.name}: alerts tasks: a mapping of task name -> its settings")
    cfg.tasks = {str(n): _task(p.name, n, c) for n, c in tasks.items()}
    cfg.stacks = _list(e.get("stacks"), f"{p.name}: alerts stacks")
    cfg.files = [_path(x, p.root) for x in _list(e.get("files"), f"{p.name}: alerts files")]
    cfg.events = [_path(x, p.root) for x in _list(e.get("events"), f"{p.name}: alerts events")]
    levels = e.get("levels") or {}
    if not isinstance(levels, dict):
        raise AlertsError(f"{p.name}: alerts levels: a mapping of source -> level")
    for src, lvl in levels.items():
        if src not in SOURCES:
            raise AlertsError(f"{p.name}: alerts levels: unknown source {src!r} (sources: {', '.join(SOURCES)})")
        cfg.levels[src] = _level(lvl, f"{p.name}: alerts levels {src}")
    return cfg


def check(registry: Mapping[str, projects.Project]) -> list[str]:
    """Every project's alerts: entry checked (brain check --all)."""
    errors = []
    for p in registry.values():
        try:
            config(p)
        except AlertsError as exc:
            errors.append(str(exc))
    return errors


# --- the scheduler (Windows Task Scheduler, through PowerShell: locale-free JSON) ---

PS_QUERY = r"""
$ErrorActionPreference = 'Stop'
$out = foreach ($folder in @(FOLDERS)) {
  $tasks = @(Get-ScheduledTask -TaskPath $folder -ErrorAction SilentlyContinue -ErrorVariable failed)
  foreach ($e in @($failed)) { if ($e.CategoryInfo.Category -ne 'ObjectNotFound') { throw $e } }
  foreach ($t in $tasks) {
    $i = $t | Get-ScheduledTaskInfo
    $a = @($t.Actions)[0]
    [pscustomobject]@{
      name = $t.TaskName; folder = $t.TaskPath; state = [string]$t.State
      exe = $(if ($a) { [string]$a.Execute } else { $null }); args = $(if ($a) { [string]$a.Arguments } else { $null })
      last_run = $(if ($i.LastRunTime -and $i.LastRunTime.Year -gt 2000) { $i.LastRunTime.ToUniversalTime().ToString('o') } else { $null })
      last_result = [int64]$i.LastTaskResult
      next_run = $(if ($i.NextRunTime -and $i.NextRunTime.Year -gt 2000) { $i.NextRunTime.ToUniversalTime().ToString('o') } else { $null })
      triggers = @(foreach ($g in @($t.Triggers)) { [pscustomobject]@{
        type = $g.CimClass.CimClassName; enabled = $g.Enabled; interval = $g.Repetition.Interval
        duration = $g.Repetition.Duration; days = $g.DaysInterval; weeks = $g.WeeksInterval } })
    }
  }
}
ConvertTo-Json -InputObject @($out) -Depth 4 -Compress
"""
SCHEDULER_TIMEOUT = 60.0
OFF_WINDOWS = "the Task Scheduler is read on Windows only"


def _powershell(folders: list[str]) -> tuple[list[dict], str]:
    """Every task under ``folders``: (rows, '') or ([], why it could not be read). Replaced by a fake in the tests."""
    if os.name != "nt":
        return [], OFF_WINDOWS
    quoted = ", ".join("'" + f.replace("'", "''") + "'" for f in folders)  # a literal: -Command has no $args
    argv = ["powershell", "-NoProfile", "-NonInteractive", "-Command", PS_QUERY.replace("FOLDERS", quoted)]
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=SCHEDULER_TIMEOUT, encoding="utf-8",
                              errors="replace", stdin=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError) as exc:
        return [], f"the scheduler could not be read: {type(exc).__name__}"
    if proc.returncode != 0:
        last = (proc.stderr.strip().splitlines() or [f"exit {proc.returncode}"])[0][:200]
        return [], f"the scheduler could not be read: {last}"
    try:
        rows = json.loads(proc.stdout or "[]")
    except ValueError:
        return [], "the scheduler's answer is not JSON"
    return ([r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []), ""


_scheduler = _powershell


def read_scheduler(cfgs: list[Config]) -> dict:
    """{folder-or-name: row} for the tasks of every project's scheduler folders, in one call; {"error": why} when the
    scheduler could not be read, {} when no project declares a folder."""
    folders = sorted({f for c in cfgs for f in c.scheduler})
    if not folders:
        return {}
    rows, why = _scheduler(folders)
    if why == OFF_WINDOWS:
        return {}  # another system: no Task Scheduler to read, as with --quick
    if why:
        return {"error": why}
    return {"rows": rows}


def _norm_folder(f: str) -> str:
    f = "\\" + f.strip("\\") + "\\" if f.strip("\\") else "\\"
    return f.lower()


def cadence(row: dict) -> float | None:
    """A scheduled task's cadence from its triggers: the shortest repetition that runs a day or more (or without end),
    else the shortest trigger period (daily, weekly); None for a task started by an event only (logon, boot)."""
    best = None
    for g in row.get("triggers") or []:
        if not isinstance(g, dict) or g.get("enabled") is False:
            continue
        kind = str(g.get("type") or "")
        period = (86400.0 * int(g.get("days") or 1) if "Daily" in kind else
                  604800.0 * int(g.get("weeks") or 1) if "Weekly" in kind else None)
        rep, dur = iso_seconds(g.get("interval")), iso_seconds(g.get("duration"))
        if rep and (dur is None or dur >= 86400):
            period = rep if period is None else min(period, rep)
        if period:
            best = period if best is None else min(best, period)
    return best


# --- the exec, error and alert events ---

def _months(now: datetime) -> list[str]:
    """The months whose ledger files are read (``yyyy-mm``): this one and the one before."""
    out, y, m = [], now.year, now.month
    for _ in range(MONTHS):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return out


def _there(p: Path) -> bool:
    """Whether ``p`` is there; raises the OSError of a path no one can tell of (a share that does not answer).
    ``Path.exists`` and ``is_dir`` do so before Python 3.14 only: since, they answer no, as for a path that is gone."""
    try:
        p.stat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    return True


def _jsonl(p: Path) -> tuple[list[Path], list[str]]:
    """(the event files of a declared path: itself, or a folder's ``*.jsonl`` with its subfolders'; why it, or a part
    of it, could not be read: not there, a share that does not answer, a folder that cannot be listed)."""
    try:
        folder = stat.S_ISDIR(p.stat().st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return [], [f"{p.as_posix()} not found"]
    except OSError as exc:
        return [], [f"{p.as_posix()}: {type(exc).__name__}"]
    if not folder:
        return [p], []
    unread: list[str] = []

    def failed(exc: OSError) -> None:
        if not isinstance(exc, FileNotFoundError):   # gone while it was listed
            unread.append(f"{Path(exc.filename or p).as_posix()}: {type(exc).__name__}")
    found = [Path(d) / n for d, _, names in os.walk(p, onerror=failed) for n in names if fnmatch.fnmatch(n, "*.jsonl")]
    return sorted(found), unread


def read_events(project: str, extra: list[Path], now: datetime | None = None) -> list[dict]:
    """The project's exec, error and alert events of the ledger and of its declared files and folders, oldest first;
    a line that is not an event of the project is skipped."""
    return _read_events(project, extra, now or _now()).rows


@dataclass
class Events:
    """What the event files of a project say (:func:`_read_events`), each list oldest first."""
    rows: list[dict] = field(default_factory=list)   # the events that count: read_events
    aged: list[dict] = field(default_factory=list)   # the ledger's alerts opened before the two months: they do not
    unread: list[str] = field(default_factory=list)  # the files and declared paths that could not be read, with why
    lost: dict[str, str] = field(default_factory=dict)   # the same by declared path ("ledger": its own files)


def _event_files(extra: list[Path], now: datetime, older: bool) -> tuple[list[tuple[Path, bool, str]],
                                                                         list[tuple[str, str]]]:
    """(the event files to read, each once, whether it is a past month's of the ledger and the declared path that holds
    it, or "ledger"; the declared paths, or the parts of them, that could not be read, with why)."""
    mine = not paths.other_brain()   # the ledger is one's own: its projects are told apart by name alone
    files, unread = [(paths.ledger_dir() / f"{k}-{month}.jsonl", False, "ledger") for month in _months(now) if mine
                     for k in ("exec", "error", "alert")], []
    for p in extra:
        found, why = _jsonl(p)
        files += [(f, False, p.as_posix()) for f in found]
        unread += [(p.as_posix(), w) for w in why]
    if mine and (extra or older):
        first = f"alert-{_months(now)[-1]}.jsonl"
        files += [(f, True, "ledger") for f in sorted(paths.ledger_dir().glob("alert-*.jsonl")) if f.name < first]
    once: dict[str, tuple[Path, bool, str]] = {}
    for f, past, of in files:
        once.setdefault(os.path.normcase(str(f)), (f, past, of))
    return list(once.values()), unread


def _events_in(f: Path, project: str) -> tuple[list[dict], str]:
    """(the project's events in the file ``f``, why it could not be read: '' too for a month without an event)."""
    try:
        text = f.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return [], ""
    except OSError as exc:
        return [], f"{f.name}: {type(exc).__name__}"
    out = []
    for line in text.split("\n"):   # not splitlines: a message may hold a line separator (U+2028) as it is
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if isinstance(ev, dict) and ev.get("project") == project and _ts(ev.get("at")):
            out.append(ev)
    return out, ""


def _read_events(project: str, extra: list[Path], now: datetime, older: bool = False) -> Events:
    """The project's events. With files of its own (``extra``), or ``older``, the ledger's older alert files are read
    too, their ``resolved`` lines alone counting: a project's own files are read whole, and an alert opened there and
    resolved in the ledger would open again once that line is two months old."""
    files, unread = _event_files(extra, now, older)
    got = Events()
    for f, past, of in files:
        events, why = _events_in(f, project)
        unread += [(of, why)] if why else []
        for ev in events:
            (got.aged if past and ev.get("state") != "resolved" else got.rows).append(ev)
    got.unread = [why for _, why in unread]
    for of, why in unread:
        got.lost.setdefault(of, why)
    for rows in (got.rows, got.aged):
        rows.sort(key=lambda e: _ts(e["at"]))
    return got


def _event_key(ev: dict) -> str:
    """The key of the alert an event opens or closes, '' for a run."""
    if ev.get("kind") == "alert":
        return clean_key(str(ev.get("key") or ""))
    return clean_key(f"error:{ev.get('task')}:{ev.get('code')}") if ev.get("kind") == "error" else ""


def _told(events: list[dict], key: str, since: str | None) -> bool:
    """Whether the events read (oldest first) tell of the alert ``key``, open since ``since``: the last of its events
    is no older. An alert they do not tell of is not closed by them: its event is in a file that was not read, or left
    the two months."""
    last = next((ev for ev in reversed(events) if _event_key(ev) == key), None)
    start = _ts(since)
    return last is not None and (start is None or _ts(last["at"]) >= start)


def _of_error(key: str, was: dict) -> bool:
    """Whether the open alert ``key`` is an error event's (``error:TASK:CODE``)."""
    return key.startswith(clean_key(f"error:{was.get('subject')}:"))


def _runs(t: Task, events: list[dict]) -> list[dict]:
    """The exec events that prove ``t`` ran (its ``ledger:`` pattern)."""
    return [e for e in events if e.get("kind", "exec") == "exec" and t.ledger
            and fnmatch.fnmatchcase(str(e.get("task") or ""), t.ledger)]


def _start(ev: dict) -> datetime | None:
    return _ts(ev.get("start")) or _ts(ev.get("at"))


# --- the verdicts ---

def _exit_level(code: int, exits: dict[int, str]) -> str | None:
    what = exits.get(code, "ok" if code == 0 else "error")
    return None if what == "ok" else what


def result(code, exits: dict[int, str]) -> tuple[str, str | None, bool]:
    """A scheduler result or an exit code: (what it means, its level or None, killed)."""
    try:
        code = int(code) & 0xFFFFFFFF
    except (TypeError, ValueError):
        return "unknown result", None, False
    if code in RESULTS:
        what, lvl = RESULTS[code]
        return what, lvl, code in (TERMINATED, INTERRUPTED)
    if code < 0x10000:
        return f"exit {code}", _exit_level(code, exits), False
    return f"uncatalogued result 0x{code:08X}", "error", False


def _grace(every: float) -> float:
    return min(GRACE_MAX, max(GRACE_MIN, every * GRACE_PART))


def task_alerts(project: str, t: Task, row: dict | None, runs: list[dict], exits: dict[int, str],
                now: datetime) -> list[Alert]:
    """The alerts of one task from its scheduler row (None: not in the scheduler) and its exec events (oldest first)."""
    key, out = f"task:{t.name}", []

    def add(what: str, level: str, message: str, since: datetime | None = None, code=None, source: str = "scheduler"):
        out.append(Alert(project, f"{key}:{what}", level, source if row else "ledger", t.name, message,
                         _iso(since) if since else "", code))

    state = str((row or {}).get("state") or "")
    if row and state == "Disabled":
        add("disabled", "info", f"{t.name} is disabled in the scheduler")
        return out
    if t.running:
        if row and state != "Running":
            add("stopped", t.level, f"{t.name} is not running (scheduler state {state or 'unknown'})")
        elif not row:
            add("stopped", "warn", f"{t.name}: not in the scheduler (declared running: true)")
        return out
    sched_start = _ts((row or {}).get("last_run"))
    last_run = runs[-1] if runs else None
    run_start = _start(last_run) if last_run else None
    starts = [s for s in (sched_start, run_start) if s]
    every = t.every or (cadence(row) if row else None)
    if not starts:
        add("unproven", "warn", f"{t.name}: no run proven yet" + ("" if row or t.ledger else
                                                                  " (no scheduler task and no ledger: pattern)"))
        return out
    last = max(starts)
    if every and state != "Running":
        n = int((now - last).total_seconds() - _grace(every)) // int(every) if now > last else 0
        if n >= 1:
            lvl = t.level if n >= t.missed else "info"
            add("missed", lvl, f"{t.name}: {n} pass{'es' if n > 1 else ''} missed, every {every_text(every)}, "
                               f"last run started {_short(last)}" + ("" if n >= t.missed else f" (alert at {t.missed})"),
                last + timedelta(seconds=every))
    elif not every:
        add("unmeasured", "info", f"{t.name}: no cadence (an event trigger only): declare every:")
    # the latest run's outcome: the scheduler's when it is the latest, else the ledger's
    if sched_start and (not run_start or sched_start > run_start + timedelta(seconds=GRACE_MIN)):
        code = (row or {}).get("last_result")
        what, lvl, killed = result(code, exits)
        if lvl:
            if isinstance(code, int) and code & 0xFFFFFFFF >= 0x10000:
                code = f"0x{code & 0xFFFFFFFF:08X}"
            add("killed" if killed else "result", lvl, f"{t.name}: last run {_short(sched_start)}: {what}",
                sched_start, code)
        if t.ledger and state != "Running" and (lvl is None or lvl == "info") and what != "not run yet":
            add("silent", "warn", f"{t.name}: ran {_short(sched_start)} without its proof in the exec ledger "
                                  f"(brain timed, task {t.ledger})", sched_start, source="scheduler")
    elif last_run is not None:
        code, err = last_run.get("exit"), str(last_run.get("error") or "")
        if err == "interrupted" or code == 130 or (isinstance(code, int) and code < 0):
            add("killed", "error", f"{t.name}: last run {_short(run_start)} was {err or f'killed (exit {code})'}",
                run_start, code, source="ledger")
        elif isinstance(code, int):
            lvl = _exit_level(code, exits)
            if lvl:
                add("result", lvl, f"{t.name}: last run {_short(run_start)} exited {code}"
                                   + (f" ({err})" if err else ""), run_start, code, source="ledger")
    return out


def _held_here(cfg: Config, sched: dict) -> dict[str, dict]:
    """The tasks of the project's scheduler folders on this machine, by name."""
    mine = {_norm_folder(f) for f in cfg.scheduler}
    return {str(r.get("name")): r for r in sched.get("rows") or []
            if _norm_folder(str(r.get("folder") or "\\")) in mine and r.get("name")}


def _windows() -> bool:
    return os.name == "nt"


def _seen_here(t: Task, cfg: Config, read: Events) -> bool:
    """Whether another machine's runs of ``t`` are read on this one (an ``events:`` path the two share), which can then
    tell that they stopped; or may be, in a file that was not read this time or a folder that is there and holds none
    (a share that is not mounted)."""
    return bool(t.ledger) and (bool(read.unread) or any(_jsonl(f) == ([], []) for f in cfg.events)
                               or any(e.get("host") not in (None, timing.host()) for e in _runs(t, read.rows)))


def tasks_here(p: projects.Project, cfg: Config, sched: dict, read: Events) -> dict[str, Task]:
    """The declared tasks this machine judges: all of them but those whose schedule names other machines, and not this
    one, under ``machines:``: no run of theirs is due here, and an alert one left open closes. These stay all the same:

    - every one when that is not known: no schedule of that name, a ``schedules:``, a declared scheduler or the record
      of the tasks installed here that was not read;
    - one that runs here: in the project's scheduler folders, or installed by ``brain schedule`` before it moved;
    - one whose runs on the other machine are read here (:func:`_seen_here`);
    - one whose ``machines:`` names none of config.json's ``hosts``, when it lists some, or only machines that run no
      schedule (``schedules: false``): it is installed nowhere, and every machine would leave the task to another.

    ``Schedule.here`` is not the question: it says no as well for a schedule that is off, or on a machine that runs
    none, and then nothing says that the task runs elsewhere."""
    away = _declared_elsewhere(p) & set(cfg.tasks) if cfg.tasks else set()
    if not away or cfg.scheduler and ("error" in sched or not sched and _windows()):   # {} there: --quick
        return cfg.tasks
    from . import schedule   # here: brain.schedule reads this module's state
    record = schedule.record_state()
    if record.status == "unreadable":
        return cfg.tasks
    away -= {*_held_here(cfg, sched), *record.data}
    return {name: t for name, t in cfg.tasks.items() if name not in away or _seen_here(t, cfg, read)}


def _declared_elsewhere(p: projects.Project) -> set[str]:
    """The project's schedules whose ``machines:`` names other machines and not this one, less those that name none of
    config.json's ``hosts``, when it lists some, or none that runs a schedule; none when the ``schedules:`` cannot be
    read (brain check says it)."""
    from . import config as recipe, machine, schedule
    try:
        declared = schedule.parse(p)
    except schedule.ScheduleError:
        return set()
    here = schedule.machine()   # a normalized name: a host name written as it is (My_PC) is this machine all the same
    named = {s.name: {machine.normalize(m) for m in s.machines if m == here or m not in s.off} for s in declared}
    hosts = {machine.normalize(str(m)) for m in machine.hosts(recipe.load(p.registry_dir).data)}
    return {name for name, machines in named.items()
            if machines and here not in machines and (not hosts or hosts & machines)}


def scheduler_alerts(cfg: Config, sched: dict, events: list[dict], now: datetime) -> list[Alert]:
    """Every task of the project's scheduler folders and every declared task."""
    if not cfg.scheduler and not cfg.tasks:
        return []
    if cfg.scheduler and "error" in sched:
        return [Alert(cfg.project, "scheduler", "warn", "scheduler", "scheduler",
                      f"not read: {sched['error']}")]
    rows = _held_here(cfg, sched)
    names = sorted(set(rows) | set(cfg.tasks)) if cfg.scheduler and sched else sorted(cfg.tasks)
    out = []
    for name in names:
        t = cfg.tasks.get(name) or Task(name)
        runs = sorted(_runs(t, events), key=lambda e: _start(e) or now)
        row = rows.get(name)
        if row is None and not t.ledger and cfg.scheduler and not sched:
            continue  # --quick: the scheduler was not read
        out += task_alerts(cfg.project, t, row, runs, cfg.exits, now)
    return out


def stack_alerts(cfg: Config, rows, watched: set[str], bad: str = "") -> list[Alert]:
    """The project's stacks that are down or stale; ``bad``: why its declaration could not be read (brain.stackreads),
    an alert of its own, since none of them rings meanwhile."""
    if bad:
        return [Alert(cfg.project, "stacks:unreadable", cfg.levels.get("stack") or "warn", "stack", "stacks",
                      f"its stacks are not watched: {bad}")]
    if not isinstance(rows, list):
        return []
    want = watched | set(cfg.stacks)
    out = []
    for r in rows:
        if r.get("name") in want and r.get("state") not in ("OK", "OFF"):  # OFF: outside the profile, by choice
            lvl = cfg.levels.get("stack") or DEFAULT_LEVEL["stack"].get(r["state"], "error")
            out.append(Alert(cfg.project, f"stack:{r['name']}", lvl, "stack", r["name"],
                             f"stack {r['name']} {r['state']}" + (f": {r['why']}" if r.get("why") else "")))
    return out


def index_alerts(cfg: Config, rows) -> list[Alert]:
    """The repos whose code index is not at their branch head; one FAR_BEHIND it (brain.codeindex) is a warn."""
    from . import codeindex
    if not isinstance(rows, list):
        return []
    out = []
    for r in rows:
        if r.get("state") != "OK":
            far = r["state"] == "STALE" and codeindex.behind(r.get("why")) >= codeindex.FAR_BEHIND
            lvl = cfg.levels.get("code-index") or (
                "warn" if far else DEFAULT_LEVEL["code-index"].get(r["state"], "warn"))
            out.append(Alert(cfg.project, f"code-index:{r['repo']}", lvl, "code-index", r["repo"],
                             f"code index of {r['repo']} {r['state']}" + (f": {r['why']}" if r.get("why") else "")
                             + ("" if r["state"] == "ERROR" else f" (brain index {r['repo']})")))
    return out


def audit_baseline(root: Path) -> dict | None:
    """The counts of the project's written audit view (brain audit --write), else None."""
    from .audit import VIEW
    f = root / VIEW
    try:
        m = AUDIT_LINE.search(f.read_text(encoding="utf-8"))
    except OSError:
        return None
    return {"P0": int(m.group(1)), "P1": int(m.group(2)), "P2": int(m.group(3))} if m else None


NOT_COUNTED = "not counted, not on this machine: "


def audit_alerts(cfg: Config, measured, base: dict | None) -> list[Alert]:
    counts = (measured or {}).get("counts") if isinstance(measured, dict) else None
    if not counts or not base:
        return []
    rose = [s for s in ("P0", "P1", "P2") if counts.get(s, 0) > base[s]]
    if not rose:
        return []
    lvl = cfg.levels.get("audit") or ("error" if "P0" in rose else "warn" if "P1" in rose else "info")
    return [Alert(cfg.project, "audit:debt", lvl, "audit", "audit",
                  "audit debt rose since the written view (notes/audit.md): "
                  + ", ".join(f"{s} {base[s]} -> {counts.get(s, 0)}" for s in rose)
                  + (f"; {NOT_COUNTED}{', '.join(measured['unreadable'])}" if measured.get("unreadable") else ""))]


def event_alerts(cfg: Config, events: list[dict], now: datetime) -> list[Alert]:
    """The open alerts among the project's alert events (the last event of a key decides) and its recent error
    events not followed by a successful run of their task."""
    last: dict[str, dict] = {}
    first: dict[str, str] = {}
    for ev in events:
        k = clean_key(str(ev.get("key") or "")) if ev.get("kind") == "alert" else ""   # read, never validated: folded as kept
        if k:
            if ev.get("state") == "resolved":
                first.pop(k, None)
            else:
                first.setdefault(k, str(ev["at"]))
            last[k] = ev
    lvl_of = lambda ev: ev.get("severity") if ev.get("severity") in LEVELS else "warn"  # noqa: E731
    out = [Alert(cfg.project, k, cfg.levels.get("events") or lvl_of(ev), "events", str(ev.get("task") or k),
                 str(ev.get("message") or ev.get("details") or k)[:500]
                 + (f" [{ev['source']}]" if ev.get("source") else ""), first.get(k, str(ev["at"])), ev.get("code"))
           for k, ev in last.items() if ev.get("state") == "open"]
    ok_after: dict[str, datetime] = {}
    for ev in events:
        if ev.get("kind", "exec") == "exec" and ev.get("exit") == 0:
            ok_after[str(ev.get("task"))] = _ts(ev["at"])
    errors: dict[str, dict] = {}
    for ev in events:
        if ev.get("kind") == "error":
            at = _ts(ev["at"])
            ok = ok_after.get(str(ev.get("task")))
            if at >= now - timedelta(hours=ERROR_HOURS) and not (ok and ok > at):
                errors[f"error:{ev.get('task')}:{ev.get('code')}"] = ev
    for k, ev in errors.items():
        out.append(Alert(cfg.project, k, cfg.levels.get("events") or lvl_of(ev), "events", str(ev.get("task")),
                         f"{ev.get('task')}: error {ev.get('code')}"
                         + (f": {ev['details']}" if isinstance(ev.get("details"), str) and ev["details"] else ""),
                         str(ev["at"]), ev.get("code")))
    return out


def engine_alerts(cfg: Config, now: datetime, gaps: Gaps | None = None) -> list[Alert]:
    """The engine's tasks (a hook, a command) that caught the same exception ENGINE_FAILS times or more in the last
    ERROR_HOURS (brain.selftime's error events): key ``engine:<task>:<class>``."""
    since = now - timedelta(hours=ERROR_HOURS)
    seen: dict[tuple[str, str], list] = {}
    for month in _months(now):
        f = paths.ledger_dir() / "engine" / f"error-{month}.jsonl"
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:   # no error that month
            continue
        except OSError as exc:
            if gaps is not None:
                gaps.add("engine", f"{f.name}: {type(exc).__name__}", lambda key, was: key.startswith("engine:"))
            continue
        for line in text.splitlines():
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            at = _ts(ev.get("at")) if isinstance(ev, dict) and ev.get("kind") == "error" else None
            if at and since <= at <= now:
                details = ev.get("details") if isinstance(ev.get("details"), dict) else {}
                row = seen.setdefault((str(ev.get("task") or "brain"), str(ev.get("code") or "error")), [0, at, ""])
                row[0] += 1
                row[1], row[2] = min(row[1], at), details.get("where") or row[2]
    out = []
    for (task, code), (n, first, where) in sorted(seen.items()):
        if n >= ENGINE_FAILS:
            level = cfg.levels.get("engine") or ("error" if task.startswith("hook ") else "warn")
            out.append(Alert(cfg.project, f"engine:{task.replace(' ', '-')}:{code}", level, "engine", task,
                             f"{task}: {code} {n} times in {ERROR_HOURS} h" + (f" (at {where})" if where else "")
                             + "; brain perf --engine, ledger/errors.log", _iso(first), code))
    return out


CANCELLED = b'"type":"hook_cancelled"'
HOOK_SCRIPT = re.compile(r'/hooks/([a-z][a-z-]*)\.sh"?(?:\s+([A-Za-z][A-Za-z-]*))?')
# What a hook killed at its timeout costs: a guard lets the call through unchecked, inject-rules starts a session
# without the owner's rules; the others lose a hint, a notice or a capture.
TIMEOUT_ERROR = ("guard", "governor", "tokenguard", "inject-rules")
EXEC_FORM = re.compile(r"^command hook \d+$")   # how Claude Code names a hook in exec form (command + args)
TIMEOUT_EXEC_ERROR_S = 30                        # an exec-form hook with this timeout: a guard or the rules


def _engine_hooks() -> set[str]:
    return {p.stem for p in (Path(__file__).resolve().parent / "adapters" / "claude" / "hooks").glob("*.sh")}


# What one pass over several projects (run) has read once for all of them; None outside a pass. It lives as long as
# the pass and no longer: never in a file, never from one pass to the next of a process that stays.
_PASS: dict | None = None


@contextmanager
def one_pass():
    """One pass over several projects: a reading that is the same for each of them is made once (the transcripts'
    killed hooks). Left as it was at the end, whatever happened."""
    global _PASS
    before, _PASS = _PASS, {}
    try:
        yield
    finally:
        _PASS = before


def _killed_hooks(since: datetime) -> tuple[list[tuple[tuple[str, str], datetime, float, int]], list[str]]:
    """(each of the engine's hooks killed at its timeout that the transcripts written since ``since`` hold, in the
    files' order: its key, when, how long it ran in seconds, its timeout in seconds; why a part was not read).
    Inside :func:`one_pass` the transcripts are listed and read by the first project that asks, and the others get the
    same answer: a later project's window starts a little later, which only leaves entries out, so it filters what the
    first one read. A kill written after that reading is seen by the next pass."""
    if _PASS is not None and "killed_hooks" in _PASS:
        return _PASS["killed_hooks"]
    root, mine = paths.projects_dir(), _engine_hooks()
    kills: list[tuple[tuple[str, str], datetime, float, int]] = []
    why: list[str] = []
    files = []
    listed, unread = _jsonl(root)
    if unread and unread != [f"{root.as_posix()} not found"]:
        why.append(f"the transcripts: {unread[0]}")
    for f in listed:
        try:
            if f.stat().st_mtime >= since.timestamp():
                files.append(f)
        except OSError:   # gone since the listing
            continue
    for f in files:
        try:
            data = f.read_bytes()
        except FileNotFoundError:   # gone since the listing
            continue
        except OSError as exc:
            why.append(f"a transcript: {type(exc).__name__}")
            continue
        at = data.find(CANCELLED)
        while at >= 0:
            start, end = data.rfind(b"\n", 0, at) + 1, data.find(b"\n", at)
            end = len(data) if end < 0 else end
            at = data.find(CANCELLED, end)
            try:
                line = json.loads(data[start:end])
            except ValueError:
                continue
            att = line.get("attachment") if isinstance(line, dict) else None
            when = _ts(line.get("timestamp")) if isinstance(att, dict) and att.get("timedOut") is True else None
            if not when:
                continue
            command, limit = str(att.get("command") or ""), int(att.get("timeoutMs") or 0) // 1000
            m = HOOK_SCRIPT.search(command)
            if m and m.group(1) in mine:
                key = (m.group(1), m.group(2) or "")
            elif EXEC_FORM.match(command):
                hook = re.sub(r"[^A-Za-z0-9]+", "-", str(att.get("hookName") or att.get("hookEvent") or "")).strip("-")
                key = ("exec", f"{hook}-{limit}s")
            else:
                continue
            kills.append((key, when, float(att.get("durationMs") or 0) / 1000, limit))
    if _PASS is not None:
        _PASS["killed_hooks"] = (kills, why)
    return kills, why


def hook_timeout_alerts(cfg: Config, now: datetime, gaps: Gaps | None = None) -> list[Alert]:
    """The engine's hooks Claude Code killed at their timeout in the last ERROR_HOURS (wi-brain-hook-timeout-trace):
    a killed hook writes no exec event, but the harness records each kill in the session's transcript, a
    ``hook_cancelled`` attachment with ``timedOut``, the command, its duration and the timeout. Read at zero token
    from the transcripts (brain.paths.projects_dir(), the subagents' included) written in the window, only the lines
    that hold that attachment parsed. Key ``hook-timeout:<script>[-<argument>]``, at level error for a guard and for
    inject-rules (an unchecked call, a session without the rules), warn otherwise; ``levels: engine:`` sets both.
    A hook in exec form (the locked floor's managed settings, brain.floorlock) is recorded as ``command hook <n>``,
    without its script: key ``hook-timeout:exec-<event>-<tool>-<timeout>s``, at level error for a 30 s timeout
    (every guard's and the rules', TIMEOUT_EXEC_ERROR_S), warn otherwise."""
    since = now - timedelta(hours=ERROR_HOURS)
    kills, unread = _killed_hooks(since)
    if gaps is not None:   # said to each project that carries them, whoever read the transcripts
        for why in unread:
            gaps.add("engine", why, lambda key, was: key.startswith("hook-timeout:"))
    seen: dict[tuple[str, str], list] = {}
    for key, when, lasted, limit in kills:
        if not since <= when <= now:
            continue
        row = seen.setdefault(key, [0, when, when, 0.0, limit])
        row[0] += 1
        row[1] = min(row[1], when)
        if when >= row[2]:   # the limit of the latest kill
            row[2], row[4] = when, limit or row[4]
        row[3] = max(row[3], lasted)
    out = []
    for (script, arg), (n, first, last, longest, limit) in sorted(seen.items()):
        name = f"{script} {arg}".strip()
        bad = limit >= TIMEOUT_EXEC_ERROR_S if script == "exec" else script in TIMEOUT_ERROR
        level = cfg.levels.get("engine") or ("error" if bad else "warn")
        out.append(Alert(cfg.project, f"hook-timeout:{name.replace(' ', '-')}", level, "engine", f"hook {name}",
                         f"hook {name} killed at its {limit} s timeout {n} time(s) in {ERROR_HOURS} h (last "
                         f"{_short(last)}, {longest:.1f} s); the transcripts' hook_cancelled entries, brain perf "
                         "--engine", _iso(first), "timeout"))
    return out


def _live_now(tree, session: str, m: dict, mtime: float, floor: float) -> int:
    """The live children of the master ``session`` now: read from the session tree when it knows the master (0 once
    the master itself is archived or ended, whatever its state file's age, and 0 for the state of a transcript the
    app's master has left, e.g. after a /clear: its current transcript has its own state); else the count its last
    check kept, while that state is under MASTER_HOURS old (review of #34, finding 26).

    Assumption, not yet checked against a real /clear in the desktop app: after a /clear the app moves its file's
    ``cliSessionId`` to the new transcript (``sessions.host_for`` assumes the same). Were the app to keep the old id,
    both would go wrong: the current transcript's state has no ``host_id`` then (host_for refuses it) and counts 0, so
    the master past 80 % now raises no alert of its own; and the earlier transcript's state, whose ``host_id`` and
    session still match the app's node, keeps counting its live children: a stale alert at its pre-/clear pct until the
    master or all of its children are archived or that state is pruned (budget.KEEP_DAYS)."""
    from . import sessions

    key = tree.key_of(m.get("host_id") or "") or tree.key_of(session)
    if not key:
        return int(m.get("live") or 0) if mtime >= floor else 0
    node = tree.nodes[key]
    if not sessions.alive(node, tree.ends) or (node.get("session") or session) != session:
        return 0
    return sum(1 for k in tree.children.get(key, []) if sessions.alive(tree.nodes[k], tree.ends))


def _masters(gaps: Gaps | None) -> list[tuple[Path, float, dict]]:
    """Each session's budget state that holds a master's summary: (its file, when it was written, the summary); those
    that cannot be read, held by their writer or cut short, are in ``gaps``."""
    from . import budget

    out: list[tuple[Path, float, dict]] = []
    read: set[str] = set()   # the masters whose state was read: another's file, unread, says nothing of theirs
    try:
        for f in sorted(budget.state_dir().glob("*.json")):
            m, why = budget.master_read(f.stem)
            if why and gaps is not None:
                gaps.add("session", f"{f.stem}: {why}", lambda key, was: key not in read)
            if m:
                read.add(clean_key(f"session:master:{m.get('host_id') or f.stem}"))
                out.append((f, f.stat().st_mtime if f.exists() else 0.0, m))   # 0: pruned meanwhile
    except OSError as exc:
        if gaps is not None:
            gaps.add("session", f"the budget states: {type(exc).__name__}")
        return []
    return out


def master_alerts(cfg: Config, now: datetime, gaps: Gaps | None = None) -> list[Alert]:
    """A master past 80 % of its budget that still has live children (wi-brain-master-watch, ST-4): the budget
    watch's state of each session (``<BRAIN_HOME>/budget/<session>.json``, its ``master``: its pct), its liveness and
    its live children read from the session tree now (:func:`_live_now`); key ``session:master:<id>``, warn from
    80 %, error from 90 %."""
    from . import sessions

    out = []
    floor = now.timestamp() - MASTER_HOURS * 3600
    tree = None
    for f, mtime, m in _masters(gaps):
        if m.get("pct", 0) < 80:
            continue
        if tree is None:  # read once, and only when a master is past 80 %
            starts, ends = sessions.ledger_events(now.timestamp())
            tree = sessions.Tree(sessions.app_index(), starts, None, ends)
        live = _live_now(tree, f.stem, m, mtime, floor)
        if not live:
            continue
        who = m.get("host_id") or f.stem
        level = cfg.levels.get("session") or ("error" if m["pct"] >= 90 else "warn")
        out.append(Alert(cfg.project, f"session:master:{who}", level, "session", who,
                         f"master {who} at {m['pct']:.0f} % of its budget with {live} live child(ren): it starts "
                         "no new child, hands over to a fresh master and drains (ST-3); brain sessions show " + who,
                         _iso(datetime.fromtimestamp(m.get("at") or mtime, timezone.utc))))
    return out


def child_alerts(cfg: Config, rows, last_open: dict | None = None) -> list[Alert]:
    """A child stalled mid-lot (brain.childwatch.stalled rows): key ``child:<id>``. One whose folder or transcript
    could not be read this pass keeps its last known alert (``last_open``, as a main checkout's) unless its turn is
    known to have ended, so a slow disk neither resolves it nor rings a second time. ``rows`` None, a probe that
    failed or was not run: every one keeps it."""
    from . import childwatch
    out = []
    if rows is None:
        return [Alert(cfg.project, key, was["level"], "child", was.get("subject") or "", was["message"],
                      was.get("since") or "") for key, was in (last_open or {}).items()
                if was.get("source") == "child" and was.get("level") in RANK and was.get("message")]
    for r in rows:
        a = Alert(cfg.project, f"child:{r['host_id'] or r['session']}", cfg.levels.get("child") or childwatch.level(r),
                  "child", r["name"] or r["host_id"] or r["session"], childwatch.describe(r))
        was = (last_open or {}).get(a.key) or {}
        if r.get("error") and r["how"] != "idle" and was.get("message") \
                and RANK.get(was.get("level"), -1) > RANK[a.level]:
            a = Alert(cfg.project, a.key, was["level"], "child", a.subject, was["message"], was.get("since") or "")
        out.append(a)
    return out


def probe_alerts(cfg: Config, rows) -> list[Alert]:
    """Each dependency probe that is not OK (brain.depprobes's rows): key ``probe:<name>``, at its level (or
    ``levels: {probe: ...}``), since it entered its state."""
    from . import depprobes

    if not isinstance(rows, list):
        return []
    return [Alert(cfg.project, f"probe:{r['name']}", cfg.levels.get("probe") or r.get("level") or "warn", "probe",
                  r["name"], depprobes.message(r), str(r.get("since") or ""))
            for r in rows if isinstance(r, dict) and r.get("name") and r.get("state") not in (None, "OK")]


def green_pr_alerts(cfg: Config, data: dict, now: datetime) -> list[Alert]:
    """The green PRs no one merges, in one alert (brain.greenprs's readings): key ``green-prs``."""
    from . import greenprs
    found = greenprs.alert(data, now)
    if not found:
        return []
    level, message, since = found
    return [Alert(cfg.project, greenprs.KEY, cfg.levels.get("green-pr") or level, "green-pr", "green PRs", message,
                  since)]


def carries_engine(p: projects.Project) -> bool:
    """Whether ``p`` shows the engine's own alerts: it is named brain, or its root is the personal brain's."""
    from .selftime import ENGINE

    if p.name == ENGINE:
        return True
    root = paths.personal_root()
    try:
        return bool(root) and p.root.resolve() == root.resolve()
    except OSError:
        return False


def parse_file(text: str) -> list[dict]:
    """A Markdown alert file's blocks: [{date, time, writer, lines: [(level, key, message)]}], in file order."""
    blocks, cur = [], None
    for line in text.splitlines():
        h = FILE_HEAD.match(line.strip())
        if h:
            cur = {"date": h.group(1), "time": h.group(2) or "", "writer": (h.group(3) or "").strip(), "lines": []}
            blocks.append(cur)
            continue
        m = FILE_LINE.match(line)
        if m and cur is not None:
            cur["lines"].append((FILE_LEVEL[m.group(1)], m.group(2), m.group(3)))
    return blocks


def _latest(blocks: list[dict]) -> list[dict]:
    """Each writer's latest block that has lines."""
    latest: dict[str, dict] = {}
    for b in blocks:
        if b["lines"] and (b["writer"] not in latest or b["date"] >= latest[b["writer"]]["date"]):
            latest[b["writer"]] = b
    return list(latest.values())


def file_alerts(cfg: Config, root: Path, now: datetime, gaps: Gaps | None = None) -> list[Alert]:
    """Each writer's latest block of each alert file, when it is FILE_DAYS old or less. A file that cannot be read
    (``gaps``) keeps the alerts it raised, for as long: their message names their file and their block's day."""
    out: dict[str, Alert] = {}
    oldest = (now - timedelta(days=FILE_DAYS)).strftime("%Y-%m-%d")
    for f in cfg.files:
        # named with its repo's folder (demo/notes/alerts.md, trade-desk/notes/alerts.md)
        base, path = Path(os.path.normpath(root.parent)), Path(os.path.normpath(f))
        rel = path.relative_to(base).as_posix() if path.is_relative_to(base) else path.as_posix()
        try:
            blocks = parse_file(f.read_text(encoding="utf-8", errors="replace"))
        except OSError as exc:
            if gaps is not None:
                why = "not found" if isinstance(exc, FileNotFoundError) else type(exc).__name__
                gaps.add("file", f"{rel} {why}", lambda key, was, rel=rel: f" ({rel}, " in was["message"]
                         and was["message"][-11:-1] >= oldest)
            continue
        for b in _latest(blocks):
            day = _ts(f"{b['date']}T00:00:00Z")
            if not day or day < now - timedelta(days=FILE_DAYS):
                continue
            for lvl, k, msg in b["lines"]:
                subject = k.split(":", 1)[-1]
                out[k] = Alert(cfg.project, k, cfg.levels.get("file") or lvl, "file", subject,
                               f"{msg} ({rel}, {b['writer'] or 'no writer'} {b['date']})", f"{b['date']}T00:00:00Z")
    return list(out.values())


# --- the main checkouts (wi-brain-main-checkout-clean) ---

CHECKOUT_IGNORED = ".claude/worktrees"   # the worktrees Claude Code makes inside a main checkout: not its files


def _porcelain(path: Path) -> tuple[list[str] | None, str]:
    """(the entries of ``git status --porcelain`` in ``path``, each ``XY name``, '' ) or (None, why it could not be
    read): git missing, slow (CHECKOUT_TIMEOUT), or failing. ``--no-optional-locks``: a background read never takes
    ``.git/index.lock``, which would fail a pull or a merge running there at the same moment. CHECKOUT_IGNORED is
    left out (a nested worktree shows as an untracked folder); ignored files are not listed (no ``--ignored``)."""
    try:
        r = subprocess.run(["git", "--no-optional-locks", "-c", "core.quotePath=false", "-C", str(path), "status",
                            "--porcelain=v1", "-z", "--untracked-files=normal", "--", ".",
                            f":(exclude){CHECKOUT_IGNORED}"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=CHECKOUT_TIMEOUT, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return None, f"git status took over {CHECKOUT_TIMEOUT:g} s"
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"git status: {type(exc).__name__}"
    if r.returncode != 0:
        err = (r.stderr or "").strip().splitlines()
        return None, f"git status: {err[-1] if err else f'exit {r.returncode}'}"
    out, records = [], iter(r.stdout.split("\0"))
    for rec in records:
        if len(rec.strip()) < 4:
            continue
        out.append(rec)
        if "R" in rec[:2] or "C" in rec[:2]:
            next(records, None)   # -z: a rename's or a copy's old name follows it
    return out, ""


@dataclass
class Checkouts:
    """One run's main checkouts across its projects (brain status, brain alerts, the cockpit's probe): each read
    once and carried by one project, the registered project whose root it is, else the first of the run that lists
    it, so one stray file is one alert, not one per project that spans the repo."""
    owners: dict[str, str] = field(default_factory=dict)    # a checkout's key -> the project whose root it is
    carrier: dict[str, str] = field(default_factory=dict)   # -> the project of this run that carries it
    read: dict[str, tuple] = field(default_factory=dict)    # -> _porcelain's answer
    branch_carrier: dict[str, str] = field(default_factory=dict)   # a repo's folder -> the project carrying its branches
    prs: bool = True    # read the hanging branches' PRs (one gh call per repo where some hang): a squash-merged branch
                        # is merged in brain status and the cockpit as in brain alerts


def _ckey(path: str | Path) -> str:
    return os.path.normcase(os.path.normpath(str(Path(path).resolve())))


def checkouts(root: Path | None = None) -> Checkouts:
    """A run's :class:`Checkouts`, its owners read from the registry (the run's projects came from it)."""
    owners: dict[str, str] = {}
    for q in projects.load(root).values():
        try:
            spans = {_ckey(r.path) for r in projects.repos_of(q)}
            if q.root.is_dir() and _ckey(q.root) in spans:   # its root is one of its repos: it carries that checkout
                owners.setdefault(_ckey(q.root), q.name)
        except (ValueError, OSError):   # its own turn says it: a RepoError, another drive's path, a dead share
            continue
    return Checkouts(owners=owners)


ABSENT = "not on this machine"


def _unread_repo(r) -> dict | None:
    """The row of a repo that was not read. Its folder is not there (``absent``: a disk not mounted, a clone of another
    machine): it raises nothing, and says that nothing is known of the repo. Or it is under a ``.git``, and git did not
    answer (a slow disk, a repo it refuses). None for a folder in no repo."""
    row = {"repo": r.name, "path": r.path.as_posix()}
    if not r.path.is_dir():
        return {**row, "error": ABSENT, "absent": True}
    held = any(os.path.lexists(d / ".git") for d in (r.path, *r.path.parents))
    return {**row, "error": "git did not answer"} if held else None


def _unlisted(exc: Exception) -> dict:
    """The row that says the project's repos cannot be listed (brain check says it too)."""
    return {"repo": "", "path": "", "error": f"its repos cannot be listed: {exc}"}


def checkout_rows(p: projects.Project, scope: Checkouts | None = None) -> list[dict]:
    """Each main checkout of ``p``'s repos (a worktree's repo: its main checkout) that ``p`` carries in ``scope``
    (:class:`Checkouts`; None: a scope of its own), with what ``git status --porcelain`` lists there: [{repo, path,
    files} or {repo, path, error}, ``absent`` for a repo that is not on this machine]. A main checkout is where the
    services and scheduled tasks run and the owner pulls: a session writes in a worktree, never there. Zero token: git
    only."""
    scope = scope if scope is not None else checkouts()
    try:
        repos = projects.repos_of(p)
    except projects.RepoError as exc:
        return [_unlisted(exc)]
    out: dict[str, dict] = {}   # by checkout: a repo listed twice is one row
    for r in repos:
        main = paths.main_checkout(r.path) if r.path.exists() else None
        there = main is not None and main.is_dir()
        key = _ckey(main if there else r.path)
        mine = scope.carrier.setdefault(key, scope.owners.get(key) or p.name) == p.name   # else another project says it
        row = _checkout_row(r, main, key, scope) if there and mine else None if there else _unread_repo(r)
        if row and key not in out and (mine or row.get("absent")):
            out[key] = row
    return list(out.values())


def _checkout_row(r, main: Path, key: str, scope: Checkouts) -> dict:
    """What ``git status`` lists in the main checkout ``main`` of the repo ``r``, read once a run."""
    if key not in scope.read:
        scope.read[key] = _porcelain(main)
    lines, why = scope.read[key]
    return {"repo": r.name, "path": main.as_posix(), **({"files": lines} if lines is not None else {"error": why})}


def last_session_in(path: str, starts: dict[str, dict] | None = None) -> dict:
    """The last session whose working folder was ``path`` (the ledger's SessionStart events, brain.sessions), {} when
    none: who to ask about the files left there."""
    if starts is None:
        from . import sessions
        starts, _ = sessions.ledger_events()
    key = os.path.normcase(os.path.normpath(path))
    there = [s for s in starts.values()
             if s.get("cwd") and os.path.normcase(os.path.normpath(str(s["cwd"]))) == key]
    return max(there, key=lambda s: str(s.get("started") or ""), default={})


UNREAD = "cannot tell whether it is clean"


def checkout_alerts(cfg: Config, rows, starts: dict[str, dict] | None = None,
                    last_open: dict | None = None) -> list[Alert]:
    """A main checkout with modified or untracked files: a warn (the files a merge or a pull trips on, and that the
    owner did not leave; a project's ``levels: {checkout: ...}``), with the last session that worked there; one that
    cannot be read is said at info. One key per checkout, ``checkout:<repo>``: a pass that cannot read a dirty
    checkout keeps its last known alert (``last_open``: the project's open alerts of the last notify pass), so a slow
    disk neither resolves it nor raises it again. ``rows``: :func:`checkout_rows`, None when not probed; one that names
    a repo not on this machine, or none, raises nothing (brain.alertgaps keeps its open alert)."""
    rows = [row for row in rows or [] if row.get("path") and not row.get("absent")]
    if starts is None and any(row.get("files") for row in rows):
        from . import sessions
        starts, _ = sessions.ledger_events()   # read once for every dirty checkout
    out = []
    for row in rows:
        if row.get("error"):
            out.append(_unread(cfg, row, (last_open or {}).get(clean_key(f"checkout:{row['repo']}")) or {}))
        elif row.get("files"):
            out.append(_dirty(cfg, row, starts or {}))
    return out


def _unread(cfg: Config, row: dict, was: dict) -> Alert:
    """A checkout git could not read: its last known alert when it was dirty (``was``), else said at info."""
    repo, key = row["repo"], f"checkout:{row['repo']}"
    if was.get("level") in RANK and was.get("message") and UNREAD not in was["message"]:   # dirty when last read
        return Alert(cfg.project, key, was["level"], "checkout", repo, was["message"], was.get("since") or "")
    return Alert(cfg.project, key, "info", "checkout", repo, f"main checkout {row['path']}: {UNREAD} ({row['error']})")


def _dirty(cfg: Config, row: dict, starts: dict[str, dict]) -> Alert:
    """A checkout with modified or untracked files: the first ones named, and the last session that worked there."""
    repo, where, files = row["repo"], row["path"], row["files"]
    shown = ", ".join(json.dumps(ln[3:], ensure_ascii=False) for ln in files[:CHECKOUT_SHOWN])
    more = f" and {len(files) - CHECKOUT_SHOWN} more" if len(files) > CHECKOUT_SHOWN else ""
    who = last_session_in(where, starts)
    by = (f"; the last session there: {who.get('name') or who.get('host_id') or who.get('session')} "
          f"(started {who.get('started') or '?'})" if who else "; no session of the ledger worked there")
    return Alert(cfg.project, f"checkout:{repo}", cfg.levels.get("checkout") or "warn", "checkout", repo,
                 f"main checkout {where} holds {len(files)} modified or untracked file(s): {shown}{more}: work "
                 f"belongs in a worktree (git status there, then restore or move it){by}")


def branch_rows(p: projects.Project, scope: Checkouts | None = None) -> list[dict]:
    """``p``'s repos' unmerged idle branches (brain.branches.project_rows), each repo carried by one project of the
    run's ``scope``; its ``prs`` says whether to name their PRs. A repo it left out without a word, its folder not on
    this machine or its git not answering, has a row that says so."""
    from . import branches
    scope = scope if scope is not None else Checkouts()
    owners = {os.path.normcase(os.path.normpath(k)): v for k, v in scope.owners.items()}
    rows = branches.project_rows(p, scope.branch_carrier, prs=scope.prs, owners=owners)
    try:
        repos = projects.repos_of(p)
    except projects.RepoError as exc:
        return [*rows, _unlisted(exc)]
    read = {_ckey(r["path"]) for r in rows if r.get("path")} | {
        _ckey(k) for k, v in scope.branch_carrier.items() if v != p.name}   # another project's to say
    named = {r["repo"] for r in rows}
    left = [r for r in repos if r.name not in named and not _read_as(r, read)]
    return rows + [row for row in map(_unread_repo, left) if row]


def _read_as(r, read: set[str]) -> bool:
    """Whether the repo ``r``'s main checkout is one of ``read`` (its worktree, or listed twice)."""
    main = paths.main_checkout(r.path) if r.path.is_dir() else None
    return main is not None and _ckey(main) in read


def branch_alerts(cfg: Config, rows) -> list[Alert]:
    """A repo with branches not merged into its default branch and idle N days or more: a warn (a project's
    ``levels: {branch: ...}``), key ``branches:<repo>``, the oldest named with their last commit and PR. ``rows``:
    :func:`branch_rows`, None when not probed; a row that could not be read raises none."""
    from . import branches
    out = []
    for d in rows or []:
        hang = d.get("hanging") or []
        if d.get("error") or not hang:
            continue
        shown = ", ".join(branches.describe(h, with_pr=bool(d.get("prs_read"))) for h in hang[:SHOWN])
        more = f" and {len(hang) - SHOWN} more" if len(hang) > SHOWN else ""
        out.append(Alert(cfg.project, f"branches:{d['repo']}", cfg.levels.get("branch") or "warn", "branch",
                         d["repo"], f"{len(hang)} branch(es) of {d['repo']} not merged into {d['default']} and idle "
                         f"{d['days']} days or more ({d['unmerged']} unmerged of {d['total']}): {shown}{more}: "
                         "finish, archive or delete them (brain health branches lists them; brain branches archive)"))
    return out


def premise_rows(p: projects.Project) -> list[dict]:
    """What a sync of ``p``'s stores would record or file (brain.premiseeval.alert_rows), read offline."""
    from . import premiseeval
    return premiseeval.alert_rows(projects.stores_of(p), p.root, p.name)


def premise_alerts(cfg: Config, rows) -> list[Alert]:
    """A status to record or a met trigger to file: info (``levels: {premise: ...}``). ``rows``: :func:`premise_rows`,
    None when not probed; one that says ``unknown`` raises nothing (its check could not be evaluated)."""
    return [Alert(cfg.project, r["key"], cfg.levels.get("premise") or "info", "premise", r["subject"], r["message"])
            for r in rows or [] if isinstance(r, dict) and r.get("key") and not r.get("unknown")]


def ready_rows(root: Path | None, now: datetime) -> dict[str, list[dict]]:
    """Each project's items free to start since their last prerequisite was met (brain.ready.alert_rows), from every
    store of the registry read once (an item may wait on another store's). What could not be read (a store, the
    engine's releases) is one row of the brain's own project, so that a short list is never taken for a whole one."""
    return ready_read(root, now)[0]


def ready_read(root: Path | None, now: datetime) -> tuple[dict[str, list[dict]], str]:
    """(:func:`ready_rows`, why an item of any project may be missing from them: a store or the engine's releases that
    could not be read, '' when all were)."""
    from . import backlog, ready
    if projects.registry_file(root) is None:
        return {}, ""
    try:
        b = backlog.read(root or Path.cwd(), overlay=False)
    except Exception as exc:  # noqa: BLE001 - a root on a share that does not answer, a registry's file
        return {}, f"{type(exc).__name__}: {exc}"
    out = {name: ready.alert_rows(rows) for name, rows in b.ready_by_project(now.date()).items()}
    missing = [e for e in b.errors if b.plan.gate.state != "off" or e not in b.plan.gate.lines()]
    if missing:   # a machine with no engine clone is no fault: brain next says it, the pass does not
        for name, part in b.parts.items():
            if carries_engine(part.project):
                out.setdefault(name, []).append({"key": "ready:not-read", "subject": "ready", "message":
                                                 f"not read for the items free to start: {'; '.join(missing)}"[:400]})
    for nid, name, dep in _lost(b):
        out.setdefault(name, []).append({"key": f"ready:{nid}", "subject": nid, "unknown":
                                         f"waits on {dep}, in no store of this machine"})
    return out, "; ".join(_hiding(b, missing))


def _lost(b) -> list[tuple[str, str, str]]:
    """(item, its project, prerequisite) of each item of the backlog ``b`` to do that waits on an id no store read
    holds, when a project is not here (renamed, not mounted): whether it is free to start is not known."""
    if not any(part.plan is None and part.note for part in b.parts.values()):
        return []
    return [(nid, b.home[nid], dep) for nid, deps in b.plan.deps.items()
            if nid in b.home and b.plan.status(nid) == "todo" for dep in deps if dep not in b.plan.nodes]


def _hiding(b, missing: list[str]) -> list[str]:
    """Those of the backlog's errors ``missing`` that may hide an item free to start: a store or the engine's releases
    not read (an id two stores hold hides none), and the projects whose root does not answer, read as not here."""
    unread = {*b.plan.gate.lines(), *(f"{name}: {part.note}" for name, part in b.parts.items() if part.note)}
    out = [e for e in missing if e in unread]
    for name, part in b.parts.items():
        try:
            _there(part.project.root)
        except OSError as exc:
            out.append(f"{name}: {type(exc).__name__}: {exc}")
    return out


def ready_alerts(cfg: Config, rows) -> list[Alert]:
    """An item free to start: info (``levels: {ready: ...}``). ``rows``: one project's of :func:`ready_rows`, None
    when not probed."""
    return [Alert(cfg.project, r["key"], cfg.levels.get("ready") or "info", "ready", r["subject"], r["message"])
            for r in rows or [] if isinstance(r, dict) and r.get("key") and not r.get("unknown")]


def _loops_of(root: Path, gaps: Gaps | None) -> list[dict]:
    """The loops of ``root``'s loops file; ``gaps``: the file, or the entries, that could not be read."""
    from . import loops
    try:
        if not _there(root / loops.FILE) or not loops.applies(root):
            return []
    except OSError as exc:
        if gaps is not None:
            gaps.add("loop", f"{loops.FILE}: {type(exc).__name__}")
        return []
    rep = loops.read(root, strict=False)
    why = (rep.errors or [w for w in rep.warnings if w.endswith(loops.LEFT_UNREAD)])[:1]
    if gaps is not None and why:   # every loop when none could be read, else the entries that cannot be judged
        odd = {clean_key(f"loop:{x.get('id')}") for x in rep.loops if not loops.period_seconds(x.get("period"))
               or not loops.last_run(x.get("last_run"))}
        gaps.add("loop", why[0], (lambda key, was: key in odd) if rep.loops else None, said=not rep.loops)
    return rep.loops


def loop_alerts(cfg: Config, p: projects.Project, now: datetime, gaps: Gaps | None = None) -> list[Alert]:
    """The macro loops of ``p``'s root two periods past their last run (brain.loops.missed): warn. The root's owner
    only, as its records; a loops file that cannot be read is brain check's to say, and keeps its open alerts
    (``gaps``)."""
    from . import loops
    if p.shares_root_with:
        return []
    return [Alert(cfg.project, r["key"], cfg.levels.get("loop") or "warn", "loop", r["subject"], r["message"])
            for r in loops.missed(_loops_of(p.root, gaps), now)]


def sampler_alerts(cfg: Config, p: projects.Project, now: datetime, gaps: Gaps | None = None) -> list[Alert]:
    """The machine's sampler ``p`` declares, installed here, when its ticks stopped (brain.schedule.watch_sampler). A
    bad schedules: entry is brain check's to say, and keeps the open alert (``gaps``)."""
    from . import schedule
    record = schedule.record_state()
    if record.status == "unreadable" and gaps is not None:   # which tasks are installed here
        gaps.add("sampler", record.refusal())
    try:
        w = schedule.watch_sampler(schedule.parse(p), now=now)
    except schedule.ScheduleError as exc:
        if gaps is not None:
            gaps.add("sampler", str(exc))
        return []
    if not w or not w["silent"]:
        return []
    return [Alert(cfg.project, "sampler:silent", cfg.levels.get("sampler") or "warn", "sampler", w["schedule"],
                  f"the machine's history has stopped: {w['line']}", w["last"] or "")]


# --- one project ---

def _sorted(alerts: list[Alert]) -> list[Alert]:
    return sorted(alerts, key=lambda a: (-RANK[a.level], a.source, a.key))


def of_project(p: projects.Project, *, stacks_rows=None, index_rows=None, audit=None, sched: dict | None = None,
               watched: set[str] | None = None, now: datetime | None = None, probe_rows=None,
               checkout_rows=None, last_open: dict | None = None, branch_rows=None, premise_rows=None,
               child_rows=None, ready_rows=None) -> list[Alert]:
    """The open alerts of ``p`` (:func:`read_project`, without what could not be read)."""
    return read_project(p, stacks_rows=stacks_rows, index_rows=index_rows, audit=audit, sched=sched, watched=watched,
                        now=now, probe_rows=probe_rows, checkout_rows=checkout_rows, last_open=last_open,
                        branch_rows=branch_rows, premise_rows=premise_rows, child_rows=child_rows,
                        ready_rows=ready_rows)[0]


def read_project(p: projects.Project, *, stacks_rows=None, index_rows=None, audit=None, sched: dict | None = None,
                 watched: set[str] | None = None, now: datetime | None = None, probe_rows=None, checkout_rows=None,
                 last_open: dict | None = None, branch_rows=None, premise_rows=None, child_rows=None, ready_rows=None,
                 failed: Mapping[str, str] | None = None, bad_stacks: str = "") -> tuple[list[Alert], dict[str, str]]:
    """(the open alerts of ``p``, {source: why it was not read}) from what was measured (brain.status's stacks, code
    index, audit and main checkout rows; None when not probed), the scheduler's rows (read_scheduler; None or {} when
    not read) and, for the brain's own project, the dependency probes' rows (None: their last run,
    brain.depprobes.last). ``failed``: why a measured source has no rows, when it is an error; ``bad_stacks``: why the
    project's own ``stacks:`` could not be read. ``last_open``: the
    project's open alerts of the last notify pass: those of a source that was not read, whatever the reason, are still
    open as that pass left them (brain.alertgaps), but one an event resolved since it opened: ``brain alerts resolve
    KEY`` ends an alert whose source will not come back. Raises AlertsError."""
    from . import alertdoubt, alertgaps
    now = now or _now()
    cfg, recorded = config(p), last_open
    read = _read_events(p.name, cfg.events, now)
    cfg.tasks = tasks_here(p, cfg, sched or {}, read)
    events, base = read.rows, audit_baseline(p.root) if audit else None
    last_open = alertgaps.still_open(recorded, events)
    gaps = alertgaps.gather(cfg, read, failed or {}, sched=sched or {}, stacks_rows=stacks_rows,
                            index_rows=index_rows, audit=audit, base=base,
                            rows={"checkout": checkout_rows, "branch": branch_rows, "premise": premise_rows,
                                  "ready": ready_rows, "child": child_rows})
    out = scheduler_alerts(cfg, sched or {}, events, now)
    out += stack_alerts(cfg, stacks_rows, watched or set(), bad_stacks)
    out += index_alerts(cfg, index_rows)
    out += audit_alerts(cfg, audit, base)
    out += event_alerts(cfg, events, now)
    out += file_alerts(cfg, p.root, now, gaps)
    out += checkout_alerts(cfg, checkout_rows, last_open=last_open)
    out += branch_alerts(cfg, branch_rows)
    out += premise_alerts(cfg, premise_rows)
    out += ready_alerts(cfg, ready_rows)
    out += loop_alerts(cfg, p, now, gaps)
    out += sampler_alerts(cfg, p, now, gaps)
    if carries_engine(p):
        out += child_alerts(cfg, child_rows, last_open) + _engine_side(cfg, now, gaps, probe_rows)
    out = alertdoubt.rung(out, cfg, read, recorded, last_open, gaps, now)
    alertgaps.overruled(out, recorded, events, now)
    out += gaps.kept(cfg.project, last_open, {a.key for a in out})
    seen, unique = set(), []
    for a in _sorted(out):
        if a.key not in seen:
            seen.add(a.key)
            unique.append(a)
    return unique, gaps.said()


def _engine_side(cfg: Config, now: datetime, gaps: Gaps, probe_rows) -> list[Alert]:
    """The alerts the brain's own project carries (:func:`carries_engine`), its children's aside: the engine's errors
    and killed hooks, the masters, the dependency probes and the green PRs."""
    from . import depprobes, greenprs
    if paths.other_brain():   # another brain shown to read: this machine's news are its owner's
        return []
    if probe_rows is None:
        probe_rows = depprobes.last()["probes"]
        for name, why in depprobes.unread().items():
            gaps.add("probe", why, (lambda key, was, one=f"probe:{name}": key == one) if name else None)
    green = greenprs.last()
    if not green:   # no reading here, or its cache lost
        gaps.add("green-pr")
    return (engine_alerts(cfg, now, gaps) + hook_timeout_alerts(cfg, now, gaps) + master_alerts(cfg, now, gaps)
            + probe_alerts(cfg, probe_rows) + green_pr_alerts(cfg, green, now))


def summary(alerts: list[Alert], last_pass: str | None) -> dict:
    """What brain status shows: the counts by level and the open alerts."""
    counts = {lvl: sum(1 for a in alerts if a.level == lvl) for lvl in reversed(LEVELS)}
    return {"open": len(alerts), "counts": {k: v for k, v in counts.items() if v},
            "alerts": [a.to_json() for a in alerts], "last_pass": last_pass}


# --- every project (brain alerts) ---

def run(projs: list[projects.Project], *, quick: bool = False, root: Path | None = None) -> dict:
    """{projects: [{project, found, open, counts, alerts, last_pass, unread?} or {project, found, error}], quick}: brain
    status's probes (stacks, code index, audit, main checkouts: brain.status.probed; none with ``quick``), the
    scheduler, this machine's dependency probes (brain.depprobes) and the green PRs that wait (brain.greenprs), both
    run and recorded when the brain's own project is in scope (their last run with ``quick``), read once for every
    project. A project whose reading breaks has an ``error`` and keeps its state: it stops no other's."""
    from . import depprobes, greenprs, status  # here: brain.status imports this module
    from .capture import _log_error

    if not quick and any(carries_engine(p) for p in projs):
        depprobes.run()   # recorded: the brain's own project's alerts below read these two runs
        greenprs.run(root)
    try:
        stack_reg, index = status._probes(root, quick)
    except Exception as exc:  # noqa: BLE001 - no stack nor index was read; the other sources are
        _log_error("alerts probes", exc)
        stack_reg = index = exc
    sched = {} if quick else read_scheduler(status._alert_configs(projs))
    last = state_load()
    scope = None if quick else checkouts(root)   # each main checkout read once, carried by one project
    free, unread = ({}, "") if quick else ready_read(root, _now())   # every store of the registry read once
    out = []
    with one_pass():   # what is the same for every project is read once, and forgotten when the pass ends
        for p in projs:
            d = {"project": p.name, "found": True}
            try:
                d["found"] = _there(p.root) and p.root.is_dir()   # raises when no one can tell
                if d["found"]:
                    measured = {} if quick else {"audit": status.audit_of(p),
                                                 **status.probed(p, stack_reg, index, scope),
                                                 "premises": premise_rows(p), "ready": free.get(p.name) or [],
                                                 "failed": {"ready": unread}}
                    d.update(status.alerts_of(p, measured, stack_reg, sched, last))
            except Exception as exc:  # noqa: BLE001 - a disk that fails under one project's reading, say
                _log_error(f"alerts {p.name}", exc)
                d["error"] = f"not read ({type(exc).__name__}: {exc}); its open alerts are as the last pass left them"
            out.append(d)
    return {"projects": out, "quick": quick}


def render(data: dict) -> list[str]:
    lines = []
    for d in data["projects"]:
        if not d["found"]:
            lines.append(f"{d['project']}: not found on this machine")
            continue
        if "error" in d:
            lines.append(f"{d['project']}: alerts: error: {d['error']}")
            continue
        head = f"{d['project']}: {d['open']} open" + (f" ({_counts(d['counts'])})" if d["open"] else "")
        lines.append(head + f"; last notify pass {d['last_pass'] or 'never'}"
                     + (" (--quick: scheduler, stacks, code index, audit and main checkouts not read, their alerts as "
                        "the last pass left them)" if data.get("quick") else ""))
        for a in d["alerts"]:
            lines.append(f"  {a['level'].upper():<8} {a['key']}  {a['message']}")
        lines += [f"  not read {src}: {why}; its open alerts are as the last pass left them"
                  for src, why in (d.get("unread") or {}).items()]
        if d.get("pass"):
            lines.append(f"  pass     {d['pass']['line']}")
    if len(data["projects"]) > 1:
        n = sum(d.get("open", 0) for d in data["projects"])
        lines.append(f"all: {n} open alert(s) in {sum(1 for d in data['projects'] if d.get('open'))} of "
                     f"{len(data['projects'])} project(s)")
    return lines


def _counts(c: dict) -> str:
    return ", ".join(f"{n} {k}" for k, n in c.items())


def status_line(d: dict) -> str:
    """brain status's alerts row."""
    if "error" in d:
        return f"error: {d['error']}"
    w = d.get("pass")
    if w and w.get("silent"):
        return f"{w['line']}; " + status_line({k: v for k, v in d.items() if k != "pass"})
    unread = f"; not read: {', '.join(d['unread'])}" if d.get("unread") else ""
    if not d["open"]:
        return f"none open{unread}; last notify pass {d['last_pass'] or 'never'}" + (f"; {w['line']}" if w else "")
    named = [f"{a['key']} ({a['level']})" for a in d["alerts"][:SHOWN]]
    more = d["open"] - len(named)
    return (f"{d['open']} open: {_counts(d['counts'])}; " + ", ".join(named)
            + (f" and {more} more" if more > 0 else "")
            + f" (brain alerts){unread}; last notify pass {d['last_pass'] or 'never'}"
            + (f"; {w['line']}" if w else ""))


# --- raise, resolve (what a project's writers call instead of a tracked alerts.md) ---

def emit(project: str, key: str, level: str = "warn", message: str = "", *, state: str = "open", task: str = "",
         source: str = "", code: int | str | None = None, link: str = "", ledger: str | Path | None = None,
         at: datetime | None = None) -> dict:
    """Append an alert event (opened, or ``state="resolved"``) to ``$BRAIN_HOME/ledger/alert-<yyyy-mm>.jsonl`` (or
    ``ledger``), under the ledger's lock; the event. Raises ValueError when it does not follow the schema."""
    if level not in LEVELS:
        raise ValueError(f"level {level!r}: one of {', '.join(LEVELS)}")
    ev = {"v": 1, "kind": "alert", "at": timing.iso(at or _now()), "host": timing.host(), "project": project,
          "task": timing._clean(task or key, timing.TASK_MAX), "key": key, "severity": level, "state": state,
          "source": source, "message": timing._clean(message, 500) if message else "", "code": code,
          "link": link, "pid": os.getpid()}
    ev = {k: v for k, v in ev.items() if v not in (None, "")}
    timing.write_event(ev, ledger)
    return ev


# --- the notify pass ---

def state_dir() -> Path:
    return paths.brain_home() / "alerts"


OPEN_TEXTS = ("level", "message", "source", "subject", "since", "sent")   # an open alert's fields
EXPIRED = "expired, never resolved: "   # how the message of an alert that aged out starts
RETRIED = ("failed", "unset", "throttled")   # the sends that did not leave and are due: tried again by each pass
STATE_V = 1   # truth-local (brain.stateio): v 1 stays unwritten, so that 0.2.5 reads every key as a project


def _state_shape(data: dict) -> str:
    bad = sorted(k for k, r in data.items() if not isinstance(r, dict))
    return f"{', '.join(bad[:3])} not an object" if bad else ""


def state(write: bool = False) -> stateio.State:
    """The alerts already sent and the last pass on this machine, under brain.stateio's policy (set aside only to
    write). Another tool may have written them, or an older engine: the keys are written as an alert's are, and what is
    not an alert, or a field that is no text, is left out."""
    loaded = stateio.load(state_dir() / "state.json", known=STATE_V, check=_state_shape, aside=write)
    for name, row in loaded.data.items():
        if name != "_pass" and isinstance(row, dict) and "open" in row:   # a newer brain's file is not checked
            was = row["open"] if isinstance(row["open"], dict) else {}
            row["open"] = {clean_key(key): {k: v for k, v in a.items() if k not in OPEN_TEXTS or isinstance(v, str)}
                           for key, a in was.items() if isinstance(a, dict) and clean_key(key)}
    return loaded


def state_load() -> dict:
    if paths.other_brain():   # one's own, found by name alone: nothing of it is the other brain's
        return {}
    return state().data


def _state_save(data: dict) -> None:
    stateio.save(state(write=True), data, write_v=False)


def _history(a: dict, project: str, state: str, now: datetime) -> dict:
    return {k: v for k, v in {
        "v": 1, "kind": "alert", "at": timing.iso(now), "host": socket.gethostname() or "unknown", "project": project,
        "task": (timing._clean(a.get("subject") or "", timing.TASK_MAX) or timing._clean(a["key"], timing.TASK_MAX)
                 or "unnamed"), "key": a["key"],
        "severity": a["level"], "state": state, "source": a.get("source") or "", "message":
        timing._clean(a.get("message") or "", 500)}.items() if v not in (None, "")}


def _later(was: str | None, found: str | None) -> str:
    """The later opening of an alert: the one recorded, or the one its source says (raised again since)."""
    a, b = _ts(was), _ts(found)
    return (found if a is None or b and b > a else was) or ""


def changes(prev: dict, alerts: list[dict]) -> tuple[list[dict], list[dict]]:
    """(the alerts to send: new, level risen or never delivered, one the throttle held back (brain.alertthrottle) and a
    ``notify:`` that could not be used included; the previous ones now closed)."""
    now_keys = {a["key"] for a in alerts}
    send = []
    for a in alerts:
        p = prev.get(a["key"])
        if p is None or RANK[a["level"]] > RANK.get(p.get("level"), -1) or p.get("sent") in RETRIED \
                or str(p.get("sent")).startswith("not sent: "):
            send.append(a)
    closed = [{"key": k, **v} for k, v in prev.items() if k not in now_keys]
    return send, closed


def _expired(p: projects.Project | None, c: dict, now: datetime) -> bool:
    """Whether the closed alert ``c`` of an alert event aged out: no event, the older ledger files' included, tells that
    it was resolved, the one that opened it left the ledger's two months. An error event's alert closes by its day
    (:func:`event_alerts`)."""
    if p is None or c.get("source") != "events" or _of_error(c["key"], c):
        return False
    try:
        extra = config(p).events
    except AlertsError:   # broken since the reading, whose sends are being made
        return False
    return not _told(_read_events(p.name, extra, now, older=True).rows, c["key"], c.get("since"))


def notify_pass(data: dict, registry: Mapping[str, projects.Project], *, dry_run: bool = False,
                now: datetime | None = None, env: Mapping[str, str] | None = None,
                root: Path | None = None) -> list[str]:
    """Send the changes since the last pass through brain notify and record them (nothing written with
    ``dry_run``); the lines to print. A project whose alerts could not be read keeps its state. ``registry``: the
    projects of this pass, of the registry read at ``root``."""
    from . import alertthrottle
    now = now or _now()
    loaded = state(write=not dry_run)
    if not dry_run and not loaded.writable:   # sent without a record, every pass would send them again
        return [f"nothing sent: {loaded.refusal()}"]
    st = loaded.data
    lines = quiet.release(registry, now=now, dry_run=dry_run, env=env)   # the sum-up of a quiet that has ended
    unset: set[str] = set()
    for d in data["projects"]:
        if d.get("found") and "error" in d:
            lines.append(f"{d['project']}: error: {d['error']}")
        if not d.get("found") or "error" in d:
            continue
        name = d["project"]
        prev = (st.get(name) or {}).get("open") or {}
        send, closed = changes(prev, d["alerts"])
        try:
            cfg = notify.config(registry[name]) if name in registry else None
        except notify.NotifyError as exc:
            cfg, why = None, str(exc)
        else:
            why = "" if cfg else "not in the registry"
        opened: dict[str, dict] = {}
        for a in d["alerts"]:
            p = prev.get(a["key"]) or {}
            opened[a["key"]] = {"level": a["level"], "since": _later(p.get("since"), a.get("since")) or _iso(now),
                                "message": a["message"], "source": a["source"], "subject": a.get("subject", ""),
                                "sent": p.get("sent", "")}
        hist = []
        for a in send:
            missing = [] if dry_run else notify.unset(cfg, a["level"], env)
            if missing:  # said once for the pass, below; sent at the first pass that finds the variable
                unset.update(missing)
                outcome = "unset"
            else:
                outcome = _send(cfg, why, name, a["level"], a["message"], a["key"], dry_run, now, env, queue=False)
                lines.append(f"{name}: {a['level']} {a['key']}: {outcome}")
            opened[a["key"]].update(alertthrottle.held_back(name, a, prev.get(a["key"]) or {}, now)
                                    if outcome == "throttled" else {"sent": outcome})
            hist.append(_history(a, name, "open", now))
        aged = waiting = 0
        for c in closed:
            told = c.get("sent") in alertthrottle.TOLD
            missing = [] if dry_run or not told else notify.unset(cfg, "info", env)
            unset.update(missing)
            word, said = "resolved", c.get("message") or ""
            if _expired(registry.get(name), c, now):   # the history's schema has two states: its message says which
                word, said, aged = "expired", f"{EXPIRED}{said}", aged + 1
            outcome = ("unset" if missing else _send(cfg, why, name, "info", said if word == "expired" else
                                                     f"resolved: {said}", c["key"], dry_run, now, env, force=True)
                       if told else "not sent (its alert was not delivered)")
            lines.append(f"{name}: {word} {c['key']}: {outcome}")
            if outcome.startswith("not sent: "):   # its notify: cannot be used: closed, and said, once it can
                opened[c["key"]], aged, waiting = prev[c["key"]], aged - (word == "expired"), waiting + 1
                continue
            hist.append(_history({**c, "level": c.get("level") or "info", "message": said}, name, "resolved", now))
        if not dry_run:
            for ev in hist:
                try:
                    timing.write_event(ev, state_dir())
                except (ValueError, OSError) as exc:   # the sends are made: the state below must say so
                    lines.append(f"{name}: {ev['key']}: not in the history: {exc}")
            st[name] = {"open": opened, "last_pass": _iso(now)}
        lines.append(f"{name}: {len(d['alerts'])} open, {len(send)} new, risen or retried, "
                     f"{len(closed) - aged - waiting} resolved" + (f", {aged} expired" if aged else "")
                     + (f", {waiting} waiting" if waiting else "")
                     + (" (dry run: nothing recorded)" if dry_run else ""))
    lines += notify.replay(registry, now=now, dry_run=dry_run, env=env, root=root)   # the outbox, after these sends
    if unset:
        lines.append(f"nothing sent: ${', $'.join(sorted(unset))} not set (brain notify setup ntfy); the alerts wait "
                     "for the first pass that finds it")
    if not dry_run:
        from .schedule import clock
        st["_pass"] = {"at": _iso(now), "host": socket.gethostname() or "unknown", "unset": sorted(unset),
                       "clock": clock()}
        try:
            _state_save(st)
        except (stateio.StateError, OSError) as exc:   # a newer brain wrote it meanwhile: said, not a traceback
            lines.append(f"sent, but not recorded (the next pass may send again): {exc}")
    return lines


def _send(cfg, why: str, project: str, level: str, body: str, key: str, dry_run: bool, now: datetime, env,
          queue: bool = True, force: bool = False) -> str:
    """One alert through brain notify: delivered, failed, no-route, throttled, off, dry-run, or why not sent. An
    open alert that fails is sent again by the next pass (``queue=False``); a resolved one goes to the outbox, and
    whatever left less than the throttle ago (``force``): it is sent once for a message that said the alert open, which
    would be the last word otherwise."""
    if cfg is None:
        return f"not sent: {why}"
    msg = notify.Message(project, level, body, source="alerts", key=key)
    try:
        res = notify.send(cfg, msg, dry_run=dry_run, now=now, env=env, queue=queue, force=force)
    except notify.NotifyError as exc:
        return f"not sent: {exc}"
    return res.status

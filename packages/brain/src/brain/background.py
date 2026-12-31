"""The commands a session moved to the background, and the session-end reaper that stops its own survivors
(wi-brain-orphan-process-watch; the owner's decision: a session's own, without asking, never another's).

A Bash or PowerShell call the harness runs in the background (``run_in_background``, or one it moved there past its
timeout) answers at once; its process lives on, and nothing stopped it when the session ended: on one machine two
``tail -f`` of scratchpad logs lived two days and a scratchpad server three, while /tmp filled up.

Two writers, both zero-token hooks (``capture.sh``):

- **record** (PostToolUse on Bash and PowerShell, ``capture.sh post-tool-use background``; bash builtins skip every
  call whose response names no ``backgroundTaskId``): the call's task id and output file
  (``tool_response.backgroundTaskId`` and ``.backgroundOutputPath``, Claude Code's payload), and the process found
  writing that file: on Linux the processes whose descriptor 1 or 2 is the file (``/proc/<pid>/fd``), elsewhere
  ``lsof -t`` when it is on the PATH; the topmost one is the call's shell. One ``started`` line in
  ``<BRAIN_HOME>/sessions/<session_id>.background.jsonl``: its pid, its process group, its start time (``/proc``'s
  clock ticks since boot, else ``ps -o lstart``) and the boot it ran in, so a pid reused since is never taken for it;
  the command's first ``COMMAND_MAX`` characters, secrets dropped. Without a pid (another system, a call already
  done), the line holds ``pid: null``: nothing to stop.
- **reap** (SessionEnd, ``capture.sh session-end``, inside its 2 s): each recorded process still alive and still the
  one recorded (same start, same boot) is stopped with its process group when it leads one (the harness starts each
  shell as its own session leader), else with its descendants; on Linux, a process that still writes a recorded output
  file is stopped too (a child that left the group with setsid). Not at a ``/clear`` or a ``/resume``: Claude Code
  goes on, and so do its background commands (:data:`GOES_ON`). SIGTERM, then SIGKILL after ``GRACE_S`` for what is
  still there. Never the reaper's own process, its parent, its group, or pid 1. What it stopped goes on the session's
  ``session_end`` event (``ledger/events-<month>.jsonl``, ``stopped``) and as one ``stopped`` line in the file.

Only the session's own recorded processes are stopped, never another session's or the owner's (the ADR). The file is
the record the performance observatory's sampler reads (wi-brain-perf-observatory) and that the session's master may
use to stop the same ids. Format: docs/formats.md « Truth-local files » (``sessions/<id>.background.jsonl``).

**awaited** (wi-brain-background-wait) says what a session whose turn has ended still waits for: a command, an agent, a
workflow or a monitor it left to the background, since when, and how long the same kind took it before. Its
transcript alone says it, zero token: the launch in the tool's result, the end in the task's notification (one that
carries a ``<status>``; a monitor's event does not, and one is over once its own time limit has passed), which a quick command's launch may follow, or in a TaskStop. The record above cannot: it holds a command's
start, never an agent, and no end. An agent written to after its end runs again. What the session's process took with it
is not awaited: the session ended or started again since (its SessionStart hook, the ledger's events), the machine did, the
reaper stopped the task, or its recorded process is gone. On Windows, where no process is recorded, a session that crashed
says nothing of it: its tasks read as awaited until it starts again, or a day has gone.

What is shown of a command are words of a closed vocabulary (:func:`_shown`): the programs it runs, their subcommands, and
the names of the script files it runs.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import paths, secretscan, shellread

SUFFIX = ".background.jsonl"
GOES_ON = ("clear", "resume")   # the SessionEnd reasons that end a conversation and leave Claude Code running
V = 1                 # each line's v
COMMAND_MAX = 200     # the command's characters kept on its line
SCAN_MAX = 4096       # the command's characters scanned for secrets before the cut (a secret across it is whole there)
GRACE_S = 0.3         # SIGTERM, then SIGKILL after this long: the SessionEnd hook has 2 s, Python's start included
LSOF_S = 2.0          # lsof's own deadline, where /proc is not there (the record hook is async: 10 s)
PS_S = 0.5            # each ps call's, where /proc is not there (the reaper runs inside SessionEnd's 2 s)
PLAN_S = 1.0          # the reaper plans this long at most, then stops what it found: the hook has 2 s
SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,128}$")   # a session id as a file name, never a path
WAIT_READ = 16 * 1024 * 1024   # how far back a transcript is read for a launch, and for the earlier runs of its kind
WAIT_S = 24 * 3600.0           # a session silent for longer than this waits for nothing: its transcript is not read
WHAT_MAX = 80                  # an awaited command's characters shown


def file_for(session_id: str) -> Path | None:
    """``sessions/<session_id>.background.jsonl``; None for an id that is no plain file name."""
    return paths.sessions_dir() / f"{session_id}{SUFFIX}" if SAFE_ID.match(session_id or "") else None


# --- the processes -------------------------------------------------------------------------------------------------

def _proc() -> Path | None:
    p = Path("/proc")
    return p if (p / "self" / "stat").exists() else None


def _stat(pid: int) -> tuple[int, int, int] | None:
    """(ppid, pgid, start ticks) of ``pid`` from /proc; None when it is gone or /proc is not there."""
    try:
        raw = Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace")
    except OSError:
        return None
    rest = raw[raw.rfind(")") + 2:].split()   # the name may hold spaces and parentheses
    try:
        return int(rest[1]), int(rest[2]), int(rest[19])
    except (IndexError, ValueError):
        return None


def boot_id() -> str:
    try:
        return Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    except OSError:
        return ""


def _ps_start(pid: int) -> str:
    """The start of ``pid`` as ``ps -o lstart`` prints it (where /proc is not there); '' when unknown."""
    ps = shutil.which("ps")
    if not ps:
        return ""
    try:
        out = subprocess.run([ps, "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True, timeout=PS_S)
    except (OSError, subprocess.SubprocessError):
        return ""
    return " ".join(out.stdout.split())


def start_of(pid: int) -> str:
    """What tells this process from a later one with its pid: /proc's start ticks, else ps's start; '' unknown."""
    st = _stat(pid) if _proc() else None
    if st:
        return str(st[2])
    return "" if _proc() else _ps_start(pid)


def _pgid(pid: int) -> int | None:
    try:
        return os.getpgid(pid)
    except (OSError, AttributeError):
        return None


def ppid_of(pid: int) -> int | None:
    """The parent of ``pid``: /proc, else ``ps -o ppid``; None when unknown."""
    if _proc():
        st = _stat(pid)
        return st[0] if st else None
    ps = shutil.which("ps")
    try:
        out = subprocess.run([ps, "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True,
                             timeout=PS_S) if ps else None
    except (OSError, subprocess.SubprocessError):
        return None
    word = out.stdout.strip() if out else ""
    return int(word) if word.isdigit() else None


def _lsof_writers(want: set[str]) -> list[int]:
    """``lsof -t -a -d 1,2`` on each file: the processes whose descriptor 1 or 2 is it, never a reader of it."""
    lsof = shutil.which("lsof")
    pids: set[int] = set()
    for o in want if lsof else ():
        try:
            out = subprocess.run([lsof, "-t", "-a", "-d", "1,2", "--", o], capture_output=True, text=True,
                                 timeout=LSOF_S)
        except (OSError, subprocess.SubprocessError):
            continue
        pids.update(int(x) for x in out.stdout.split() if x.isdigit())
    return sorted(pids)


def proc_writers(outputs: list[str], end: float = math.inf) -> dict[str, list[int]]:
    """{output: the processes whose descriptor 1 or 2 is it}, in one walk of /proc for every file ({} without
    /proc), each output as given; the walk stops at ``end`` (time.monotonic) with what it found."""
    proc = _proc()
    real = {os.path.realpath(o): o for o in outputs if o}
    found: dict[str, list[int]] = {}
    if proc is None or not real:
        return found
    me = os.getpid()
    for d in proc.iterdir():
        if time.monotonic() > end:
            break
        if not d.name.isdigit() or int(d.name) == me:
            continue
        for fd in ("1", "2"):
            try:
                target = os.readlink(d / "fd" / fd)
            except OSError:
                continue
            if target in real:
                found.setdefault(real[target], []).append(int(d.name))
                break
    return found


def writers(outputs: list[str]) -> list[int]:
    """The processes whose descriptor 1 or 2 is one of ``outputs`` (Linux /proc), else ``lsof`` on each."""
    want = {os.path.realpath(o) for o in outputs if o}
    if not want:
        return []
    if _proc() is None:
        return _lsof_writers(want)
    return sorted({p for pids in proc_writers(list(want)).values() for p in pids})


def _children(end: float = math.inf) -> dict[int, list[int]]:
    """{a process: its children}, in one walk of /proc that stops at ``end`` (time.monotonic) with what it found."""
    kids: dict[int, list[int]] = {}
    proc = _proc()
    if proc is None:
        return kids
    for d in proc.iterdir():
        if time.monotonic() > end:
            break
        if d.name.isdigit() and (st := _stat(int(d.name))):
            kids.setdefault(st[0], []).append(int(d.name))
    return kids


def descendants(pid: int, kids: dict[int, list[int]] | None = None) -> list[int]:
    kids = _children() if kids is None else kids
    out, todo = [], list(kids.get(pid, []))
    while todo:
        p = todo.pop()
        if p not in out:
            out.append(p)
            todo.extend(kids.get(p, []))
    return out


def alive(pid: int) -> bool:
    """Whether ``pid`` runs (a zombie, stopped and waiting for its reaping, does not)."""
    try:
        if Path(f"/proc/{pid}/stat").read_text(encoding="ascii", errors="replace").rpartition(")")[2].split()[0] == "Z":
            return False
    except (OSError, IndexError):
        pass
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:   # someone else's: alive, never ours
        return True
    except OSError:
        return False
    return True


# --- record --------------------------------------------------------------------------------------------------------

def _top(pids: list[int]) -> int | None:
    """The topmost of ``pids``: the one whose parent is not among them (the call's shell)."""
    have = set(pids)
    for p in pids:
        if ppid_of(p) not in have:
            return p
    return pids[0] if pids else None


def started_line(payload: dict, now: str) -> dict | None:
    """The ``started`` line of a PostToolUse payload whose call went to the background; None for any other call."""
    if payload.get("tool_name") not in ("Bash", "PowerShell"):
        return None
    resp = payload.get("tool_response")
    if not isinstance(resp, dict) or not resp.get("backgroundTaskId"):
        return None
    output = resp.get("backgroundOutputPath") or ""
    output = output if isinstance(output, str) else ""
    pid = _top(writers([output])) if output else None
    command = (payload.get("tool_input") or {}).get("command") or ""
    # scanned, then cut: a secret cut at COMMAND_MAX would no longer match its pattern and survive in the record; the
    # scan reads SCAN_MAX characters, far past the cut, not the whole command (its cost grows faster than its length)
    command = secretscan.clean_text(" ".join(str(command).split())[:SCAN_MAX])[0][:COMMAND_MAX]
    line = {"v": V, "at": now, "event": "started", "session_id": payload.get("session_id"),
            "task": str(resp["backgroundTaskId"]), "tool": payload.get("tool_name"), "output": output or None,
            "pid": pid, "pgid": _pgid(pid) if pid else None, "start": start_of(pid) if pid else None,
            "boot": boot_id() or None, "command": command}
    return line


def record(payload: dict, now: str) -> dict | None:
    """Append the ``started`` line of a backgrounded call to its session's file; the line, or None."""
    line = started_line(payload, now)
    f = file_for(str(payload.get("session_id") or "")) if line else None
    if line is None or f is None:
        return None
    from . import timing

    timing.append(f, line)
    return line


def read(session_id: str) -> list[dict]:
    """The lines of a session's file (an unreadable line skipped); [] without one."""
    f = file_for(session_id)
    if f is None or not f.exists():
        return []
    out = []
    for raw in f.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


# --- awaited: what a session's transcript says it still waits for ---------------------------------------------------

_LAUNCH = (b"ackgroundTaskId", b"async_launched", b'"agentId"', b'"Monitor"')   # a result that names a task
_MARKS = (*_LAUNCH, b"<task-notification>", b'"TaskStop"', b'"KillShell"', b'"SendMessage"', b'"SessionStart"')
_QUOTED_RE = re.compile(r"<(summary|event|result)>.*?(?:</\1>|\Z)", re.S)   # what a notification quotes: never read
# a notification's own head: its task, then its status, never what its result or its event quotes
_NOTE_RE = re.compile(r"<task-notification>\s*<task-id>([^<]+)</task-id>(?:\s*<(?!status>|summary>|event>|result>)[a-z-]+>"
                      r"[^<]*</[a-z-]+>)*\s*<status>(\w+)</status>")
# a secret's name in a description, inside an identifier too (DB_PASSWORD, accessToken), or a word shaped like a secret:
# what stands beside the name may be its value. « Tokens » alone are most often a model's; « key » needs its own word.
_SECRET_NAME_RE = re.compile(
    r"password|passwd|passphrase|passcode|passkey|pwd|pgpass|mots?[ _-]?de[ _-]?passe|jeton|secret|credential|bearer|"
    r"token(?!i[sz])(?!s(?![a-z])(?!\s*[=:]))|(?:api|private|access|ssh|signing|master|encryption|host|deploy)[ _-]?key|"
    r"(?<![^\W_])(?:mdp|keys?|cl[ée]s?|pw|creds?)(?![^\W_])|_pass(?![a-z])|pass\s*=|"
    r"(?<![^\W_])(?:pass|otp|pin)(?:\s*[:=]|\s+(?:is|est)\b|\s+\d{4})|\bpass\s+(?=\S*[a-z])(?=\S*\d)\S{6}|://[^/\s]*@|\b(?=\w*\d)(?=\w*[a-z])\w{16,}|"
    r"(?<![\w/.-])[\w.-]+:(?=\S*(?:\d[a-z]|[a-z]\d))[^\s/:]{8,}", re.I)   # name:value, letters and digits mixed
SAID_MAX = 400          # a description's characters read: 80 are shown, and a secret across that cut is whole here
CLOCK_S = 300.0         # a task launched this little before the machine's start may be after it: its clock was set
NOTES_MAX = 64 * 1024   # a notification's characters read: its head comes first
SPREAD = 3   # the earlier runs of a kind whose longest took this many times the shortest: a range is said, no usual time
_NEW_PROCESS = ("startup", "resume", "fork")   # a SessionStart that is another process; a compaction or a /clear is not


# What an awaited command shows is words of a closed vocabulary (the programs, their subcommands) and script files' names,
# whatever the shell makes of the line: a word that is not one of them is never printed, so no way of writing a password,
# a token, a header or a URL can show it. And only where the command runs them: a folder's name, an option's value or a
# file read is no program.
PROGRAMS = frozenset("""ansible aws az bash biome black brain bun cargo claude cmake conda copy cp ctest curl deno docker
    dotnet du duckdb eslint ffmpeg find gcloud gh git go gradle gunzip gzip helm hugo java jest jq just kubectl lsof make mv mvn
    mypy mysql mysqldump next node nox npm npx openssl perl pg_dump pip playwright pnpm podman poetry powershell pre-commit
    prettier psql pwsh py pyright pytest python python3 rclone redis-cli restic robocopy rsync ruby ruff rustc scp sh sleep sops
    sqlite3 ssh sshpass start-sleep tar terraform tesseract tox tsc tsx unzip uv uvicorn uvx vault vite vitest wget xargs yarn
    zip zsh""".split())
FILTERS = frozenset("awk cat cut findstr grep head less ls rg sed select-string sort tail tee tr uniq wc".split())
SUBCOMMANDS = frozenset("""add all api apply audit bench build cache check checks ci claim clean clone close comment commit
    compose create dev digest docs down e2e exec export fetch fmt format gate get health import index init install integration
    issue item lint list log logs login logout merge night plan pr preview pull push rebase refresh release render rerun restore
    review run scan serve sessions ship show src start status stop submodule sync tag test tests train typecheck unit up update
    usage vet view views watch workflow worktree branch checkout config decision diff handover journal ls-files ls-remote
    merge-base msg next queue reset rev-parse stash switch""".split())
INTERPRETERS = frozenset("bash bun deno node perl powershell pwsh py python python3 ruby sh tsx zsh pytest".split())   # they run a file
LAUNCHERS = frozenset("npx uvx".split())        # they run the program they name; so do `uv run` and its like
RUNNERS = frozenset("uv poetry npm pnpm yarn bun".split())
# the options stepped over to reach what a program is told to do, those that take a value and those that do not; any
# other one ends what is shown: the word after it may be its value
VALUED = {"git": ("-c",), "gh": ("-r", "--repo"), "brain": ("--project", "--root", "--store"), "docker": ("-f", "--context"),
          "npm": ("--prefix",), "pnpm": ("-c", "--dir", "--filter"), "python": ("-w", "-x"), "pytest": ("-n",),
          "powershell": ("-executionpolicy",), "pwsh": ("-executionpolicy",)}
FLAGS = frozenset("-u -b -i -e -l -q -v -vv -s -x -eu -ex -file -noprofile -noninteractive -nologo".split())
A_COMMAND = "a command"        # one of which nothing may be shown
_SCRIPT_RE = re.compile(r"[\w][\w.-]{0,40}\.(?:py|sh|ps1|js|mjs|cjs|ts|cmd|bat)")
_NUMBER_RE = re.compile(r"[\d.]+[smhd]?")
READ_MAX = 60_000              # a command's characters read


def _past(name: str, args: list[str]) -> list[str]:
    """``args`` past the program's known options (:data:`VALUED`, :data:`FLAGS`), up to the first other word."""
    valued = VALUED.get("python" if name.startswith("py") and name != "pytest" else name, ())
    while args and (args[0].lower() in valued or name in INTERPRETERS and args[0].lower() in FLAGS):
        args = args[2 if args[0].lower() in valued else 1:]
    return args


def _line(words: list[str]) -> list[str]:
    """What one simple command runs, in known words: its program, then the known words that say what it does; the name of
    a script file where one runs; [] when its program is not known."""
    file, name = re.split(r"[\\/]", words[0])[-1], shellread.name_of(words[0])
    if _SCRIPT_RE.fullmatch(file):
        return [file]
    if name not in PROGRAMS or name in FILTERS:
        return [name] if name in FILTERS else []
    said, args = [name], _past(name, words[1:])
    if name.startswith("py") and args[:1] == ["-m"]:
        said, args = [name, "-m"], args[1:]
        return said + (_line(args) if args and args[0].lower() in PROGRAMS else [a for a in args[:1] if a in SUBCOMMANDS])
    if name in LAUNCHERS:
        return said + (_line(args) if args else [])
    while args and args[0].lower() in SUBCOMMANDS:
        said.append(args[0].lower())
        args = args[1:]
        if name in RUNNERS and said[-1] in ("run", "exec"):
            ran = shellread.runs(shellread.without(args, shellread.RUN_VALUED))
            if ran and (inner := _line(ran)):
                return said + inner
    file = re.split(r"[\\/]", args[0])[-1] if args and name in INTERPRETERS else ""
    return said + ([file] if _SCRIPT_RE.fullmatch(file) else [])


def _shown(command: str, powershell: bool = False) -> str:
    """What a command runs: ``python -m pytest tests``, ``uv run pytest``, ``psql``, ``run.sh``, the filters of a pipe left
    out; :data:`A_COMMAND` when none of its programs is known."""
    said = [w for w in map(_line, shellread.ran(str(command)[:READ_MAX], powershell)[0]) if w]
    said = [w for w in said if w[0] not in FILTERS] or said
    return _cut(", ".join(dict.fromkeys(" ".join(w) for w in said))) or A_COMMAND


def _like(command: str, powershell: bool = False) -> list[str]:
    """What the runs of one kind of command share: its words without its options, its numbers (but a sleep's) and the
    folders it goes to (``pytest tests``, with -q or -n 4); the whole of one that carries a text (a here-document).
    Compared here, never shown nor written: they hold what the command holds."""
    out = [w for words in shellread.ran(str(command)[:READ_MAX], powershell)[0] if words[0] not in ("cd", "pushd", "Set-Location")
           for w in words if not w.startswith("-") and (words[0].lower().endswith("sleep") or not _NUMBER_RE.fullmatch(w))]
    return [*out, str(command)] if re.search(r"<<|@['\"]\s*\n", str(command)) else out


def _cut(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= WHAT_MAX else text[:WHAT_MAX - 1].rstrip() + "…"


def _said(text: str, kind: str) -> str:
    """A description its author wrote (an agent's, a monitor's), on one line, secrets out; ``kind`` alone when it says a
    secret's name beside something."""
    text = " ".join(str(text)[:SAID_MAX].split())
    return kind if _SECRET_NAME_RE.search(text) else _cut(secretscan.clean_text(text)[0]) or kind


def _launched(name: str, inp: dict, res: dict) -> dict | None:
    """The task a call's result says it launched: {task, kind, what, like}, ``like`` what the earlier runs of the same
    kind share (:func:`_like`, the agent's type, the workflow's name); None for any other call."""
    from .usage_shell import SHELL_TOOLS
    if name in SHELL_TOOLS and res.get("backgroundTaskId"):
        cmd, its = str(inp.get("command") or ""), name == "PowerShell"
        return {"task": str(res["backgroundTaskId"]), "kind": "command", "what": _shown(cmd, its), "like": _like(cmd, its)}
    if name == "Monitor" and res.get("taskId"):
        what = _said(inp["description"], "a monitor") if inp.get("description") else _shown(inp.get("command") or "")
        limit = res.get("timeoutMs") if not res.get("persistent") else None   # over then, and no status says so
        return {"task": str(res["taskId"]), "kind": "monitor", "what": what, "like": [],
                **({"limit_s": limit / 1000} if isinstance(limit, (int, float)) else {})}
    ran = res.get("status") == "completed" and name in ("Agent", "Task")   # in the foreground: a message may resume it
    if res.get("status") != "async_launched" and not ran:
        return None
    if res.get("agentId"):
        kind = str(inp.get("subagent_type") or "agent")
        return {"task": str(res["agentId"]), "kind": "agent", "like": [kind], "name": str(inp.get("name") or ""),
                "what": _said(f"{kind}: {inp.get('description') or res.get('description') or ''}".rstrip(": "), kind),
                **({"status": "foreground"} if ran else {})}
    flow = str(res.get("workflowName") or inp.get("name") or "")
    return {"task": str(res["taskId"]), "kind": "workflow", "what": _said(flow, "a workflow"),
            "like": [flow] if flow else []} if res.get("taskId") and not ran else None


def _notes(rec: dict) -> list[tuple[str, str]]:
    """(task, status) of each notification a record brings of a task that ended: queued while the session worked, or
    its next prompt; never a text that quotes one."""
    if rec.get("type") == "queue-operation":
        text = rec.get("content") if rec.get("operation") == "enqueue" else ""
    else:
        origin, msg = rec.get("origin"), rec.get("message")
        said = rec.get("type") == "user" and isinstance(origin, dict) and origin.get("kind") == "task-notification"
        text = msg.get("content") if said and isinstance(msg, dict) else ""
    if not isinstance(text, str) or not text.lstrip().startswith("<task-notification>"):
        return []
    head = _NOTE_RE.match(_QUOTED_RE.sub("", text.lstrip()[:NOTES_MAX]))   # its own, the first: one it quotes ends nothing
    return [head.groups()] if head else []


def runs(records: list[dict]) -> list[dict]:
    """Every background task the records launched, in order: {task, kind, what, like, at, end, status}, ``end`` '' for
    one whose end they do not hold."""
    from .sessionwork import blocks
    calls: dict[str, tuple[str, dict]] = {}
    out: list[dict] = []
    early: dict[str, tuple[str, str]] = {}   # a task notified before its launch's record: a command done at once
    at = ""

    def close(task: str, status: str) -> None:
        for r in out:
            if not r["end"] and task and task in (r["task"], r.get("name")):
                r.update(end=at, status=status)

    def answered(name: str, inp: dict, res: dict) -> None:
        if name in ("TaskStop", "KillShell"):
            for task in {str(d.get(k) or "") for d in (res, inp) for k in ("task_id", "shell_id")}:
                close(task, "stopped")
        elif name == "SendMessage" and res.get("success") is not False:
            old = next((r for r in reversed(out) if r["kind"] == "agent" and inp.get("to")
                        and inp["to"] in (r["task"], r.get("name"))), None)
            if old and old["end"]:   # an agent written to after its end runs again
                done = bool(res.get("inlineHandback"))   # it has answered already, in the call's own result
                out.append({**old, "at": at, "end": at if done else "", "status": "answered" if done else ""})
        elif new := _launched(name, inp, res):
            end, status = early.pop(new["task"], (at, new["status"]) if new.get("status") else ("", ""))
            out.append({**new, "at": at, "end": end, "status": status})

    for rec in records:
        at = str(rec.get("timestamp") or at)
        hook = rec.get("attachment") if isinstance(rec.get("attachment"), dict) else {}
        if hook.get("hookEvent") == "SessionStart" and str(hook.get("hookName")).split(":")[-1] in _NEW_PROCESS:
            for r in out:
                if not r["end"] and r["at"][:19] <= at[:19]:   # an async hook's record may be written an hour late
                    r.update(end=at, status="gone")
        for task, status in _notes(rec):
            if not any(r["task"] == task for r in out):
                early[task] = (at, status)
            close(task, status)
        for b in blocks(rec):
            if b.get("type") == "tool_use":
                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                calls[str(b.get("id"))] = (str(b.get("name")), inp)
            elif b.get("type") == "tool_result" and not b.get("is_error"):
                res = rec.get("toolUseResult")
                answered(*calls.get(str(b.get("tool_use_id")), ("", {})), res if isinstance(res, dict) else {})
    return out


def _seconds(start: str, end: str) -> float:
    from . import transcript
    a, b = ((t if t.tzinfo else t.replace(tzinfo=timezone.utc)) if t else None
            for t in map(transcript.parse_ts, (start, end)))
    return max(0.0, (b - a).total_seconds()) if a and b else 0.0


def _process_ended(session_id: str, now: float | None = None) -> str:
    """When the session's process last ended or another one took it up, by the ledger's events ('' when it did not)."""
    from . import sessions
    return max((str(e.get("at") or "") for e in sessions._session_events(time.time() if now is None else now)
                if e["session_id"] == session_id and (e.get("event") == "session_end"
                                                      or e.get("source") in _NEW_PROCESS)), default="")


def _booted(now: float) -> float:
    """When this machine started, 0 when unknown: what ran before it is gone, whatever no notification said."""
    try:
        if sys.platform == "win32":
            import ctypes
            ticks = ctypes.windll.kernel32.GetTickCount64
            ticks.restype = ctypes.c_ulonglong
            return now - ticks() / 1000
        return now - float(Path("/proc/uptime").read_text(encoding="ascii").split()[0])
    except (OSError, ValueError, IndexError, AttributeError):
        return 0.0


def _lost(rec: dict) -> bool:
    """A recorded process that is gone: another boot's, not alive, or its pid another process's since. A start that
    cannot be read says nothing."""
    pid, boot = rec.get("pid"), boot_id()
    if sys.platform == "win32" or not isinstance(pid, int) or not 1 < pid < 2 ** 31:   # no pid is recorded there
        return False
    if rec.get("boot") and boot and rec["boot"] != boot or not alive(pid):
        return True
    start = start_of(pid)
    return bool(start and rec.get("start") and start != rec["start"])


def _over(session_id: str, now: float) -> tuple[str, set[str]]:
    """(the time before which every task of the session is over, the tasks whose own record says they are): its process
    ended or started again, or the machine did (:data:`CLOCK_S` before its start, a clock being set meanwhile); the
    reaper stopped the task, or its recorded process is gone."""
    booted = _booted(now) - CLOCK_S
    boot = datetime.fromtimestamp(booted, timezone.utc).isoformat()[:19] if booted > 0 else ""
    recs = read(session_id)
    return max(_process_ended(session_id, now)[:19], boot), {
        str(r.get("task")) for r in recs if r.get("event") == "stopped" or r.get("event") == "started" and _lost(r)}


def awaited(session_id: str, now: float | None = None, most: int = WAIT_READ) -> list[dict]:
    """What the session's background tasks still run, the oldest first: [{task, kind, what, since, for_s}], and
    ``usual_s``, ``range_s`` and ``runs`` (the median, the shortest and longest, of how many) once a task of the same kind
    has completed in it. Read of a session whose turn has ended; [] without a transcript here, or when it was last
    written over :data:`WAIT_S` ago. Its last ``most`` bytes are read: a task launched before them is not seen."""
    f = paths.find_transcript(session_id) if session_id else None
    try:
        if f is None or (time.time() if now is None else now) - f.stat().st_mtime > WAIT_S:
            return []
    except OSError:
        return []
    from . import sessionwork
    every = runs(sessionwork.with_calls(sessionwork.lines_back(f, most=most), _MARKS))
    left = [r for r in every if not r["end"]]
    if left:
        since, gone = _over(session_id, time.time() if now is None else now)
        left = [r for r in left if r["at"][:19] > since and r["task"] not in gone]
    at = datetime.fromtimestamp(time.time() if now is None else now, timezone.utc).isoformat()
    left = [r for r in left if _seconds(r["at"], at) <= r.get("limit_s", float("inf"))]
    out = []
    for r in left:
        took = [s for x in every if r["like"] and x["status"] == "completed"
                and (x["kind"], x["like"]) == (r["kind"], r["like"]) and (s := _seconds(x["at"], x["end"])) > 0]
        out.append({"task": r["task"], "kind": r["kind"], "what": r["what"], "since": r["at"],
                    "for_s": int(_seconds(r["at"], at)),
                    **({"usual_s": int(statistics.median(took)), "range_s": [int(min(took)), int(max(took))],
                        "runs": len(took)} if took else {})})
    return out


def shown_state(r: dict) -> str:
    """A session's state as brain sessions prints it: ``waiting`` for an idle one with a background task awaited (its
    row's ``background``), whose ``state`` stays idle for the programs that read it."""
    return "waiting" if r.get("background") else r["state"]


def wait_text(w: dict) -> str:
    """An awaited task in words: ``command `pytest tests`, since 14:02 UTC (12 min; usually 15 min, 3 runs)``."""
    from .cockpit import ago
    usual = ""
    if w.get("runs"):
        low, high = w["range_s"]
        usual = f"; {ago(high)} the time before" if w["runs"] == 1 else \
            f"; {ago(low)} to {ago(high)} before, {w['runs']} runs" if high > SPREAD * low else \
            f"; usually {ago(w['usual_s'])}, {w['runs']} runs"
    what = f"`{w['what']}`" if w["kind"] == "command" else w["what"]
    return f"{w['kind']} {what}, since {w['since'][11:16]} UTC ({ago(w['for_s'])}{usual})"


# --- reap ----------------------------------------------------------------------------------------------------------

def _protected() -> set[int]:
    """The reaper's own process and every ancestor up to pid 1 (its shell, Claude Code, the app), with their process
    groups: never stopped, whatever a record says."""
    out, seen, p = {0, 1}, set(), os.getpid()
    for _ in range(64):
        if p is None or p <= 1 or p in seen:
            break
        seen.add(p)
        out.add(p)
        if (g := _pgid(p)) is not None:
            out.add(g)
        p = ppid_of(p)
    return out


def _stoppable(rec: dict, boot: str, keep: set[int], kids: dict[int, list[int]],
               escaped: list[int]) -> tuple[int | None, list[int]]:
    """(the group to stop, the pids to stop) of one recorded task: the recorded process when it is still the same
    and none of the reaper's ancestry, with its group and descendants, and ``escaped``, the processes still writing
    the task's output file (a child that left the group with setsid); (None, []) when nothing of it is left."""
    pid = _still(rec, boot)
    pid = None if pid in keep else pid   # a record naming the reaper's ancestry: none of its children either
    group = pid if pid is not None and _pgid(pid) == pid else None
    these = [p for p in [pid, *descendants(pid, kids)] if p not in keep] if pid is not None else []
    these += [p for p in escaped if p not in keep and p not in these]
    return group, these


def _still(rec: dict, boot: str) -> int | None:
    """The recorded pid when that very process is still alive (same boot, same start), else None."""
    pid = rec.get("pid")
    if not isinstance(pid, int) or pid <= 1 or not alive(pid):
        return None
    if rec.get("boot") and boot and rec["boot"] != boot:
        return None
    start = rec.get("start")
    return pid if start and start_of(pid) == start else None


def _signal(pids: list[int], groups: list[int], sig: int) -> None:
    for g in groups:
        try:
            os.killpg(g, sig)
        except (OSError, AttributeError):
            pass
    for p in pids:
        try:
            os.kill(p, sig)
        except OSError:
            pass


def _group_on(group: int) -> bool:
    """Whether a process group still has a member (one waiting for its reaping counts)."""
    try:
        os.killpg(group, 0)
    except PermissionError:
        return True
    except (OSError, AttributeError):
        return False
    return True


def plan(records: list[dict], budget: float = PLAN_S) -> tuple[list[dict], list[int], list[int]]:
    """What a reap would stop: (the recorded tasks still alive, the process groups, the other pids). Two walks of
    /proc whatever the number of records (the tree, the output files' writers); past ``budget`` seconds it stops
    reading /proc and works with what it found (each record's own process is always looked at: that costs nothing), so
    the hook signals within its timeout."""
    end = time.monotonic() + budget
    boot, keep = boot_id(), _protected()
    stopped = {r.get("task") for r in records if r.get("event") == "stopped"}
    started = [r for r in records if r.get("event") == "started" and r.get("task") not in stopped]
    if not started:
        return [], [], []
    kids = _children(end - budget / 2)
    owners = proc_writers([r["output"] for r in started if isinstance(r.get("output"), str)], end)
    tasks, groups, pids = [], [], []
    for rec in started:
        group, these = _stoppable(rec, boot, keep, kids, owners.get(rec.get("output"), []))
        if not these:
            continue
        tasks.append(rec)
        groups += [group] if group is not None else []
        pids += these
    return tasks, sorted(set(groups)), sorted(set(pids))


def reap(session_id: str, now: str, grace: float = GRACE_S) -> list[dict]:
    """Stop the session's recorded background processes still alive; what was stopped (task, pid, command), also
    appended to the file as one ``stopped`` line per task. Nothing on Windows, where no pid is recorded."""
    if sys.platform == "win32":
        return []
    records = read(session_id)
    if not records:
        return []
    tasks, groups, pids = plan(records)
    if not groups and not pids:
        return []
    _signal(pids, groups, signal.SIGTERM)
    end = time.monotonic() + grace
    while time.monotonic() < end and (any(alive(p) for p in pids) or any(map(_group_on, groups))):
        time.sleep(0.05)
    left = [p for p in pids if alive(p)]
    still = [g for g in groups if _group_on(g)]   # a member no pid of the plan names (started since, or left behind)
    if left or still:
        _signal(left, still, signal.SIGKILL)
    out = [{"task": r.get("task"), "pid": r.get("pid"), "command": r.get("command")} for r in tasks]
    lines = [{"v": V, "at": now, "event": "stopped", "session_id": session_id, "task": r.get("task"),
              "pid": r.get("pid"), "by": "session-end", "killed": bool(left or still)} for r in tasks]
    f = file_for(session_id)
    if f is not None and lines:
        from . import timing

        timing.append_lines(f, lines)
    return out

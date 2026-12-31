"""The mid-session announcement: ``hooks/midsession.sh`` at ``UserPromptSubmit`` (standard library only, never fails).

``announce.sh`` tells a session when it starts which answers its project has not integrated; a coordination session
runs for hours and the owner answers meanwhile. At each prompt this hook compares the project's queue with the session's
mark and puts one line per decision answered or newly asked since then into the context, then moves the mark; it
prints nothing when none was.

- The queue is ``records/ddr`` of the project's main checkout: a session in a worktree reads the main checkout's, not
  its copy (spec 2026-11-02 §3.7), found from the worktree's ``.git`` file without running git.
- The mark is ``<BRAIN_HOME>/announce/<session>.json`` (each DDR file's mtime, size and status) and ``<session>.mark``
  (the session's folder and the queue's, its mtime a second before the last scan). SessionStart sets it
  (``decisions.hook_main``, right after announcing the answers not integrated); a session without one, say after a
  plugin update, gets it at its first prompt, silently.
- Cost: ``midsession.sh`` compares the mtimes of the queue folder (a DDR added or removed) and of the pending DDRs (an
  answer) with ``<session>.mark`` in bash builtins and starts no Python when none is newer: about 10 ms on Windows
  past bash's own start, flat as archived DDRs pile up. Python compares each file's (mtime, size) with the mark and
  reads only the files that changed, line by line (``decisions._top``, no YAML parser).
- A decision this session asked itself is not announced back as asked; its answer is.
- The first prompt of a session the owner started, when it asks for a coordinator, marks the session a chain root
  (brain.succession.auto_root, wi-brain-handover-auto-root): ``midsession.sh`` leaves its fast path for a prompt that
  names a coordinator.
- The first prompt of a session starts the claim of the item its task names, when claims are on (brain.claimstart,
  wi-brain-no-double-work): ``midsession.sh`` leaves its fast path for a prompt that names a ``wi-`` id until the
  session's first one was judged (``<session>.claim``). The claim is taken detached (wi-brain-claimstart-detached):
  the first prompt's announcement says it is being taken; the job leaves its line (claimed, held by another worker,
  not taken) in ``<session>.claim-outcome``, whose presence makes ``midsession.sh`` and the tool hook ``budget.sh``
  leave their fast paths, and the first prompt or tool call after it says it, once, then removes it (one older than
  ``<session>.claim`` is ignored): a lot whose task is its only prompt hears it within one tool call of the job's end
  (wi-brain-claim-outcome-posttooluse). Those files are the hook's own, not contracts: nothing else reads them.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from . import paths

DIR = "announce"
MAX_ROWS = 8
CAP = 2000  # characters: well under Claude Code's cap on a hook's context
KEEP_DAYS = 14
# The .mark's last line (wi-brain-hook-contracts): its format, which midsession.sh trusts; bash before 0.3.2 reads it
# as one more DDR name, a file that does not exist, so never newer.
MARK_FORMAT = "#brain.announce-mark/v1"
TEMP_SAID = ".temp"   # <session>.temp: the filling filesystems the session was told of (brain.tempfull alone)
_SID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def state_dir() -> Path:
    return paths.brain_home() / DIR


def _main_checkout(root: Path) -> Path:
    """The main checkout of the repo whose top folder is ``root``, from files only: a worktree's ``.git`` file names
    ``<common>/worktrees/<name>``, whose ``commondir`` leads to ``<main>/.git``. ``root`` when it is not a worktree."""
    dot = root / ".git"
    try:
        if dot.is_file():
            gitdir = Path(dot.read_text(encoding="utf-8").split("gitdir:", 1)[1].strip())
            gitdir = gitdir if gitdir.is_absolute() else root / gitdir
            common = (gitdir / (gitdir / "commondir").read_text(encoding="utf-8").strip()).resolve()
            if common.name == ".git":
                return common.parent
    except (OSError, IndexError):
        pass
    return root


def queue_dir(cwd: str | Path) -> Path | None:
    """The queue a session in ``cwd`` watches: ``records/ddr`` of its project's main checkout (the project is the
    nearest folder above with notes/graph/schema.yaml), else the project's own; None outside a project."""
    here = Path(cwd).resolve()
    root = next((d for d in (here, *here.parents) if (d / "notes" / "graph" / "schema.yaml").is_file()), None)
    if root is None:
        return None
    for base in (_main_checkout(root), root):
        if (base / "records" / "ddr").is_dir():
            return base / "records" / "ddr"
    return None


def _files(queue: Path | None) -> dict[str, list[int]]:
    out: dict[str, list[int]] = {}
    if queue is None:
        return out
    with os.scandir(queue) as it:
        for e in it:
            if e.name.endswith(".yaml") and e.is_file():
                st = e.stat()
                out[e.name] = [st.st_mtime_ns, st.st_size]
    return out


def _read(f: Path) -> dict:
    from .decisions import _top  # here: decisions imports the record modules, only needed when a file changed

    try:
        return _top(f.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return {}


def _load(sid: str) -> dict | None:
    try:
        state = json.loads((state_dir() / f"{sid}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return state if isinstance(state, dict) and state.get("v") == 1 else None


def _save(sid: str, cwd: str, queue: Path | None, files: dict, seen: dict, started: float) -> None:
    """The state, then the mark the bash fast path reads: line 1 the session's folder as the hook JSON spells it, line
    2 the queue (empty outside a project), then the pending DDRs (and the unreadable ones), the files an answer
    rewrites, then :data:`MARK_FORMAT`; a DDR added or removed moves the folder's mtime. The mark's mtime is a whole
    second before the scan
    began, so a DDR written during or after the scan is newer even where mtimes count in seconds. An answer given
    again to a decision already answered or archived (``--again``) is seen at the next run of Python."""
    d = state_dir()
    d.mkdir(parents=True, exist_ok=True)
    state = {"v": 1, "session": sid, "cwd": cwd, "queue": str(queue) if queue else None, "files": files,
             "seen": seen, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    (d / f"{sid}.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    watch = sorted(n for n, status in seen.items() if status in (None, "pending"))
    mark = d / f"{sid}.mark"
    mark.write_text("\n".join([json.dumps(cwd, ensure_ascii=False)[1:-1], queue.as_posix() if queue else "", *watch,
                              MARK_FORMAT])
                    + "\n", encoding="utf-8", newline="\n")
    t = int(started) - 1
    os.utime(mark, (t, t))


def _prune(keep_days: int = KEEP_DAYS) -> None:
    limit = time.time() - keep_days * 86400
    try:
        with os.scandir(state_dir()) as it:
            for e in it:
                if e.name.endswith((".json", ".mark", TEMP_SAID, f"{TEMP_SAID}.tmp", CLAIM_CHECKED, CLAIM_OUTCOME, CLAIM_PENDING,
                                    f"{CLAIM_OUTCOME}.tmp", f"{CLAIM_PENDING}.tmp")) \
                        and e.stat().st_mtime < limit:
                    os.remove(e.path)
    except OSError:
        pass


def baseline(data: dict) -> bool:
    """Set the session's mark to the queue as it is now (SessionStart, after announce); prunes old marks."""
    sid, cwd = str(data.get("session_id") or ""), str(data.get("cwd") or ".")
    if not _SID_RE.match(sid):
        return False
    started = time.time()
    queue = queue_dir(cwd)
    files = _files(queue)
    seen = {n: _read(queue / n).get("status") for n in files} if queue else {}
    _save(sid, cwd, queue, files, seen, started)
    _prune()
    return True


def check(data: dict) -> str:
    """The lines to announce at this prompt ('' when nothing was answered or asked since the mark), and the mark
    moved. Without a mark, or once the session moved to another project, it sets one and says nothing."""
    sid, cwd = str(data.get("session_id") or ""), str(data.get("cwd") or ".")
    if not _SID_RE.match(sid):
        return ""
    started = time.time()
    state = _load(sid)
    queue = queue_dir(cwd)
    if state is None or state.get("queue") != (str(queue) if queue else None):
        baseline(data)
        return ""
    files, before, seen = _files(queue), state.get("files") or {}, state.get("seen") or {}
    changed = sorted(n for n, sig in files.items() if before.get(n) != sig)
    tops = {n: _read(queue / n) for n in changed}
    answered, asked = [], []
    for n in changed:
        top, was = tops[n], seen.get(n)
        if top.get("status") == "answered" and was != "answered":
            answered.append(top | {"file": n})
        elif top.get("status") == "pending" and n not in seen and top.get("asked_by") != sid:
            asked.append(top | {"file": n})
    seen = {n: (tops[n].get("status") or seen.get(n)) if n in tops else seen.get(n) for n in files}
    _save(sid, cwd, queue, files, seen, started)
    return render(queue, answered, asked) if answered or asked else ""


def render(queue: Path, answered: list[dict], asked: list[dict]) -> str:
    from .decisions import _short

    project = queue.parents[1].name
    counts = ", ".join(t for t in (f"{len(answered)} answered" if answered else "",
                                   f"{len(asked)} newly asked" if asked else "") if t)
    from . import config  # here: the hook's quiet path never needs it
    owner = config.owner_of()
    head = f"{owner}'s decision queue in {project} changed during this session: {counts}."
    if answered:
        head += (" Apply each answer (ADR, item props, spec), then `brain decision ack <id> --applied <where>`; "
                 "the queue: `brain decision pending`.")
    rows = []
    for top in answered:
        choice = "; ".join(top["choices"]) or (f"other: {top['other']}" if top.get("other") else "answered")
        tag = " (by default: brain decision defaulted)" if top.get("via") == "default" else ""
        rows.append(f"- answered {top.get('id') or top['file'][:-5]}: {_short(choice, 80)}{tag} "
                    f"({_short(top.get('title', ''), 80)})")
    rows += [f"- asked {top.get('id') or top['file'][:-5]}: {_short(top.get('title', ''), 100)} (waits on {owner})"
             for top in asked]
    if len(rows) > MAX_ROWS:
        rows = rows[:MAX_ROWS - 1] + [f"- and {len(rows) - MAX_ROWS + 1} more: `brain decision pending`"]
    return "\n".join([head, *rows])[:CAP]


def read_payload(stdin=None) -> dict:
    """The hook JSON on stdin, read as UTF-8 bytes with a BOM dropped (Python decodes its stdin with the Windows
    codepage, and a PowerShell pipe adds a BOM); {} when it is not a JSON object."""
    raw = stdin.read() if stdin is not None else getattr(sys.stdin, "buffer", sys.stdin).read()
    if isinstance(raw, bytes):   # the real stdin: UTF-8 bytes; a text stream in its place has no buffer
        raw = raw.decode("utf-8-sig", "replace")
    raw = raw.lstrip("﻿")
    data = json.loads(raw) if raw.strip() else {}
    return data if isinstance(data, dict) else {}


ROOT_CHECKED = ".root"   # <BRAIN_HOME>/announce/<session>.root: the session's first prompt was judged for the mark


def _auto_root(data: dict) -> str:
    """The chain root marked by its first prompt (brain.succession.auto_root, HANDOVER-1): the line shown to the
    owner when it marked the session ('' otherwise). brain.succession is loaded only for a prompt that names a
    coordinator; once judged, ``<session>.root`` lets midsession.sh keep its fast path for the session's later
    prompts. Never fails: an error goes to the errors log, the announcement goes on."""
    sid = str(data.get("session_id") or "")
    if "coordinat" not in str(data.get("prompt") or "").lower() or not _SID_RE.match(sid):
        return ""
    try:
        from . import succession
        row = succession.auto_root(data)
        mark = paths.brain_home() / DIR / f"{sid}{ROOT_CHECKED}"
        mark.parent.mkdir(parents=True, exist_ok=True)
        mark.write_text("judged\n", encoding="utf-8")
    except Exception as exc:   # the mark never blocks a prompt: logged
        from .capture import _log_error
        _log_error("handover-auto-root", exc)
        return ""
    return ("Brain: this session is marked a coordinators' chain root (its first prompt asked for a coordinator, "
            "HANDOVER-1); to undo it: brain handover root --clear, in your own terminal") if row else ""


CLAIM_CHECKED = ".claim"   # <BRAIN_HOME>/announce/<session>.claim: the session's first prompt was judged for its claim


def _start_claim(data: dict) -> str:
    """The claim of the item the session's first prompt names (brain.claimstart), judged once a session: the line
    said to the session ('' when nothing was tried), that it is being taken in the background. brain.claimstart is
    loaded only for a prompt that names a ``wi-`` id; once judged, ``<session>.claim`` lets midsession.sh keep its
    fast path for the session's later prompts. Never fails: an error goes to the errors log, the announcement goes
    on."""
    sid = str(data.get("session_id") or "")
    if not _SID_RE.match(sid):
        return ""
    mark = paths.brain_home() / DIR / f"{sid}{CLAIM_CHECKED}"
    if mark.exists():
        return ""
    try:
        mark.parent.mkdir(parents=True, exist_ok=True)
        # written first and whatever the prompt: a prompt sent while this one runs never claims twice, and a payload
        # whose folder holds « wi- » leaves midsession.sh's fast path once, not at every prompt
        mark.write_text("judged\n", encoding="utf-8")
        if "wi-" not in str(data.get("prompt") or ""):
            return ""
        from . import claimstart
        return claimstart.at_start(data)
    except Exception as exc:   # the claim never blocks a prompt: logged
        from .capture import _log_error
        _log_error("claim-at-start", exc)
        return ""


# <BRAIN_HOME>/announce/<session>.claim-outcome: the line of the claim the first prompt started detached
# (brain.claimstart.job_main), said at the first prompt or tool call after it was written; while it is there,
# midsession.sh and budget.sh leave their fast paths. An internal file of these hooks, like <session>.claim and
# <session>.root: no contract, no other reader (the tool hook, brain.budget.hook_main, says it with this module's
# claim_outcome and drop_claim_outcome)
CLAIM_OUTCOME = ".claim-outcome"
CLAIM_PENDING = ".claim-pending"   # the line said when the job leaves none in time (wi-brain-claim-job-watchdog)


def put_claim_outcome(sid: str, line: str) -> None:
    """Leave the detached claim's ``line`` for a later prompt of the session, written whole (a temporary file moved
    over it, tried again while Windows refuses the move: a prompt never reads half of it). Raises on failure (the job
    logs it)."""
    from .stateio import _replace
    if not _SID_RE.match(sid):
        raise ValueError(f"not a session id: {sid!r}")
    d = state_dir()
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{sid}{CLAIM_OUTCOME}"
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(line.strip() + "\n", encoding="utf-8", newline="\n")
    _replace(tmp, f)


def put_claim_pending(sid: str, line: str, seconds: float) -> None:
    """Leave the ``line`` that :func:`claim_outcome` gives when the detached claim's job has left none ``seconds`` from
    now: a job killed before its end says nothing itself. Raises on failure (the caller logs it)."""
    from .stateio import _replace
    if not _SID_RE.match(sid):
        raise ValueError(f"not a session id: {sid!r}")
    f = state_dir() / f"{sid}{CLAIM_PENDING}"
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps({"until": time.time() + seconds, "line": line}), encoding="utf-8", newline="\n")
    _replace(tmp, f)


def _claim_overdue(f: Path) -> str:
    """The line of a pending mark past its time, '' before it."""
    d = json.loads(f.read_text(encoding="utf-8"))
    return str(d["line"]).strip()[:CAP] if time.time() > float(d["until"]) else ""


def claim_outcome(sid: str) -> str:
    """The detached claim's line waiting for the session, '' when none waits; read, not removed (the hook removes it
    once printed: :func:`drop_claim_outcome`). One older than the session's judgement (``<session>.claim``, written
    before its job started), or with none beside it, was left by no job of this session: removed and ignored. One
    removed between the look and the read (another hook said it: parallel tool calls) is no error. Never fails: an
    error is logged (a file left in place is read again at the next prompt or tool call)."""
    from .capture import _log_error
    try:
        if not _SID_RE.match(sid):
            return ""
        f = state_dir() / f"{sid}{CLAIM_OUTCOME}"
        if not f.is_file():
            f = f.with_name(f"{sid}{CLAIM_PENDING}")
        if not f.is_file():
            return ""
        judged = f.with_name(f"{sid}{CLAIM_CHECKED}")
        if not judged.is_file() or f.stat().st_mtime_ns < judged.stat().st_mtime_ns:
            drop_claim_outcome(sid)
            return ""
        return _claim_overdue(f) if f.name.endswith(CLAIM_PENDING) else f.read_text(encoding="utf-8").strip()[:CAP]
    except FileNotFoundError:   # said and removed by another hook meanwhile
        return ""
    except Exception as exc:   # noqa: BLE001 - the announcement goes on
        _log_error("claim-outcome", exc)
        return ""


def drop_claim_outcome(sid: str) -> None:
    """Remove the session's claim line once said, tried again while Windows refuses it (a reader holds it open), as
    its write is (brain.stateio): a line left there would be said again at every call. Never fails: an error is
    logged (the line is then said again)."""
    from .capture import _log_error
    from .stateio import _unlink
    try:
        for kind in (CLAIM_PENDING, CLAIM_OUTCOME):
            if (state_dir() / f"{sid}{kind}").exists():
                _unlink(state_dir() / f"{sid}{kind}")
    except Exception as exc:   # noqa: BLE001
        _log_error("claim-outcome", exc)


def hook_main(argv: list[str], stdin=None) -> int:
    """UserPromptSubmit hook: the hook JSON on stdin, the announcement (the first prompt's claim started, then its
    outcome at a later prompt, unless a tool call said it first: brain.budget.hook_main) as additionalContext on
    stdout. Never fails: an error goes to <BRAIN_HOME>/ledger/errors.log."""
    try:
        data = read_payload(stdin)
        sid = str(data.get("session_id") or "")
        marked = _auto_root(data)
        said = claim_outcome(sid)   # the claim an earlier prompt started: removed once printed
        claimed = _start_claim(data)
        text = "\n".join(x for x in (check(data), said, claimed) if x)
        out = {}
        if text:
            out["hookSpecificOutput"] = {"hookEventName": argv[0] if argv else "UserPromptSubmit",
                                         "additionalContext": text}
        if marked:   # shown to the owner, not to the model: the mark widens what the session may do
            out["systemMessage"] = marked
        if out:
            print(json.dumps(out, ensure_ascii=True))
            sys.stdout.flush()
        if said:   # said: never before, so an error above leaves it for the next prompt
            drop_claim_outcome(sid)
    except BaseException as exc:  # noqa: BLE001 - a hook never blocks a prompt, SystemExit included
        from .capture import _log_error
        _log_error("midsession-announce", exc)
    return 0

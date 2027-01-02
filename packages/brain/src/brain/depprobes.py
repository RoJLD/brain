"""Dependency probes: loud fallbacks (wi-brain-dependency-probes). Every external dependency a capability relies on (a
CLI's login, a tool's last output, an index's freshness, a channel's last delivery, a collector's last data, the
last backup) declares a token-free probe in the personal brain's ``config.json`` (``probes``); the mechanism is the
engine's, the list is the owner's, and no code is written per dependency.

A probe is one of the kinds of :data:`KINDS`, each a neutral check:

  file-age   the newest file matching ``path`` (a glob) was modified within ``max_age``;
  json-age   a timestamp field (``field``, dotted) of a JSON file, or of the last line of a JSON Lines file that
             matches ``where`` ({field: value}; the newest of up to three files that hold one, so a monthly ledger's
             new month is not a failure), is within ``max_age``: an ISO time, or seconds (milliseconds) since the
             epoch;
  command    a program (``argv``, never through a shell; no shell or interpreter as the program) exits with one of
             ``ok_exit`` (default 0) within ``timeout``, and its output matches ``expect`` when given. Its output is
             read for ``expect`` only: never shown, never stored, never sent;
  http       a GET of ``url`` answers one of ``ok_status`` (default any 2xx or 3xx) within ``timeout``; no header is
             sent, a URL carrying a user or a password is refused, and the URL is never shown.

Every probe may say ``about`` (the capability that relies on it), ``level`` (the alert's: info, warn, the default,
error, critical), ``timeout`` (default :data:`TIMEOUT`, at most :data:`TIMEOUT_MAX`) and ``machines`` (the hosts it
runs on, case-insensitive; none: every machine). Durations are written ``90s``, ``15m``, ``26h``, ``7d``, ``2w``. In
a path, ``~``, the environment's variables and ``$BRAIN_HOME`` (this machine's brain home, even unset) are expanded::

  "probes": {
    "cli-login": {"kind": "command", "argv": ["tool", "auth", "status"], "expect": "logged in", "timeout": "20s",
                  "level": "error", "about": "the summaries of the session archive"},
    "notify-delivery": {"kind": "json-age", "path": "$BRAIN_HOME/notify/*.jsonl", "field": "at",
                        "where": {"outcome": "sent"}, "max_age": "7d"},
    "backup": {"kind": "file-age", "path": "D:/backups/*.zip", "max_age": "26h", "machines": ["host-a"]}
  }

A result is OK, STALE (older than ``max_age``), FAIL (missing, unreadable, a wrong exit, status or output) or TIMEOUT.
:func:`run` runs this machine's probes, each in its own daemon thread with its own timeout (a file read, a stat and a
subprocess each have theirs; a command that runs past it is killed with every process it started), and records them in ``$BRAIN_HOME/probes/state.json`` (brain.stateio's policy): each
probe's state, why, when it last ran, its last OK and since when it is in its state. :func:`last` reads that record
back (``brain status --quick``, the alerts of a project that did not run them). The alerts pass (brain.alerts, the
brain's own project) turns each probe that is not OK into an alert ``probe:<name>`` at its level, so the pass's
notify path and its dedup send it once when it opens, again when its level rises, and ``resolved`` when it closes;
``brain status``'s probes row and the cockpit's health panel show them; ``brain probes`` runs them on demand.
"""

from __future__ import annotations

import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from . import alerts, config, paths, proctree, stateio, timing

FILE = "probes"                      # config.json's key
STATES = ("OK", "STALE", "FAIL", "TIMEOUT")
TIMEOUT = 10.0                       # seconds, a probe that names none
TIMEOUT_MAX = 120.0
GRACE = 2.0                          # seconds a probe's thread is waited for beyond its own timeout
KILL_WAIT = 5.0                      # seconds a command probe killed past its timeout is waited for
OUT_MAX = 2 ** 20                    # bytes of a command probe's output read for expect
READ_MAX = 4 * 2 ** 20               # bytes of a JSON file read at most
TAIL = 256 * 2 ** 10                 # bytes read from the end of a JSON Lines file
JSONL_FILES = 3                      # JSON Lines files read back, newest first, for a line that matches
NAME = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
COMMON = {"kind", "about", "level", "timeout", "machines"}
# kind -> (required keys, optional keys)
KINDS = {
    "file-age": ({"path", "max_age"}, set()),
    "json-age": ({"path", "field", "max_age"}, {"where"}),
    "command": ({"argv"}, {"ok_exit", "expect"}),
    "http": ({"url"}, {"ok_status"}),
}
KIND_HELP = {
    "file-age": "the newest file matching path (a glob) modified within max_age",
    "json-age": "a timestamp field (dotted) of a JSON file, or of the last JSON Lines line matching where, within "
                "max_age",
    "command": "argv (no shell) exits with ok_exit (default 0) within timeout, its output matching expect; the output "
               "is never shown",
    "http": "a GET of url answers ok_status (default 2xx or 3xx) within timeout; no header, the URL never shown",
}
# programs a command probe may not start: a shell or an interpreter would run any code the declaration holds
REFUSED = {"cmd", "powershell", "pwsh", "bash", "sh", "zsh", "dash", "fish", "wsl", "python", "python3", "py",
           "pythonw", "node", "deno", "perl", "ruby", "wscript", "cscript", "mshta", "rundll32", "regsvr32"}
STATE_V = 1


class ProbeError(ValueError):
    """A bad probe declaration."""


# --- the declarations ---

def _duration(value, where: str) -> float:
    if not isinstance(value, str):
        raise ProbeError(f"{where}: a duration such as 90s, 15m, 26h, 7d (a string)")
    try:
        return alerts.seconds(value)
    except ValueError as exc:
        raise ProbeError(f"{where}: {exc}") from None


def _ints(value, where: str) -> list[int]:
    if not isinstance(value, list) or not value or not all(isinstance(v, int) and not isinstance(v, bool)
                                                            for v in value):
        raise ProbeError(f"{where}: a list of whole numbers")
    return list(value)


def _program(argv0: str) -> str:
    return Path(argv0.replace("\\", "/")).name.lower().removesuffix(".exe").removesuffix(".cmd").removesuffix(".bat")


# the keys every kind shares, checked once (parse), in this order

def _kind(conf: dict, where: str) -> str:
    """The declaration's kind, its keys all known to it and its required ones all there."""
    kind = conf.get("kind")
    if kind not in KINDS:
        raise ProbeError(f"{where}: kind {kind!r}: one of {', '.join(KINDS)}")
    need, opt = KINDS[kind]
    unknown = set(map(str, conf)) - COMMON - need - opt
    if unknown:
        raise ProbeError(f"{where}: unknown key(s) {', '.join(sorted(unknown))} for kind {kind} "
                         f"(known: {', '.join(sorted(COMMON | need | opt))})")
    missing = need - set(conf)
    if missing:
        raise ProbeError(f"{where}: kind {kind} needs {', '.join(sorted(missing))}")
    return kind


def _level(conf: dict, where: str) -> str:
    level = conf.get("level", "warn")
    if level not in alerts.LEVELS:
        raise ProbeError(f"{where}: level {level!r}: one of {', '.join(alerts.LEVELS)}")
    return level


def _machines(conf: dict, where: str) -> list[str]:
    machines = conf.get("machines") or []
    if not isinstance(machines, list) or not all(isinstance(m, str) and m for m in machines):
        raise ProbeError(f"{where}: machines: a list of host names")
    return list(machines)


def _timeout(conf: dict, where: str) -> float:
    timeout = _duration(conf["timeout"], f"{where}: timeout") if "timeout" in conf else TIMEOUT
    if timeout > TIMEOUT_MAX:
        raise ProbeError(f"{where}: timeout {conf['timeout']}: at most {int(TIMEOUT_MAX)}s")
    return timeout


# each kind's own keys (VALIDATORS): {key: normalised value}

def _path_age(conf: dict, where: str) -> dict:
    """file-age's keys, which json-age shares: max_age, then path."""
    max_age = _duration(conf["max_age"], f"{where}: max_age")
    if not isinstance(conf["path"], str) or not conf["path"].strip():
        raise ProbeError(f"{where}: path: a file or a glob")
    return {"max_age": max_age, "path": conf["path"]}


def _json_age(conf: dict, where: str) -> dict:
    out = _path_age(conf, where)
    if not isinstance(conf["field"], str) or not conf["field"]:
        raise ProbeError(f"{where}: field: a key, dotted for a nested one (meta.updated_at)")
    w = conf.get("where") or {}
    if not isinstance(w, dict) or not all(isinstance(v, (str, int, float, bool)) for v in w.values()):
        raise ProbeError(f"{where}: where: an object of field -> a string, number or boolean")
    return {**out, "field": conf["field"], "where": dict(w)}


def _expect(value, where: str) -> str:
    if not isinstance(value, str) or not value:
        raise ProbeError(f"{where}: expect: a regular expression")
    try:
        re.compile(value)
    except re.error as exc:
        raise ProbeError(f"{where}: expect: {exc}") from None
    return value


def _command(conf: dict, where: str) -> dict:
    argv = conf["argv"]
    if not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a for a in argv):
        raise ProbeError(f"{where}: argv: the program and its arguments, a list of strings")
    if _program(argv[0]) in REFUSED:
        raise ProbeError(f"{where}: argv: {argv[0]!r} is a shell or an interpreter: name the program itself "
                         "(a command probe runs no script)")
    out = {"argv": list(argv), "ok_exit": _ints(conf["ok_exit"], f"{where}: ok_exit") if "ok_exit" in conf else [0]}
    if "expect" in conf:
        out["expect"] = _expect(conf["expect"], where)
    return out


def _http(conf: dict, where: str) -> dict:
    from urllib.parse import urlsplit
    url = conf["url"]
    parts = urlsplit(url) if isinstance(url, str) else None
    if not parts or parts.scheme not in ("http", "https") or not parts.hostname:
        raise ProbeError(f"{where}: url: an http or https URL")
    if parts.username or parts.password:
        raise ProbeError(f"{where}: url: no user or password in the URL (a probe carries no secret)")
    return {"url": url, "ok_status": _ints(conf["ok_status"], f"{where}: ok_status") if "ok_status" in conf else []}


VALIDATORS = {"file-age": _path_age, "json-age": _json_age, "command": _command, "http": _http}


def parse(name: str, conf) -> dict:
    """One declaration checked and normalised: {name, kind, about, level, timeout, machines, ...its kind's keys};
    raises ProbeError. The keys every kind shares are checked once, then the kind's own (:data:`VALIDATORS`)."""
    where = f"config.json probes.{name}"
    if not isinstance(name, str) or not NAME.match(name):
        raise ProbeError(f"{where}: a name of lowercase letters, digits, dots, dashes and underscores")
    if not isinstance(conf, dict):
        raise ProbeError(f"{where}: an object")
    kind = _kind(conf, where)
    level = _level(conf, where)
    machines = _machines(conf, where)
    timeout = _timeout(conf, where)
    p = {"name": name, "kind": kind, "about": str(conf.get("about") or ""), "level": level, "timeout": timeout,
         "machines": machines}
    p.update(VALIDATORS[kind](conf, where))
    return p


def declared(cfg: config.Config | None = None) -> tuple[list[dict], list[str]]:
    """(the probes config.json declares, parsed; the errors of the bad ones, which are left out)."""
    cfg = cfg or config.load()
    raw, bad = cfg.data.get(FILE), unparsed(cfg)
    return ([parse(name, conf) for name, conf in raw.items() if str(name) not in bad] if isinstance(raw, dict) else [],
            list(bad.values()))


def unparsed(cfg: config.Config) -> dict[str, str]:
    """{the name of a probe whose declaration is bad: its error}, under '' when ``probes`` itself is no object."""
    raw = cfg.data.get(FILE)
    if raw is not None and not isinstance(raw, dict):
        return {"": f"config.json {FILE}: an object of name -> probe"}
    out = {}
    for name, conf in (raw or {}).items():
        try:
            parse(name, conf)
        except ProbeError as exc:
            out[str(name)] = str(exc)
    return out


def check(cfg: config.Config | None = None) -> list[str]:
    """What is wrong in config.json's probes (brain config --check, brain check --all)."""
    return declared(cfg)[1]


def mine(probes: list[dict], host: str | None = None) -> list[dict]:
    """The probes that run on ``host`` (this machine): those naming it, and those naming no machine."""
    host = (host or timing.host()).lower()
    return [p for p in probes if not p["machines"] or host in {m.lower() for m in p["machines"]}]


# --- the kinds ---

def _expand(text: str) -> str:
    home = paths.brain_home().as_posix()
    text = text.replace("${BRAIN_HOME}", home).replace("$BRAIN_HOME", home)
    return os.path.expandvars(os.path.expanduser(text))


def _newest(pattern: str, n: int = 1) -> list[Path]:
    """The ``n`` newest files matching ``pattern`` (a path or a glob), newest first; [] when none does."""
    pattern = _expand(pattern)
    found = glob.glob(pattern, recursive=True) if glob.has_magic(pattern) else [pattern]
    timed = []
    for f in found:
        try:
            if os.path.isfile(f):
                timed.append((os.stat(f).st_mtime, Path(f)))
        except OSError:
            continue
    return [f for _, f in sorted(timed, key=lambda x: x[0], reverse=True)[:n]]


def _age_text(seconds: float) -> str:
    for unit, n in (("d", 86400), ("h", 3600), ("min", 60)):
        if seconds >= n:
            return f"{seconds / n:.1f} {unit}" if seconds < 10 * n else f"{seconds // n:.0f} {unit}"
    return f"{max(seconds, 0):.0f} s"


def _aged(age: float, max_age: float, what: str) -> tuple[str, str, float]:
    if age > max_age:
        return "STALE", f"{what} {_age_text(age)} old > {alerts.every_text(max_age)}", age
    return "OK", f"{what} {_age_text(age)} old", age


def probe_file_age(p: dict, now: datetime) -> tuple[str, str, float | None]:
    found = _newest(p["path"])
    if not found:
        return "FAIL", "no file matches its path", None
    try:
        mtime = found[0].stat().st_mtime
    except OSError as exc:
        return "FAIL", f"unreadable ({type(exc).__name__})", None
    return _aged(now.timestamp() - mtime, p["max_age"], "newest file")


def _field(doc, dotted: str):
    for part in dotted.split("."):
        if not isinstance(doc, dict) or part not in doc:
            return None
        doc = doc[part]
    return doc


def _when(value) -> datetime | None:
    """An ISO time, or seconds (milliseconds above 1e12) since the epoch."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        v = value / 1000 if value > 1e12 else value
        try:
            return datetime.fromtimestamp(v, timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    return alerts._ts(value)


def _matches(doc, where: dict) -> bool:
    return isinstance(doc, dict) and all(_field(doc, k) == v for k, v in where.items())


def _read_json(f: Path) -> tuple[object, str]:
    """(the document, '') of a JSON file, or of the last line of a JSON Lines file (None, the line list); (None, why)."""
    try:
        size = f.stat().st_size
        with open(f, "rb") as fh:
            if f.suffix.lower() == ".jsonl":
                if size <= TAIL:
                    return fh.read().decode("utf-8", errors="replace").splitlines(), "lines"
                # one byte before the tail: the first piece is then the line cut by the seek, or the empty one
                # before a line the tail starts exactly on, and is dropped either way
                fh.seek(size - TAIL - 1)
                return fh.read(TAIL + 1).decode("utf-8", errors="replace").splitlines()[1:], "lines"
            if size > READ_MAX:
                return None, f"larger than {READ_MAX // 2 ** 20} MB"
            return json.loads(fh.read().decode("utf-8-sig", errors="replace")), ""
    except OSError as exc:
        return None, f"unreadable ({type(exc).__name__})"
    except ValueError:
        return None, "not JSON"


def _last_line(files: list[Path], p: dict) -> dict | None:
    """The last line with a time in ``field`` that matches ``where``, from the newest JSON Lines file back."""
    for f in files:
        lines, how = _read_json(f)
        if how != "lines":
            continue
        for line in reversed(lines):
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if _matches(row, p["where"]) and _when(_field(row, p["field"])):
                return row
    return None


def probe_json_age(p: dict, now: datetime) -> tuple[str, str, float | None]:
    files = _newest(p["path"], JSONL_FILES)
    if not files:
        return "FAIL", "no file matches its path", None
    if files[0].suffix.lower() == ".jsonl":   # a monthly ledger: last month's when this one has no such line yet
        doc = _last_line([f for f in files if f.suffix.lower() == ".jsonl"], p)
        if doc is None:
            return "FAIL", f"no line with {p['field']}" + (" matching where" if p["where"] else ""), None
    else:
        doc, how = _read_json(files[0])
        if doc is None:
            return "FAIL", how, None
        if p["where"] and not _matches(doc, p["where"]):
            return "FAIL", "the file does not match where", None
    at = _when(_field(doc, p["field"]))
    if at is None:
        return "FAIL", f"{p['field']} is not a time", None
    return _aged((now - at).total_seconds(), p["max_age"], p["field"])


def probe_command(p: dict, now: datetime) -> tuple[str, str, float | None]:
    exe = shutil.which(p["argv"][0])
    if exe is None:
        return "FAIL", f"{_program(p['argv'][0])} not found", None
    # the output goes to a temporary file, not a pipe: a child that keeps a pipe open could hold the wait past the
    # timeout; the file is read for expect only, then deleted
    with tempfile.TemporaryFile() as out:
        try:
            tree = proctree.Tree([exe, *p["argv"][1:]], stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError) as exc:
            return "FAIL", f"could not start ({type(exc).__name__})", None
        with tree:
            try:
                code = tree.child.wait(timeout=p["timeout"])
            except subprocess.TimeoutExpired:
                tree.kill(KILL_WAIT)   # a .cmd or .bat shim's real program too, or a program's own child
                return "TIMEOUT", f"no exit within {alerts.every_text(p['timeout'])}", None
        if code not in p["ok_exit"]:
            return "FAIL", f"exit {code}", None
        if "expect" in p:
            out.seek(0)
            if not re.search(p["expect"], out.read(OUT_MAX).decode("utf-8", errors="replace")):
                return "FAIL", f"exit {code}, its output does not match expect", None
    return "OK", f"exit {code}", None


def probe_http(p: dict, now: datetime) -> tuple[str, str, float | None]:
    import urllib.error
    import urllib.request

    req = urllib.request.Request(p["url"], method="GET", headers={"User-Agent": "brain-probe"})
    try:
        with urllib.request.urlopen(req, timeout=p["timeout"]) as resp:   # http(s) only: parse refuses any other
            code = resp.status
    except urllib.error.HTTPError as exc:
        code = exc.code
    except TimeoutError:
        return "TIMEOUT", f"no answer within {alerts.every_text(p['timeout'])}", None
    except (urllib.error.URLError, OSError, ValueError) as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, TimeoutError):
            return "TIMEOUT", f"no answer within {alerts.every_text(p['timeout'])}", None
        return "FAIL", f"no answer ({type(reason).__name__})", None
    ok = code in p["ok_status"] if p["ok_status"] else 200 <= code < 400
    return ("OK" if ok else "FAIL"), f"HTTP {code}", None


RUNNERS = {"file-age": probe_file_age, "json-age": probe_json_age, "command": probe_command, "http": probe_http}


# --- a run ---

def _one(p: dict, now: datetime) -> tuple[str, str, float | None]:
    try:
        return RUNNERS[p["kind"]](p, now)
    except Exception as exc:  # a probe never stops the pass: its failure is its result
        return "FAIL", f"the probe failed ({type(exc).__name__})", None


def _into(p: dict, now: datetime, box: list, done: threading.Event) -> None:
    box.append(_one(p, now))
    done.set()


def measure(probes: list[dict], now: datetime | None = None) -> list[dict]:
    """Each probe run at once in its own daemon thread, waited for its timeout plus :data:`GRACE` from the start:
    [{name, kind, about, level, state, why, age_s}] in the order given. A probe still running then is TIMEOUT, and its
    thread (a stat on a share that does not answer) never holds the process at its exit."""
    now = now or alerts._now()
    start = time.monotonic()
    jobs = []
    for p in probes:
        box: list = []
        done = threading.Event()
        threading.Thread(target=_into, args=(p, now, box, done), name=f"brain-depprobe-{p['name']}",
                         daemon=True).start()
        jobs.append((p, box, done))
    out = []
    for p, box, done in jobs:
        if done.wait(max(0.0, start + p["timeout"] + GRACE - time.monotonic())) and box:
            state, why, age = box[0]
        else:
            state, why, age = "TIMEOUT", f"no result within {alerts.every_text(p['timeout'])}", None
        row = {"name": p["name"], "kind": p["kind"], "about": p["about"], "level": p["level"], "state": state,
               "why": why}
        if age is not None:
            row["age_s"] = round(age, 1)
        out.append(row)
    return out


def state_file() -> Path:
    return paths.brain_home() / FILE / "state.json"


def _shape(data: dict) -> str:
    bad = sorted(k for k, r in data.items() if not isinstance(r, dict))
    return f"{', '.join(bad[:3])} not an object" if bad else ""


_LATEST: dict = {}   # the last run of this process, by state file: read back even when it could not be saved


def run(cfg: config.Config | None = None, *, host: str | None = None, now: datetime | None = None,
        save: bool = True) -> dict:
    """This machine's probes run now and recorded: {host, at, probes: [rows with last_ok and since], errors,
    saved}. Nothing is written when no probe runs here and none was recorded."""
    now = now or alerts._now()
    host = host or timing.host()
    if paths.other_brain():   # another brain shown to read: its commands are not run, nor one's own shown as its
        return _none(host)
    probes, errors = declared(cfg)
    here = mine(probes, host)
    loaded = stateio.load(state_file(), known=STATE_V, check=_shape, aside=save)
    prev = {k: v for k, v in loaded.data.items() if not k.startswith("_")}
    at = alerts._iso(now)
    rows = [_with_history(r, prev.get(r["name"]) or {}, at) for r in measure(here, now)]
    data = {"host": host, "at": at, "probes": rows, "errors": errors, "saved": False}
    if save and (rows or prev):
        why = _record(loaded, rows, at, host)
        data["saved"] = not why
        data["errors"] = [*errors, why] if why else errors
    _LATEST[str(state_file())] = data
    return data


def _with_history(r: dict, p: dict, at: str) -> dict:
    """A row of this run given its time, its last OK and since when it is in its state (``p``: its last record)."""
    r["at"] = at
    r["last_ok"] = at if r["state"] == "OK" else p.get("last_ok") or ""
    r["since"] = p.get("since") if p.get("state") == r["state"] and p.get("since") else at
    return r


def _record(loaded: stateio.State, rows: list[dict], at: str, host: str) -> str:
    """The run saved to the state file: '' once saved, else why it was not."""
    record = {r["name"]: {k: v for k, v in r.items() if k != "name"} for r in rows}
    record["_run"] = {"at": at, "host": host}
    try:
        stateio.save(loaded, record)
    except (stateio.StateError, OSError) as exc:
        return f"not recorded: {exc}"
    return ""


def _none(host: str = "") -> dict:
    return {"host": host, "at": "", "probes": [], "errors": [], "saved": False}


def last() -> dict:
    """The last run's results on this machine (this process's own run first, else $BRAIN_HOME/probes/state.json):
    {host, at, probes, errors}; probes [] when none ever ran here."""
    if paths.other_brain():
        return _none()
    mem = _LATEST.get(str(state_file()))
    if mem is not None:
        return mem
    st = stateio.load(state_file(), known=STATE_V, check=_shape, aside=False)
    meta = st.data.get("_run") if isinstance(st.data.get("_run"), dict) else {}
    rows = [{"name": k, **v} for k, v in sorted(st.data.items()) if not k.startswith("_") and isinstance(v, dict)
            and v.get("state") in STATES]
    return {"host": meta.get("host") or "", "at": meta.get("at") or "", "probes": rows, "errors": [], "saved": True}


def unread(cfg: config.Config | None = None) -> dict[str, str]:
    """What hides a probe from :func:`last` though it may still be declared: {its name: why}, '' for every one: a
    config.json that does not load, a bad declaration, a state file that cannot be read. brain.alerts keeps their open
    alerts; a probe that was taken out of config.json is in none."""
    cfg = cfg or config.load()
    if cfg.error:
        return {"": cfg.error}
    out = unparsed(cfg)
    if _LATEST.get(str(state_file())) is None:
        st = stateio.load(state_file(), known=STATE_V, check=_shape, aside=False)
        if st.status == "unreadable":
            out[""] = st.refusal()
    return out


# --- the views ---

def _bad(rows: list[dict]) -> list[dict]:
    return [r for r in rows if r.get("state") != "OK"]


def _since_text(r: dict) -> str:
    last_ok = r.get("last_ok")
    return f"last OK {alerts._short(alerts._ts(last_ok))}" if alerts._ts(last_ok) else "never OK here"


def message(r: dict) -> str:
    """An alert's message: the probe, its state and why, what relies on it, its last OK."""
    return (f"dependency {r['name']} {r['state']}: {r.get('why') or ''}" + (f" ({r['about']})" if r.get("about")
                                                                           else "")
            + f"; {_since_text(r)}; brain probes")


def status_line(d: dict) -> str:
    """brain status's probes row (and the cockpit's health line)."""
    rows = d.get("probes") or []
    errs = d.get("errors") or []
    if not rows:
        return "none run on this machine" + (f"; {len(errs)} bad declaration(s): brain config --check" if errs else "")
    bad = _bad(rows)
    line = f"{len(rows) - len(bad)} of {len(rows)} OK" + "".join(
        f"; {r['name']} {r['state']} ({r.get('why')}; {_since_text(r)})" for r in bad)
    return line + (f"; run {alerts._short(alerts._ts(d['at']))}" if alerts._ts(d.get("at")) else "") + (
        f"; {len(errs)} bad declaration(s): brain config --check" if errs else "")


def render(d: dict) -> list[str]:
    """brain probes's text."""
    rows = d.get("probes") or []
    head = f"dependency probes on {d.get('host') or timing.host()}"
    lines = [head + (f", run {alerts._short(alerts._ts(d['at']))}" if alerts._ts(d.get("at")) else "")]
    if not rows:
        lines.append("  none declared for this machine (config.json probes; brain probes --kinds)")
    for r in rows:
        lines.append(f"  {r['state']:<8} {r['name']:<24} {r['kind']:<9} {r.get('why') or ''}"
                     + ("" if r["state"] == "OK" else f"; {_since_text(r)}")
                     + (f"  ({r['about']})" if r.get("about") else ""))
    lines += [f"  bad declaration: {e}" for e in d.get("errors") or []]
    return lines


def listing(cfg: config.Config | None = None) -> dict:
    """Every declared probe, whichever machine runs it: what brain probes --list prints (no target: a path, a URL or
    an argv stays in config.json)."""
    probes, errors = declared(cfg)
    here = {p["name"] for p in mine(probes)}
    return {"host": timing.host(), "probes": [{"name": p["name"], "kind": p["kind"], "level": p["level"],
                                               "machines": p["machines"], "about": p["about"],
                                               "here": p["name"] in here} for p in probes], "errors": errors}

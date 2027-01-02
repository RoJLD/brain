"""The seat stream (wi-brain-seat-stream; spec-brain-multi-seat § 3.6, MS-4, OW-5; LC-5): each machine writes one
branch of the planning repo's remote, ``machines/<machine>``, and no other; every seat reads the others by a fetch.
Zero token, standard library and git only.

**The branch.** ``refs/heads/machines/<machine>`` (``<machine>``: brain.machine.name), written by that machine only.
Its tree holds the streams, one append-only JSONL file per writer and kind::

  streams/<kind>/<writer>.jsonl

``<kind>`` is ``msg`` (the messages between agents, ``brain.msg/v1``: brain.msg) or ``beat`` (the heartbeats,
``brain.beat/v1``: a seat, its session, its item, when it was last seen) or ``allow`` (the account's lift of the usage
guard, ``brain.allow/v1``: brain.accountlift, written by ``brain usage allow`` alone) or
``review`` (a pull request's review, ``brain.review/v1``: brain.reviewproof, written by ``brain review stamp``); ``quota`` and ``cost`` are kept
for the quota readings and the cost buckets of the pools (wi-brain-quota-pools): a reader skips a kind it does not
know. A ``<writer>`` is the session that writes (its id), else ``<harness>-<account>`` of its seat: one writer per file. Every
line is a JSON object with its own ``v``; a line of a newer ``v``, or one this engine cannot parse, is skipped and
counted, never rewritten. The lifecycle reports of LC-5 (``wi-brain-fleet-report-branch``) live beside, under
``reports/``: one append-only file per brick of this machine, ``reports/<brick>.jsonl``, each line a
``lifecycle.report/v1`` document (brain.lifecycle) whose ``machine`` is this branch's (:func:`put_report`,
:func:`reports`). This module never touches another top folder.

**Where it is kept here.** A private bare repo, ``<BRAIN_HOME>/stream/<key>/repo.git`` (``<key>``: a digest of the
remote's URL, ``local`` without one), never a working checkout: an append reads the file at the branch's tip, adds
its line, and writes a commit with a temporary index (git plumbing), the local ref moved by a compare-and-swap
(``update-ref <new> <old>``). The appends of one machine are serialized by a local lock
(``<BRAIN_HOME>/locks/stream-<key>.lock``, brain.filelock): one writer per file, one machine per branch.

**The remote.** config.json ``coordination.stream`` (owner-only, brain.configset)::

  "coordination": {"stream": {"sync": "on", "remote": "origin", "fetch_minutes": 10, "keys": {...}}}

``remote`` is a remote's name in the brain's repo (``origin`` by default) or a URL: a machine with a deploy key of
its own (``wi-brain-fleet-report-branch``, the owner's gesture) names an SSH host alias whose key is that deploy key,
``git@<alias>:<owner>/<repo>.git``; the engine never names a key file. A remote whose URL ends with the
``owner/name`` of a repo config.json ``public.repos`` lists is refused, whatever its host, an alias included (a stream
names its machine, its seats and its sessions); whether another one is public is the owner's to know: no host is
asked. ``sync`` ``off`` keeps everything here (no push, no fetch), and so does any value but ``on``; unset, it is on
once a remote resolves. A push is a fast-forward of this machine's own branch, never a force: the pre-push hook
(brain.prepush) lets it through. A push refused as non-fast-forward (this machine's branch moved on the remote: a
reinstall, a second clone) fetches the remote's tip and merges it in: each file the union of both sides' lines,
none lost, none twice. A push that cannot reach the remote is no error: the lines wait here, the next push carries
them.

**Reading.** :func:`fetch` reads every ``refs/heads/machines/*`` into ``refs/brain-stream/<machine>`` (pruned); the
readers (:func:`records`) read this machine's local branch and every other machine's mirror. A line found on the
branch of machine ``M`` whose ``seat`` (or ``from.seat``; an ``allow`` or ``review`` line's ``machine``) names another machine is
refused (:attr:`Read.refused`):
only ``M`` writes there, so the branch authenticates the machine part of the seat (spec § 3.6).
"""

from __future__ import annotations

import contextlib
import contextvars
import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

PREFIX = "machines"                    # the branch of a machine: refs/heads/machines/<machine>
MIRROR = "refs/brain-stream"           # the local mirror of the remote's machine branches
TOP = "streams"                        # the tree's folder of the streams
REPORTS = "reports"                    # beside it, the lifecycle reports of this machine's bricks (LC-5)
REPORT_KEEP_HOURS = 24                 # an unchanged report is written again after this long: the machine still reports
REPORT_AHEAD_HOURS = 1                 # a report dated further ahead of now than this is a wrong clock's
KINDS = ("msg", "beat", "allow", "review")   # the kinds this engine writes; quota and cost are the pools'
RESERVED = ("quota", "cost")
BEAT_V = 1
GIT_TIMEOUT = 30
FETCH_MINUTES = 10
LOCK_TTL = 120.0
AUTHOR = ("brain stream", "stream@brain.invalid")
WRITER_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
MACHINE_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
UNREACHABLE = re.compile(r"(?i)could not resolve|unable to access|could not read from remote|connection (?:refused|"
                         r"timed out|reset)|network is unreachable|does not appear to be a git repository|"
                         r"repository not found|timed out|permission denied")
SYNCS = ("on", "off")


class StreamError(Exception):
    """A stream operation that did not happen (exit 2): git failing, a public remote, a branch that is not ours."""


# --- names ---

def writer_name(raw: str) -> str:
    """``raw`` as a writer's file name: letters, digits, '.', '_', '-' (others become '-'), 100 at most."""
    w = re.sub(r"[^A-Za-z0-9._-]+", "-", str(raw or "")).strip("-.")[:100]
    if not w or not WRITER_RE.fullmatch(w) or ".." in w or w.endswith(".lock"):
        raise StreamError(f"{raw!r} cannot name a stream's writer")
    return w


def branch_of(machine_name: str) -> str:
    if not MACHINE_RE.fullmatch(machine_name or ""):
        raise StreamError(f"{machine_name!r} is not a machine's name ([a-z0-9-], 40 at most)")
    return f"refs/heads/{PREFIX}/{machine_name}"


def path_of(kind: str, writer: str) -> str:
    if kind not in KINDS + RESERVED:
        raise StreamError(f"{kind!r}: a stream kind is one of {', '.join(KINDS + RESERVED)}")
    return f"{TOP}/{kind}/{writer_name(writer)}.jsonl"


def iso(t: datetime | None = None) -> str:
    return (t or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- the settings ---

def settings(cfg_data: dict | None = None) -> dict:
    """config.json ``coordination.stream`` ({} when unset or not a mapping)."""
    if cfg_data is None:
        from . import config
        cfg_data = config.load().data
    coord = cfg_data.get("coordination") if isinstance(cfg_data, dict) else None
    s = coord.get("stream") if isinstance(coord, dict) else None
    return s if isinstance(s, dict) else {}


def sync_on(cfg_data: dict | None = None) -> bool:
    """Whether the settings let the stream leave this machine: ``sync`` unset or ``on``. Any other value (``false``,
    ``OFF``: brain config --check reports it) keeps everything here, as ``off`` does."""
    return settings(cfg_data).get("sync", "on") == "on"


def fetch_minutes(cfg_data: dict | None = None) -> int:
    v = settings(cfg_data).get("fetch_minutes")
    return v if isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 1440 else FETCH_MINUTES


# --- git ---

_UNTIL: contextvars.ContextVar[float | None] = contextvars.ContextVar("stream_until", default=None)


@contextlib.contextmanager
def within(seconds: float | None):
    """Every git call of the block shares ``seconds``: each gets what is left of them, StreamError once they are spent
    (a hook must answer whatever git does). None: each call has its own timeout."""
    token = _UNTIL.set(None if seconds is None else time.monotonic() + seconds)
    try:
        yield
    finally:
        _UNTIL.reset(token)


def _left(timeout: float) -> float:
    """``timeout``, or what is left of the block's time (:func:`within`) when that is less."""
    until = _UNTIL.get()
    if until is None:
        return timeout
    left = until - time.monotonic()
    if left <= 0:
        raise StreamError("git has no time left")
    return min(timeout, left)


def _env() -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    env.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    return env


def git(repo: Path, *args: str, data: bytes | str | None = None, env: dict | None = None,
        timeout: float = GIT_TIMEOUT, raw: bool = False) -> subprocess.CompletedProcess:
    """git in ``repo`` (a bare repo: ``--git-dir``), never a prompt nor a console window; bytes in and out (no
    newline translated), stdout decoded unless ``raw``. StreamError when git cannot run or does not answer in time."""
    payload, timeout = data.encode("utf-8") if isinstance(data, str) else data, _left(timeout)
    try:
        r = subprocess.run(["git", f"--git-dir={repo}", *args], input=payload, capture_output=True, timeout=timeout,
                           env={**_env(), **(env or {})}, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise StreamError(f"git {args[0]} did not answer in {timeout:.0f} s") from None
    except OSError as exc:
        raise StreamError(f"git cannot run: {exc}") from None
    r.stderr = r.stderr.decode("utf-8", "replace")
    if not raw:
        r.stdout = r.stdout.decode("utf-8", "replace")
    return r


def _ok(r: subprocess.CompletedProcess, what: str) -> str:
    if r.returncode != 0:
        why = (r.stderr or "").strip().splitlines()
        raise StreamError(f"{what} failed: {why[-1] if why else f'exit {r.returncode}'}")
    return r.stdout.strip() if isinstance(r.stdout, str) else r.stdout


def _last(text: str) -> str:
    lines = [ln for ln in (text or "").strip().splitlines() if ln.strip()]
    return lines[-1] if lines else ""


# --- the store ---

@dataclass(frozen=True)
class Store:
    """This machine's stream store: the private bare repo, the remote's URL ('' : none) and this machine's name."""
    home: Path
    url: str
    machine: str
    sync: bool

    @property
    def repo(self) -> Path:
        return self.home / "repo.git"

    @property
    def branch(self) -> str:
        return branch_of(self.machine)

    @property
    def key(self) -> str:
        return self.home.name

    def mirror(self, machine_name: str) -> str:
        return f"{MIRROR}/{machine_name}"


def key_of(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16] if url else "local"


def remote_url(root: Path | None, cfg_data: dict) -> str:
    """The stream's remote URL: ``coordination.stream.remote`` (a URL, or a remote of the brain's repo, ``origin`` by
    default), '' when none resolves (no repo, no such remote). Never an option: a value starting with '-' is none."""
    name = settings(cfg_data).get("remote") or "origin"
    if not isinstance(name, str) or not name or name.startswith("-"):
        return ""
    if "://" in name or re.match(r"^[\w.-]+@[\w.-]+:", name) or Path(name).is_absolute():
        return name
    if root is None:
        return ""
    try:
        r = subprocess.run(["git", "-C", str(root), "remote", "get-url", name], capture_output=True,
                           timeout=_left(10), env=_env(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError, StreamError):
        return ""
    return r.stdout.decode("utf-8", "replace").strip() if r.returncode == 0 else ""


def _public(url: str, cfg_data: dict) -> bool:
    """Whether ``url`` ends with the ``owner/name`` of one of the brain's public repos (config.json ``public.repos``,
    read from ``cfg_data``), whatever its host, its port and its case: an SSH host alias says nothing of the host behind
    it, and the same name on another host is most often that repo's mirror."""
    pub = cfg_data.get("public") if isinstance(cfg_data, dict) else None
    repos = pub.get("repos") if isinstance(pub, dict) else None
    if not isinstance(repos, list):
        return False
    parts = [p for p in re.split(r"[:/\\]+", url.strip().lower()) if p]
    return "/".join(parts[-2:]).removesuffix(".git") in {r.lower() for r in repos if isinstance(r, str)}


def open_store(root: Path | None = None, cfg_data: dict | None = None, machine_name: str = "", *,
               url: str | None = None, create: bool = True) -> Store:
    """This machine's store for the brain at ``root`` (its config.json's ``coordination.stream``): the bare repo
    created on first use, unless ``create`` is false. ``url``: the remote's, when the caller has it. StreamError for a
    public remote."""
    from . import config, machine, paths
    if cfg_data is None:
        cfg_data = config.load(root).data
    url = remote_url(root, cfg_data) if url is None else url
    if url and _public(url, cfg_data):
        raise StreamError("the stream's remote is a public repo (its URL ends with a name of public.repos): a stream "
                          "names its machine, its seats and its sessions, it lives on a private planning repo's remote "
                          "(coordination.stream.remote)")
    st = Store(paths.brain_home() / "stream" / key_of(url), url, machine_name or machine.name(),
               bool(url) and sync_on(cfg_data))
    if create and not (st.repo / "HEAD").is_file():
        st.home.mkdir(parents=True, exist_ok=True)
        _ok(git(st.repo, "init", "--bare", "--quiet", str(st.repo)), "git init --bare (the stream's repo)")
    return st


def tip(st: Store, ref: str | None = None) -> str:
    r = git(st.repo, "rev-parse", "--verify", "--quiet", (ref or st.branch) + "^{commit}")
    return r.stdout.strip() if r.returncode == 0 else ""


def _read_blob(st: Store, commit: str, path: str) -> bytes:
    if not commit:
        return b""
    r = git(st.repo, "cat-file", "blob", f"{commit}:{path}", raw=True)
    return r.stdout if r.returncode == 0 else b""


def _commit(st: Store, parents: list[str], files: dict[str, bytes], message: str) -> str:
    """A commit whose tree is the first parent's with ``files`` ({path: content}) written over it."""
    with tempfile.TemporaryDirectory(prefix="brain-stream-") as tmp:
        env = {"GIT_INDEX_FILE": str(Path(tmp) / "index")}
        if parents:
            _ok(git(st.repo, "read-tree", parents[0], env=env), "git read-tree")
        else:
            _ok(git(st.repo, "read-tree", "--empty", env=env), "git read-tree --empty")
        for path, content in sorted(files.items()):
            blob = _ok(git(st.repo, "hash-object", "-w", "--stdin", data=content), "git hash-object")
            _ok(git(st.repo, "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", env=env),
                "git update-index")
        tree = _ok(git(st.repo, "write-tree", env=env), "git write-tree")
    name, mail = AUTHOR
    when = iso()
    cenv = {"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": mail, "GIT_COMMITTER_NAME": name,
            "GIT_COMMITTER_EMAIL": mail, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    args = ["commit-tree", "--no-gpg-sign", tree]
    for p in parents:
        args += ["-p", p]
    return _ok(git(st.repo, *args, "-m", message, env=cenv), "git commit-tree")


def _lock(st: Store):
    from . import filelock
    return filelock.Lock(f"stream-{st.key}", LOCK_TTL, what="the seat stream's appends")


def _line(record: dict) -> bytes:
    text = json.dumps(record, ensure_ascii=False, sort_keys=False, separators=(",", ":"))
    if "\n" in text or "\r" in text:   # json.dumps escapes them: a raw one would split the line
        raise StreamError("a stream line holds a raw newline")
    try:
        return (text + "\n").encode("utf-8")
    except UnicodeEncodeError:
        raise StreamError("a stream line holds text that is not UTF-8 (a lone surrogate): nothing written") from None


def append(st: Store, kind: str, writer: str, record: dict, message: str = "") -> str:
    """``record`` appended as one line to ``streams/<kind>/<writer>.jsonl`` on this machine's branch, under the
    local lock; the new commit's sha. The first append of a fresh store seeds the branch from the remote's (a
    reinstalled machine keeps its history), when it can be read."""
    return _append(st, path_of(kind, writer), _line(record), message or f"stream: {kind} by {writer}")


def _append(st: Store, path: str, line: bytes, message: str, unless=None) -> str:
    """``line`` appended to ``path`` on this machine's branch, under the local lock; the new commit's sha.
    ``unless(content)``, read under the lock with the file as it is: true leaves the branch as it is, and '' is
    returned."""
    from . import filelock
    try:
        with _lock(st).acquire(wait=30.0):
            old = tip(st)
            if not old and st.sync:
                _seed(st)
                old = tip(st)
            before = _read_blob(st, old, path)
            if unless is not None and unless(before):
                return ""
            new = _commit(st, [old] if old else [], {path: before + line}, message)
            _ok(git(st.repo, "update-ref", st.branch, new, old or "0" * 40), "git update-ref (the stream's branch)")
    except filelock.Held as exc:
        raise StreamError(f"the stream's lock is held ({exc}): try again") from None
    except filelock.LockError as exc:
        raise StreamError(str(exc)) from None
    return new


def _seed(st: Store) -> None:
    """This machine's branch as the remote holds it, when this store has none yet (quiet when the remote has none
    or cannot be read: the branch then starts here)."""
    try:
        r = git(st.repo, "fetch", "--no-tags", "--quiet", "--no-write-fetch-head", st.url,
                f"+{st.branch}:{st.mirror(st.machine)}")
    except StreamError:
        return
    mine = tip(st, st.mirror(st.machine)) if r.returncode == 0 else ""
    if mine:
        git(st.repo, "update-ref", st.branch, mine, "0" * 40)


# --- push and fetch ---

@dataclass
class Sync:
    pushed: bool = False
    fetched: bool = False
    merged: bool = False
    skipped: str = ""
    error: str = ""
    machines: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"pushed": self.pushed, "fetched": self.fetched, "merged": self.merged, "skipped": self.skipped,
                "error": self.error, "machines": self.machines}


def _state_file(st: Store) -> Path:
    return st.home / "state.json"


def state(st: Store) -> dict:
    try:
        data = json.loads(_state_file(st).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and data.get("v", 1) == 1 else {}


def _note(st: Store, **kw) -> None:
    """The time of a push or a fetch in state.json, through a temporary file of this writer's own (several fetches may
    end at once). The file is derived: one that cannot be written (held by another process on Windows, a full disk) is
    tried again for a moment, then goes to errors.log; it never fails the push or the fetch that is done."""
    data = {**state(st), "v": 1, **kw}
    f = _state_file(st)
    tmp = f.with_name(f"{f.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    for left in (4, 3, 2, 1, 0):
        try:
            tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
            os.replace(tmp, f)
            return
        except OSError as exc:
            if left:
                time.sleep(0.02)
                continue
            from .capture import _log_error
            _log_error("stream state", exc)
    with contextlib.suppress(OSError):
        tmp.unlink()


def push(st: Store, timeout: float = 60) -> Sync:
    """This machine's branch pushed as a fast-forward (never a force). A refusal because the remote's branch moved
    merges it in (each file the union of both sides' lines) and pushes again, once. An unreachable remote is no
    error: :attr:`Sync.error` says why and the lines wait here."""
    out = Sync()
    if not st.sync:
        out.skipped = "sync off (no remote, or coordination.stream.sync is not on)"
        return out
    head = tip(st)
    if not head:
        out.skipped = "nothing written on this machine yet"
        return out
    for attempt in (1, 2):
        r = git(st.repo, "push", "--quiet", st.url, f"{st.branch}:{st.branch}", timeout=timeout)
        if r.returncode == 0:
            out.pushed = True
            _note(st, pushed=iso(), pushed_sha=tip(st))
            return out
        text = (r.stderr or "") + (r.stdout or "")
        if UNREACHABLE.search(text):
            out.error = f"the remote is unreachable ({_last(text)}): the lines wait here"
            return out
        if attempt == 1 and re.search(r"(?i)non-fast-forward|fetch first|rejected", text):
            try:
                out.merged = _merge_remote(st)
            except StreamError as exc:
                out.error = str(exc)
                return out
            continue
        out.error = f"git push failed: {_last(text) or f'exit {r.returncode}'}"
        return out
    return out


def _merge_remote(st: Store) -> bool:
    """The remote's tip of this machine's branch merged into the local one: each file the union of the lines of
    both sides (the local order first, then the remote's lines it lacks). True when a merge commit was written."""
    r = git(st.repo, "fetch", "--no-tags", "--quiet", "--no-write-fetch-head", st.url,
            f"+{st.branch}:{st.mirror(st.machine)}")
    if r.returncode != 0:
        raise StreamError(f"the remote's branch could not be read to merge it: {_last(r.stderr)}")
    theirs = tip(st, st.mirror(st.machine))
    with _lock(st).acquire(wait=30.0):
        ours = tip(st)
        if not theirs or theirs == ours:
            return False
        base = git(st.repo, "merge-base", "--is-ancestor", theirs, ours)
        if base.returncode == 0:
            return False
        files: dict[str, bytes] = {}
        # The reports beside the streams are append-only lines too: the same union keeps both sides'.
        for path in sorted({p for c in (ours, theirs) for top in (TOP, REPORTS) for p in _paths(st, c, top=top)}):
            a, b = _read_blob(st, ours, path), _read_blob(st, theirs, path)
            seen = set(a.splitlines())
            extra = [ln for ln in b.splitlines() if ln and ln not in seen]
            joined = a if a.endswith(b"\n") or not a else a + b"\n"
            files[path] = joined + b"".join(ln + b"\n" for ln in extra)
        new = _commit(st, [ours, theirs], files, "stream: merge of this machine's branch as the remote held it")
        _ok(git(st.repo, "update-ref", st.branch, new, ours), "git update-ref (the merge)")
    return True


def _paths(st: Store, commit: str, kind: str = "", top: str = TOP) -> list[str]:
    if not commit:
        return []
    where = f"{top}/{kind}/" if kind else f"{top}/"
    r = git(st.repo, "ls-tree", "-r", "--name-only", commit, "--", where)
    return [p for p in r.stdout.splitlines() if p.endswith(".jsonl")] if r.returncode == 0 else []


def fetch(st: Store, timeout: float = 60) -> Sync:
    """Every machine's branch of the remote into the local mirror (pruned), its time noted. An unreachable remote,
    one that never answers included, is no error: :attr:`Sync.error` says why, the mirror stays as the last fetch left
    it."""
    out = Sync()
    if not st.sync:
        out.skipped = "sync off (no remote, or coordination.stream.sync is not on)"
        return out
    try:
        r = git(st.repo, "fetch", "--no-tags", "--prune", "--quiet", "--no-write-fetch-head", st.url,
                f"+refs/heads/{PREFIX}/*:{MIRROR}/*", timeout=timeout)
        why = "" if r.returncode == 0 else _last(r.stderr) or "git fetch"
    except StreamError as exc:
        why = str(exc)
    if why:
        out.error = f"the remote could not be read ({why}): the last fetch stands"
        return out
    out.fetched = True
    out.machines = machines(st)
    _note(st, fetched=iso())
    return out


def machines(st: Store) -> list[str]:
    """The machines whose branch this store holds: this one (when it wrote) and the mirror's."""
    r = git(st.repo, "for-each-ref", "--format=%(refname)", f"{MIRROR}/")
    seen = {ln[len(MIRROR) + 1:] for ln in r.stdout.splitlines() if ln.startswith(MIRROR + "/")}
    if tip(st):
        seen.add(st.machine)
    return sorted(m for m in seen if MACHINE_RE.fullmatch(m))


def fetched_age(st: Store, now: datetime | None = None) -> float | None:
    """Seconds since the last fetch, None when there was none."""
    at = state(st).get("fetched")
    try:
        t = datetime.strptime(str(at), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return ((now or datetime.now(timezone.utc)) - t).total_seconds()


# --- reading ---

@dataclass
class Read:
    """The lines of one kind across the machines: each with its machine and writer; what was skipped or refused."""
    lines: list[tuple[str, str, dict]] = field(default_factory=list)   # (machine, writer, record)
    skipped: int = 0                    # not JSON, not an object, a newer v
    refused: list[str] = field(default_factory=list)   # a line that names another machine's seat


def _seat_machine(record: dict, kind: str) -> str:
    if kind in ("allow", "review"):   # no seat: such a line names its machine
        return m if isinstance(m := record.get("machine"), str) else ""
    frm = record.get("from")
    s = frm.get("seat") if isinstance(frm, dict) else record.get("seat")
    return s.split("/", 1)[0] if isinstance(s, str) and "/" in s else ""


def records(st: Store, kind: str, newest: int = 0) -> Read:
    """Every line of ``kind`` on this machine's branch and on the mirror of the others' (this machine's own mirror
    left out: its local branch is the truth here). A line whose seat names a machine other than its branch's is
    refused, said in :attr:`Read.refused`."""
    out = Read()
    refs = [(st.machine, st.branch)] + [(m, st.mirror(m)) for m in machines(st) if m != st.machine]
    for m, ref in refs:
        head = tip(st, ref)
        paths = _paths(st, head, kind)
        if not paths:
            continue
        r = git(st.repo, "cat-file", "--batch", data="".join(f"{head}:{p}\n" for p in paths), raw=True)
        blobs = _batch(r.stdout if r.returncode == 0 else b"")
        for p, blob in zip(paths, blobs + [None] * (len(paths) - len(blobs)), strict=False):
            writer = p.rsplit("/", 1)[-1][:-len(".jsonl")]
            for raw in (blob or b"").split(b"\n"):
                if not raw.strip():
                    continue
                try:
                    rec = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, ValueError, RecursionError):   # RecursionError: nested past any use
                    out.skipped += 1
                    continue
                if not isinstance(rec, dict) or not isinstance(rec.get("v"), int) or rec["v"] > 1:
                    out.skipped += 1
                    continue
                sm = _seat_machine(rec, kind)
                if sm != m:
                    rid = rec["id"] if isinstance(rec.get("id"), str) else ""
                    out.refused.append(f"{m}/{writer}: a line {rid} that names the seat of "
                                       f"{sm or 'no machine'} on the branch of {m}: refused")
                    continue
                out.lines.append((m, writer, rec))
    if newest:
        out.lines = sorted(out.lines, key=lambda x: str(x[2].get("at") or ""))[-newest:]
    return out


def blobs(st: Store, ref: str, prefix: str) -> list[tuple[str, bytes | None]]:
    """(path, content) of each file under ``prefix`` at the tip of ``ref``, in name order; [] when it holds none."""
    head = tip(st, ref)
    r = git(st.repo, "ls-tree", "-r", "--name-only", head, "--", prefix) if head else None
    paths = r.stdout.splitlines() if r is not None and r.returncode == 0 else []
    if not paths:
        return []
    c = git(st.repo, "cat-file", "--batch", data="".join(f"{head}:{p}\n" for p in paths), raw=True)
    got = _batch(c.stdout if c.returncode == 0 else b"")
    return list(zip(paths, got + [None] * (len(paths) - len(got)), strict=False))


def _batch(out: bytes) -> list[bytes | None]:
    res: list[bytes | None] = []
    rest = out
    while rest:
        head, nl, rest = rest.partition(b"\n")
        if not nl:
            break
        parts = head.split()
        if len(parts) == 3 and parts[2].isdigit():
            size = int(parts[2])
            res.append(rest[:size])
            rest = rest[size + 1:]
        else:
            res.append(None)
    return res


# --- heartbeats ---

def beat_record(seat_text: str, session: str = "", item: str = "", at: str = "") -> dict:
    """A heartbeat line (``brain.beat/v1``): the seat, its session, the item it works on, when it was seen. No
    prompt, no text."""
    rec = {"v": BEAT_V, "kind": "beat", "at": at or iso(), "seat": seat_text}
    if session:
        rec["session"] = session
    if item:
        rec["item"] = item
    return rec


def last_beats(st: Store) -> dict[str, dict]:
    """The newest heartbeat of each seat across the machines: {seat: record}."""
    out: dict[str, dict] = {}
    for _, _, rec in records(st, "beat").lines:
        s = rec.get("seat")
        if isinstance(s, str) and str(rec.get("at") or "") >= str(out.get(s, {}).get("at") or ""):
            out[s] = rec
    return out


# --- the lifecycle reports (LC-5; wi-brain-fleet-report-branch) ---

@dataclass
class Reports:
    """The newest report of each brick of each machine, and what could not be taken for one."""
    last: dict[str, dict[str, dict]] = field(default_factory=dict)   # {machine: {brick: report}}
    # a line that is no report this engine reads, said by its file; the reports dated in the future, once per file
    unread: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)   # a report that names another machine, or another brick


def report_path(brick: str) -> str:
    """``reports/<brick>.jsonl``; StreamError for a brick whose id cannot name a file as it is."""
    if not isinstance(brick, str) or not WRITER_RE.fullmatch(brick) or ".." in brick or brick.endswith(".lock"):
        raise StreamError(f"{brick!r} cannot name a brick's reports (letters, digits, '.', '_', '-', 100 at most)")
    return f"{REPORTS}/{brick}.jsonl"


def _when(text) -> datetime | None:
    try:
        return datetime.strptime(str(text), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _said_alike(a: dict, b: dict) -> bool:
    """Two reports that say the same but for when they were taken."""
    times = ("started", "finished")
    return {k: v for k, v in a.items() if k not in times} == {k: v for k, v in b.items() if k not in times}


def put_report(st: Store, rep: dict, *, now: datetime | None = None, keep_hours: float = REPORT_KEEP_HOURS) -> str:
    """One lifecycle report of a brick of this machine, appended to ``reports/<brick>.jsonl`` on this machine's
    branch; the new commit's sha. A report that says what the brick's last one said is not written again before
    ``keep_hours`` have passed since that one: '' is returned, and the branch grows with what changes, plus one line
    a day that says the machine still reports. After a last one dated later than ``now`` (a wrong clock's), it is
    written at once. StreamError for a document that is no ``lifecycle.report/v1``, and for one whose ``machine`` is
    not this store's: a branch holds its own machine's reports and no other."""
    from . import lifecycle
    try:
        rep = lifecycle.read(rep, "the report")
    except lifecycle.ReportError as exc:
        raise StreamError(str(exc)) from None
    if rep.get("machine") != st.machine:
        raise StreamError(f"the report names the machine {rep.get('machine')!r}: this branch holds the reports of "
                          f"{st.machine} only")
    path = report_path(rep["brick"])
    at = now or datetime.now(timezone.utc)

    def unchanged(content: bytes) -> bool:
        lines = [ln for ln in content.split(b"\n") if ln.strip()]
        try:
            last = json.loads(lines[-1].decode("utf-8")) if lines else None
        except (UnicodeDecodeError, ValueError, RecursionError):
            return False
        if not isinstance(last, dict) or not _said_alike(last, rep):
            return False
        then = _when(last.get("finished"))
        return then is not None and 0 <= (at - then).total_seconds() < keep_hours * 3600

    return _append(st, path, _line(rep), f"report: {rep['verb']} of {rep['brick']}", unless=unchanged)


def reports(st: Store, now: datetime | None = None) -> Reports:
    """The newest report of each brick, on this machine's branch and on the mirror of the others'. A line that is no
    report this engine reads (not JSON, a newer format, a broken document) is said in :attr:`Reports.unread` and
    never taken for one; a report whose ``machine`` is not its branch's, or whose ``brick`` is not its file's, is
    refused: only a machine writes its branch, so the branch says whose report it is. A report finished more than
    ``REPORT_AHEAD_HOURS`` after ``now`` is a wrong clock's, and would stay the newest until that date: it is left
    out, and how many of them a brick of a machine has is said once, in :attr:`Reports.unread` too."""
    from . import lifecycle
    limit = iso((now or datetime.now(timezone.utc)) + timedelta(hours=REPORT_AHEAD_HOURS))
    out = Reports()
    refs = [(st.machine, st.branch)] + [(m, st.mirror(m)) for m in machines(st) if m != st.machine]
    for m, ref in refs:
        head = tip(st, ref)
        paths = _paths(st, head, top=REPORTS)
        if not paths:
            continue
        r = git(st.repo, "cat-file", "--batch", data="".join(f"{head}:{p}\n" for p in paths), raw=True)
        blobs = _batch(r.stdout if r.returncode == 0 else b"")
        for p, blob in zip(paths, blobs + [None] * (len(paths) - len(blobs)), strict=False):
            brick, ahead = p.rsplit("/", 1)[-1][:-len(".jsonl")], 0
            for n, raw in enumerate((blob or b"").split(b"\n"), 1):
                if not raw.strip():
                    continue
                where = f"{m}/{brick} line {n}"
                try:
                    rep = lifecycle.read(json.loads(raw.decode("utf-8")), where)
                except lifecycle.ReportError as exc:
                    out.unread.append(str(exc))
                    continue
                except (UnicodeDecodeError, ValueError, RecursionError):
                    out.unread.append(f"{where}: not JSON")
                    continue
                if rep.get("machine") != m or rep.get("brick") != brick:
                    out.refused.append(f"{where}: a report of {rep.get('brick')!r} on {rep.get('machine')!r}, "
                                       f"found in the file of {brick} on the branch of {m}: refused")
                    continue
                if str(rep.get("finished") or "") > limit:   # compared as text, as below: a time in another form too
                    ahead += 1
                    continue
                kept = out.last.setdefault(m, {})
                if str(rep.get("finished") or "") >= str(kept.get(brick, {}).get("finished") or ""):
                    kept[brick] = rep
            if ahead:
                out.unread.append(f"{m}/{brick}: {ahead} report(s) dated more than {REPORT_AHEAD_HOURS} h from now, "
                                  "left out: a clock is wrong, that machine's or this one's")
    return out

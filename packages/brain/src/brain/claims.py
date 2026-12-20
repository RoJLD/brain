"""Claims across seats (wi-brain-claims; spec-brain-multi-seat § 3.2, MS-3, OW-1, OW-3, OW-4): which seat works on
which item, as create-only Git refs on the planning repo's remote. Zero token, standard library and git only.

**The ref.** ``refs/claims/<project>/<item>`` on the remote of the planning repo (the git repo that holds the
project's graph store), pointing at a **claim commit**: a root commit (no parent) whose tree holds one file,
``claim.json``, the format ``claim/v1``::

  {"v": 1, "project": ..., "item": ..., "lot": ..., "seat": "<machine>/<harness>/<account>",
   "session": ..., "branch": ..., "at": ..., "lease_until": ..., "note": ...}

``at`` is when the seat took it, ``lease_until`` when its lease runs out (UTC, ``YYYY-MM-DDTHH:MM:SSZ``). The commit's
author and committer are ``brain claim`` (never the user's git identity) and it is never signed. A reader keeps a
field it does not know and reports it (:attr:`Claim.unknown`); a ``v`` above 1 is read as it is.

**The operations**, each a compare-and-swap on the remote (``git push --force-with-lease=<ref>:<expect>``: the server
updates the ref only from the value the push names, atomically):

  claim     create the ref only if it is absent (``<expect>`` empty); several items at once: a partial failure
            releases what this call took, so a lot holds all its items or none;
  renew     move the ref from the sha it holds to a new claim commit, its lease pushed forward (the seat's own);
  release   delete the ref from the sha it holds (the seat's own);
  break     the same delete, only once ``lease_until`` has passed (any seat): a stale claim;
  on merge  the same delete, any seat's and whatever its lease, once the item is closed on main (:func:`on_merge`,
            wi-brain-claims-release-on-merge): ``brain close --write`` releases the claim of its item, the merger
            (brain.ship) after ``gh pr merge`` those of the items the merge closed; a claim taken after the merge
            stays.

**The lease** is :data:`LEASE` (6 h) by default (``--lease-hours``, kept in the held record). The Claude Code Stop
hook (brain.capture.stop calls :func:`hook`, which reads :func:`due`) renews the claims its session took once half
their own lease has gone: it reads only the local record of what this
machine holds (``<BRAIN_HOME>/claims/held.json``, brain.stateio) and starts the renewal detached, so the turn never
waits on the network. A harness without the hooks runs ``brain claim --renew``.

**Who reads them.** ``brain claims [--json]``: one ``git fetch`` of ``refs/claims/*`` into the local mirror
``refs/brain-claims/<remote>/*``, the payloads read from it, the list cached a minute
(``<BRAIN_HOME>/cache/claims/<key>.json``, derived); every write clears the cache.

**On or off** (:func:`mode`): config.json ``coordination.claims`` ``on`` or ``off`` (owner-only, brain.configset);
unset, claims are on once this machine declares a second seat (machine.json ``seats``, brain.seat) and off with one
or none: nothing changes at n = 1. Off, ``brain claim`` claims nothing and says so (exit 0). On, they **fail
closed**: no seat, an unreachable remote, a remote that refuses or a git failure is exit 2 with the reason (the
planner, brain.planclaims, keeps a lot from starting on it). A public remote (config.json
public.repos) is refused: a claim names its machine and its session. A note that holds a secret is never sent.

**The floor's rule** (OW-3, brain.floor.push_refusal and brain.floorguard, check ``claims``), under config.json
floor.refuse or floor.only (off by default): a ``git push`` typed in a session that writes under ``refs/claims/``
(a destination, a deletion, a pattern that covers it) and a ``gh api`` write of a ``git/refs/claims`` ref are
refused; a push that also writes main or forces is one check (``main+claims``, ``force+claims``), so lifting one
of them never lets the other through. The
pre-push hook (brain.prepush) lets any push under ``refs/claims/`` through, ``brain claim``'s among them.

The HTTP-only path (GitHub's create-ref API) is not built: every machine that runs the engine has git, and the
API's ref update is not a compare-and-swap for a renew or a release.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCHEMA = "claim/v1"
V = 1
NS = "refs/claims"
MIRROR = "refs/brain-claims"   # the local mirror of a remote's claims: refs/brain-claims/<remote>/<project>/<item>
FILE = "claim.json"
FIELDS = ("v", "project", "item", "lot", "seat", "session", "branch", "at", "lease_until", "note")
LEASE = timedelta(hours=6)
CACHE_S = 60          # how long brain claims trusts its last read
GIT_TIMEOUT = 30      # seconds, each git call
HELD_V = 1
RENEW_GAP = timedelta(minutes=10)   # the Stop hook starts one renewal per claim in that time at most
AUTHOR = ("brain claim", "claims@brain.invalid")
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
REMOTE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,99}")   # never a leading '-': not an option
NOTE_MAX = 200
MODES = ("on", "off")
UNREACHABLE = re.compile(r"(?i)could not resolve|unable to access|could not read from remote|connection (?:refused|"
                         r"timed out|reset)|network is unreachable|does not appear to be a git repository|"
                         r"repository not found|timed out")


class ClaimError(Exception):
    """A claim operation that did not happen: ``code`` 1 refused (held by another seat, not stale, not this seat's),
    2 failed closed (claims on with no seat, an unreachable remote, git failing)."""

    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code


# --- names, times, the payload ---

def check_name(kind: str, value: str) -> str:
    """``value`` when it is a valid project or item name for a ref (letters, digits, ``.``, ``_``, ``-``; no ``..``,
    no ``.lock`` at its end), else ClaimError."""
    v = str(value or "")
    if not NAME_RE.fullmatch(v) or ".." in v or v.endswith((".lock", ".")):
        raise ClaimError(f"{kind} {v!r} cannot name a claim ref (letters, digits, '.', '_', '-')")
    return v


def ref_of(project: str, item: str) -> str:
    return f"{NS}/{check_name('project', project)}/{check_name('item', item)}"


def iso(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(text: object) -> datetime | None:
    if not isinstance(text, str) or not text:
        return None
    try:
        t = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _now() -> datetime:
    from . import faults
    return faults.now()


@dataclass
class Claim:
    project: str
    item: str
    seat: str
    lot: str = ""
    session: str = ""
    branch: str = ""
    at: str = ""
    lease_until: str = ""
    note: str = ""
    v: int = V
    extra: dict = field(default_factory=dict)   # the fields this engine does not know, kept on a renew
    sha: str = ""                               # the claim commit the ref points at ('' before it is pushed)

    @property
    def ref(self) -> str:
        return f"{NS}/{self.project}/{self.item}"

    @property
    def unknown(self) -> list[str]:
        return sorted(self.extra)

    def payload(self) -> dict:
        own = {"v": self.v, "project": self.project, "item": self.item, "lot": self.lot, "seat": self.seat,
               "session": self.session, "branch": self.branch, "at": self.at, "lease_until": self.lease_until,
               "note": self.note}
        return {**self.extra, **own}

    def stale(self, now: datetime | None = None) -> bool:
        """Whether its lease has run out (a lease that cannot be read is stale: it can be broken)."""
        t = parse_time(self.lease_until)
        return t is None or t <= (now or _now())

    def as_dict(self, now: datetime | None = None) -> dict:
        return {**self.payload(), "ref": self.ref, "sha": self.sha, "stale": self.stale(now),
                **({"unknown": self.unknown} if self.extra else {})}

    @classmethod
    def from_payload(cls, data: dict, sha: str = "") -> Claim:
        """A claim read from its ``claim.json`` (ClaimError when it is not an object or misses project or item);
        what this engine does not know goes to ``extra``."""
        if not isinstance(data, dict) or not data.get("project") or not data.get("item"):
            raise ClaimError(f"{FILE} of {sha[:12] or 'a claim'} is not a claim (no project or item)")
        v = data.get("v")
        texts = {k: str(data.get(k) or "") for k in FIELDS if k != "v"}
        return cls(**texts, v=v if type(v) is int else V,
                   extra={k: val for k, val in data.items() if k not in FIELDS}, sha=sha)


# --- on or off ---

def mode(cfg_data: dict | None = None, seats: list | None = None) -> tuple[str, str]:
    """(``on`` or ``off``, why): config.json ``coordination.claims`` when it says one, else on from two seats
    declared on this machine (brain.seat), off with one or none."""
    from . import config, seat
    data = config.load().data if cfg_data is None else cfg_data
    coord = data.get("coordination") if isinstance(data, dict) else None
    raw = coord.get("claims") if isinstance(coord, dict) else None
    if raw in MODES:
        return raw, f"config.json coordination.claims is {raw}"
    n = len(seat.declared() if seats is None else seats)
    if n >= 2:
        return "on", f"{n} seats declared on this machine (config.json coordination.claims unset)"
    return "off", (f"{'one seat' if n == 1 else 'no seat'} declared on this machine and config.json "
                   "coordination.claims unset: nothing to coordinate")


def my_seat(env=None) -> str:
    """This session's seat as text (brain.seat.current); ClaimError (exit 2) without one: claims fail closed."""
    from . import seat
    s, why = seat.current(os.environ if env is None else env)
    if s is None:
        raise ClaimError(f"no seat for this session ({why}): a claim names its seat", 2)
    return str(s)


# --- git ---

def _env() -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    env.update(GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    return env


def git(repo: Path, *args: str, data: str | None = None, env: dict | None = None, timeout: float = GIT_TIMEOUT,
        raw: bool = False) -> subprocess.CompletedProcess:
    """git in ``repo``, never a prompt, never a console window; a timeout or a missing git is exit 2's ClaimError.
    Bytes in and out (no newline translated: Windows' text mode would write ``\\r\\n`` into mktree's input), stdout
    and stderr decoded as UTF-8 unless ``raw`` (stdout kept as bytes: cat-file's sizes count bytes)."""
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], input=None if data is None else data.encode("utf-8"),
                           capture_output=True, timeout=timeout, env={**_env(), **(env or {})},
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        r.stderr = r.stderr.decode("utf-8", "replace")
        if not raw:
            r.stdout = r.stdout.decode("utf-8", "replace")
        return r
    except subprocess.TimeoutExpired:
        raise ClaimError(f"git {args[0]} did not answer in {timeout:.0f} s (the remote unreachable?): "
                         "claims fail closed", 2) from None
    except OSError as exc:
        raise ClaimError(f"git cannot run: {exc}", 2) from None


def _ok(r: subprocess.CompletedProcess, what: str) -> str:
    if r.returncode != 0:
        why = (r.stderr or r.stdout or "").strip().splitlines()
        raise ClaimError(f"{what} failed: {why[-1] if why else f'exit {r.returncode}'}", 2)
    return r.stdout.strip()


@dataclass(frozen=True)
class Store:
    """The planning repo (its checkout) and the remote its claims live on; ``timeout``, each git call's bound, and
    ``deadline`` (time.monotonic(), 0: none), when the calls must all be done: the first prompt's claim
    (:func:`at_start`) holds a prompt."""
    repo: Path
    remote: str = "origin"
    timeout: float = GIT_TIMEOUT
    deadline: float = 0.0

    def __post_init__(self):
        if not REMOTE_RE.fullmatch(self.remote or ""):   # never a git option: it is a positional of push and fetch
            raise ClaimError(f"{self.remote!r} is not a remote's name (letters, digits, '.', '_', '-')", 2)

    def git(self, *args: str, **kw) -> subprocess.CompletedProcess:
        left = self.deadline - time.monotonic() if self.deadline else self.timeout
        return git(self.repo, *args, timeout=max(min(self.timeout, left), 0.1), **kw)

    def url(self) -> str:
        r = self.git("remote", "get-url", self.remote)
        return _ok(r, f"git remote get-url {self.remote}")

    def key(self) -> str:
        """The cache's and the held record's key of this remote: a hash of its URL."""
        return hashlib.sha256(self.url().encode("utf-8")).hexdigest()[:16]

    def mirror(self) -> str:
        return f"{MIRROR}/{re.sub(r'[^A-Za-z0-9._-]', '_', self.remote)}"


def planning_store(store_dir: Path, remote: str = "origin", root: Path | None = None,
                   timeout: float = GIT_TIMEOUT, deadline: float = 0.0) -> Store:
    """The planning repo of a graph store: the git checkout that holds it (``root``: the brain whose config.json
    says which repos are public)."""
    top = _ok(git(store_dir, "rev-parse", "--show-toplevel", timeout=timeout), "git rev-parse (the planning repo)")
    st = Store(Path(top), remote, timeout, deadline)
    _private(st, root)
    return st


def _private(st: Store, root: Path | None = None) -> None:
    """ClaimError (2) when the remote is a public repo (config.json public.repos): a claim names its seat (the
    machine's name) and its session, which never leave for a public remote."""
    from . import config, public
    slug = public.repo_slug(st.url())
    if public.is_public(slug, config.load(root)):
        raise ClaimError(f"{slug} is public: claims live on a private planning repo's remote", 2)


def _commit(st: Store, c: Claim) -> str:
    """The claim commit of ``c`` (a root commit, one file), written in the planning repo's objects: its sha."""
    blob = _ok(st.git("hash-object", "-w", "--stdin",
                   data=json.dumps(c.payload(), ensure_ascii=False, indent=1, sort_keys=False) + "\n"),
               "git hash-object")
    tree = _ok(st.git("mktree", data=f"100644 blob {blob}\t{FILE}\n"), "git mktree")
    name, mail = AUTHOR
    when = c.at or iso(_now())
    env = {"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": mail, "GIT_COMMITTER_NAME": name,
           "GIT_COMMITTER_EMAIL": mail, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": iso(_now())}
    return _ok(st.git("commit-tree", "--no-gpg-sign", tree, "-m", f"claim {c.project}/{c.item} by {c.seat}",
                   env=env), "git commit-tree")


def _push(st: Store, ref: str, new: str, expect: str) -> str:
    """The compare-and-swap: ``ref`` on the remote set to ``new`` ('' deletes it) only if it holds ``expect`` (''
    : only if it is absent). '' when done, else why the remote refused (the ref moved: held, renewed or gone).
    ClaimError (exit 2) when the push did not reach the remote or failed otherwise."""
    spec = f"{new}:{ref}" if new else f":{ref}"
    r = st.git("push", "--porcelain", f"--force-with-lease={ref}:{expect}", st.remote, spec)
    mine = _status_line(r.stdout, ref)
    if mine.startswith("=") and new and not expect:   # the very same claim commit (one second, one payload)
        return "already exists (up to date)"            # is there already: not created by this push
    if mine.startswith("!"):
        why = (mine.split("\t") + ["rejected"])[2].strip() or "rejected"
        # the server's ref transaction refusing the old value is a lost race too (two pushes at once)
        lost = re.search(r"(?i)stale info|fetch first|non-fast-forward|already exists|lock|failed to update ref", why)
        if ("remote rejected" in why or "remote failure" in why) and not lost:   # the server refused: no lost race
            raise ClaimError(f"the remote {st.remote} refused {ref} ({why}): claims fail closed", 2)
        return why
    if r.returncode == 0 and mine:
        return ""
    text = (r.stderr or r.stdout or "").strip()
    if UNREACHABLE.search(text):
        raise ClaimError(f"the remote {st.remote} is unreachable ({text.splitlines()[-1]}): claims fail closed", 2)
    raise ClaimError(f"git push {spec} failed: {text.splitlines()[-1] if text else f'exit {r.returncode}'}", 2)


def _status_line(out: str, ref: str) -> str:
    """The ``--porcelain`` line of ``ref`` (``<flag>\\t<from>:<to>\\t<summary>``), '' when the push printed none."""
    for ln in (out or "").splitlines():
        parts = ln.split("\t")
        if len(parts) >= 2 and ln[:1] in " +-*!=" and parts[1].endswith(f":{ref}"):
            return ln
    return ""


# --- reading the remote ---

def fetch(st: Store) -> None:
    """One fetch of the remote's ``refs/claims/*`` into the local mirror (pruned: a released claim goes)."""
    r = st.git("fetch", "--no-tags", "--prune", "--quiet", "--no-write-fetch-head", st.remote,
            f"+{NS}/*:{st.mirror()}/*")
    if r.returncode != 0:
        text = (r.stderr or r.stdout or "").strip()
        raise ClaimError(f"the remote {st.remote} could not be read ({text.splitlines()[-1] if text else 'git fetch'})"
                         ": claims fail closed", 2)


def local(st: Store) -> list[Claim]:
    """The claims of the local mirror, as the last fetch left it (no network)."""
    out = _ok(st.git("for-each-ref", "--format=%(objectname) %(refname)", f"{st.mirror()}/"),
              "git for-each-ref")
    rows = [ln.split(" ", 1) for ln in out.splitlines() if " " in ln]
    if not rows:
        return []
    r = st.git("cat-file", "--batch", data="".join(f"{sha}:{FILE}\n" for sha, _ in rows), raw=True)
    blobs = _batch(r.stdout if r.returncode == 0 else b"")
    claims = []
    blobs = (blobs + [None] * len(rows))[:len(rows)]   # a blob cat-file did not print reads as unreadable
    for (sha, refname), blob in zip(rows, blobs, strict=True):
        project, _, item = refname[len(st.mirror()) + 1:].partition("/")
        try:
            c = Claim.from_payload(json.loads(blob) if blob else None, sha)
        except (ValueError, ClaimError):
            c = Claim(project, item, seat="", note=f"unreadable {FILE}", sha=sha)
        if (c.project, c.item) != (project, item):   # the ref is the claim: every write goes to its name
            c.extra.setdefault("payload_names", f"{c.project}/{c.item}")
            c.project, c.item = project, item
        claims.append(c)
    return sorted(claims, key=lambda c: (c.project, c.item))


def _batch(out: bytes) -> list[str | None]:
    """The contents ``git cat-file --batch`` printed, in order, decoded (None for a missing object)."""
    res: list[str | None] = []
    rest = out
    while rest:
        head, nl, rest = rest.partition(b"\n")
        if not nl:
            break
        parts = head.split()
        if len(parts) == 3 and parts[2].isdigit():
            size = int(parts[2])
            res.append(rest[:size].decode("utf-8", "replace"))
            rest = rest[size + 1:]
        else:
            res.append(None)
    return res


def read(st: Store) -> list[Claim]:
    fetch(st)
    return local(st)


def _find(claims: list[Claim], project: str, item: str) -> Claim | None:
    return next((c for c in claims if c.project == project and c.item == item), None)


# --- the cache (derived) ---

def _cache_file(key: str) -> Path:
    from . import paths
    return paths.brain_home() / "cache" / "claims" / f"{key}.json"


def listing(st: Store, fresh: bool = False, now: datetime | None = None) -> tuple[list[Claim], str]:
    """(the remote's claims, when they were read): from the cache when it is younger than :data:`CACHE_S` (and
    ``fresh`` is false), else read now and cached."""
    now = now or _now()
    key = st.key()
    f = _cache_file(key)
    if not fresh:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            at = parse_time(data.get("at"))
            if at and timedelta(0) <= now - at < timedelta(seconds=CACHE_S):
                rows = [dict(p) for p in data.get("claims", [])]
                return [Claim.from_payload(p, str(p.pop("sha", "") or "")) for p in rows], data["at"]
        except (OSError, ValueError, KeyError, ClaimError, AttributeError, TypeError):
            pass
    claims = read(st)
    _cache_write(key, claims, now)
    return claims, iso(now)


def _cache_write(key: str, claims: list[Claim], now: datetime) -> None:
    from . import stateio
    try:
        f = _cache_file(key)
        f.parent.mkdir(parents=True, exist_ok=True)
        rows = [{**c.payload(), "sha": c.sha} for c in claims]
        stateio.write_atomic(f, json.dumps({"at": iso(now), "claims": rows}, ensure_ascii=False))
    except OSError:
        pass   # a cache: the next read reads the remote again


def _cache_clear(st: Store) -> None:
    try:
        _cache_file(st.key()).unlink(missing_ok=True)
    except (OSError, ClaimError):
        pass


# --- what this machine holds (truth-local, for the hooks) ---

def held_file() -> Path:
    from . import paths
    return paths.brain_home() / "claims" / "held.json"


def _held_edit(change) -> object:
    """``change(rows)`` on the held record (a dict keyed ``<remote key> <ref>``) under its lock; its result."""
    from . import filelock, stateio
    f = held_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    lock = filelock.Lock("claims-held", 30, what="brain claim (the held record)")
    lock.acquire(wait=10)
    try:
        st = stateio.load(f, known=HELD_V)
        rows = dict(st.data.get("claims") or {})
        out = change(rows)
        stateio.save(st, {"claims": rows})   # StateError for a newer brain's record: said by the caller
        return out
    finally:
        lock.release()


def held() -> dict:
    """The claims this machine took and has not released, as its record says (read only, no lock)."""
    from . import stateio
    st = stateio.load(held_file(), known=HELD_V, aside=False)
    rows = st.data.get("claims")
    return dict(rows) if isinstance(rows, dict) else {}


def _note_held(st: Store, claims: list[Claim], lease: timedelta = LEASE) -> None:
    if not claims:
        return
    key = st.key()

    def put(rows):
        for c in claims:
            rows[f"{key} {c.ref}"] = {"repo": st.repo.as_posix(), "remote": st.remote, "project": c.project,
                                      "item": c.item, "seat": c.seat, "session": c.session, "sha": c.sha,
                                      "lease_until": c.lease_until, "lease_s": int(lease.total_seconds())}
    _safe(lambda: _held_edit(put))


def _lease_of(row: dict) -> timedelta:
    """The lease a held claim was taken with (its ``lease_s``), else the default."""
    s = row.get("lease_s")
    return timedelta(seconds=s) if type(s) is int and s > 0 else LEASE


def _drop_held(st: Store, refs: list[str]) -> None:
    key = st.key()

    def drop(rows):
        for ref in refs:
            rows.pop(f"{key} {ref}", None)
    _safe(lambda: _held_edit(drop))


def _safe(fn) -> None:
    """The held record is the hooks' help: a failure to write it never fails the claim (said on stderr)."""
    try:
        fn()
    except Exception as exc:  # noqa: BLE001 - the remote holds the truth; the record only spares the hook a fetch
        print(f"brain claim: warning: the held record ({held_file().as_posix()}) was not written: {exc}",
              file=sys.stderr)


# --- the operations ---

def take(st: Store, project: str, items: list[str], *, seat: str, lot: str = "", session: str = "",
         branch: str = "", note: str = "", lease: timedelta = LEASE, now: datetime | None = None) -> list[Claim]:
    """Claim each of ``items`` (create-only). All or none: when one is held by another seat or another session of
    this seat (two sessions of one account on one machine are two workers), those this call created are released
    and ClaimError (1) names the holder. An item this very session (its seat and a known session id) already holds
    is renewed, and kept whatever happens to the others."""
    now = now or _now()
    project = check_name("project", project)
    items = [check_name("item", i) for i in dict.fromkeys(items)]
    note = " ".join(str(note or "").split())[:NOTE_MAX]
    from . import secretscan
    if secretscan.find(note):
        raise ClaimError(f"the note holds what looks like a secret ({', '.join(secretscan.find(note))}): not sent")
    if lease <= timedelta(0):
        raise ClaimError("a lease is longer than zero")
    created: list[Claim] = []
    renewed: list[Claim] = []
    try:
        for item in items:
            c, new = _take_one(st, project, item, seat=seat, lot=lot, session=session, branch=branch, note=note,
                               lease=lease, now=now)
            (created if new else renewed).append(c)
    except ClaimError as exc:   # all or none: what this call created goes back, whatever failed
        _undo(st, created)
        if created and exc.code == 1:
            raise ClaimError(f"{exc} (released: {', '.join(c.item for c in created)})") from None
        raise
    finally:
        _cache_clear(st)
    _note_held(st, created, lease)
    return created + renewed


def _take_one(st: Store, project: str, item: str, *, seat: str, lot: str, session: str, branch: str, note: str,
              lease: timedelta, now: datetime) -> tuple[Claim, bool]:
    """(the claim, whether this call created it): one item created, or renewed when this very session holds it;
    ClaimError names its holder (1), or fails closed (2) when the push was refused and no holder can be read."""
    c = Claim(project, item, seat, lot=lot, session=session, branch=branch, at=iso(now),
              lease_until=iso(now + lease), note=note)
    c.sha = _commit(st, c)
    why = _push(st, c.ref, c.sha, "")
    if not why:
        return c, True
    holder = _find(read(st), project, item)   # a read that fails is exit 2: fail closed
    if holder is None:
        raise ClaimError(f"the remote {st.remote} refused {c.ref} ({why}) and holds no claim of it: claims fail "
                         "closed", 2)
    if session and holder.seat == seat and holder.session == session:   # this session's already
        return renew(st, project, [item], seat=seat, lease=lease, now=now)[0], False
    raise ClaimError(f"{project}/{item} is claimed by {_who(holder, now)}: nothing claimed")


def _who(c: Claim | None, now: datetime) -> str:
    if c is None:
        return "another seat (it could not be read)"
    stale = " (stale: brain claim --break takes it down)" if c.stale(now) else ""
    return f"{c.seat or 'an unknown seat'}" + (f", lot {c.lot}" if c.lot else "") + \
        f", until {c.lease_until or '?'}{stale}"


def _undo(st: Store, taken: list[Claim]) -> None:
    """Release what a failed multi-item claim created (each from the sha it pushed); what cannot be released is
    said."""
    for c in taken:
        try:
            why = _push(st, c.ref, "", c.sha)
        except ClaimError as exc:
            why = str(exc)
        if why:
            print(f"brain claim: warning: {c.ref} was not released ({why}): its lease ends at {c.lease_until}",
                  file=sys.stderr)
    _cache_clear(st)


def _mine(st: Store, project: str, items: list[str] | None, seat: str, session: str = "") -> list[Claim]:
    """The remote's claims of ``project`` that ``items`` name, each this seat's (a coordinator of the seat may
    release a lot's claims by name); with ``items`` None, this session's own claims (the seat and a known session
    id: two sessions of one seat are two workers, one never takes the other's down unnamed). ClaimError (1) for one
    held by another seat or absent, or for no ITEM and no session id."""
    if items is None and not session:
        raise ClaimError("no session id here (CLAUDE_CODE_SESSION_ID): name the items")
    claims = [c for c in read(st) if c.project == project]
    if items is None:
        return [c for c in claims if c.seat == seat and c.session == session]
    out = []
    for item in items:
        c = _find(claims, project, check_name("item", item))
        if c is None:
            raise ClaimError(f"{project}/{item} is not claimed")
        if c.seat != seat:
            raise ClaimError(f"{project}/{item} is claimed by {c.seat or 'an unknown seat'}, not by {seat}: "
                             "brain claim --break, once its lease has run out")
        out.append(c)
    return out


def _held_lease(st: Store, ref: str) -> timedelta:
    """The lease this machine took ``ref`` with (its held row), else the default."""
    row = held().get(f"{st.key()} {ref}")
    return _lease_of(row) if isinstance(row, dict) else LEASE


def renew(st: Store, project: str, items: list[str] | None, *, seat: str, lease: timedelta | None = None,
          now: datetime | None = None, session: str = "", expect: dict | None = None) -> list[Claim]:
    """Push the lease of this seat's claims forward (this session's own when ``items`` is None), each moved from the
    sha it holds, its session kept; the lease each was taken with unless ``lease`` says another. ``expect`` ({ref:
    sha}) renews only a claim still at that sha (the hook's)."""
    now = now or _now()
    if lease is not None and lease <= timedelta(0):
        raise ClaimError("a lease is longer than zero")
    out = []
    try:
        for old in _mine(st, check_name("project", project), items, seat, session):
            if expect is not None and expect.get(old.ref) not in (None, old.sha):
                continue
            if old.v > V:   # its fields may mean something else: never rewritten by this engine
                raise ClaimError(f"{old.ref} is claim/v{old.v}, written by a newer engine: brain update", 2)
            span = lease or _held_lease(st, old.ref)
            new = Claim(old.project, old.item, old.seat, lot=old.lot, session=old.session, branch=old.branch,
                        at=old.at, lease_until=iso(now + span), note=old.note, v=old.v, extra=dict(old.extra))
            new.sha = _commit(st, new)
            why = _push(st, new.ref, new.sha, old.sha)
            if why:
                _moved(st, old, why, "renewed")
            out.append(new)
            _note_held(st, [new], span)   # as it lands: a later item's failure leaves it recorded at its new sha
    finally:
        _cache_clear(st)
    return out


def _moved(st: Store, old: Claim, why: str, doing: str) -> None:
    """ClaimError for a refused move of ``old``: 1 when the ref moved (another write won), 2 when it still holds the
    sha this push started from (the remote refused it: fail closed)."""
    now = _find(read(st), old.project, old.item)
    if now is not None and now.sha == old.sha:
        raise ClaimError(f"the remote {st.remote} refused {old.ref} ({why}): claims fail closed", 2)
    raise ClaimError(f"{old.ref} moved while it was {doing} ({why}): brain claims shows who holds it")



def release(st: Store, project: str, items: list[str] | None, *, seat: str, session: str = "") -> list[Claim]:
    """Delete this seat's claims that ``items`` name (this session's own when None), each from its sha."""
    out = []
    for c in _mine(st, check_name("project", project), items, seat, session):
        why = _push(st, c.ref, "", c.sha)
        if why:
            _moved(st, c, why, "released")
        out.append(c)
    _cache_clear(st)
    _drop_held(st, [c.ref for c in out])
    return out


def break_(st: Store, project: str, items: list[str], *, now: datetime | None = None) -> list[Claim]:
    """Delete claims whose lease has run out (any seat's), each from its sha; ClaimError (1) for one still live."""
    now = now or _now()
    project = check_name("project", project)
    claims = [c for c in read(st) if c.project == project]
    out = []
    for item in items:
        c = _find(claims, project, check_name("item", item))
        if c is None:
            raise ClaimError(f"{project}/{item} is not claimed")
        if c.v > V and parse_time(c.lease_until) is None:   # a newer lease this engine cannot read: not stale
            raise ClaimError(f"{c.ref} is claim/v{c.v}, written by a newer engine: brain update", 2)
        if not c.stale(now):
            raise ClaimError(f"{project}/{item} is held by {_who(c, now)}: its lease has not run out")
        why = _push(st, c.ref, "", c.sha)
        if why:
            _moved(st, c, why, "broken")
        out.append(c)
    _cache_clear(st)
    _drop_held(st, [c.ref for c in out])
    return out


# --- the release on merge (wi-brain-claims-release-on-merge) ---

CLOSED = ("done", "dropped")   # an item in one of these statuses on main is finished: its claim has no more use


def on_merge(st: Store, project: str, *, merged_at: str, closed, where: str, items: list[str] | None = None,
             write: bool = True) -> tuple[list[Claim], list[tuple[Claim, str]]]:
    """(released, kept with why): the claims of ``project`` (those ``items`` name, else all of them), **any seat's**,
    whose item ``closed`` (the ids given, the set of those closed at ``where``: the merged main) says is closed,
    each deleted from the sha it holds; the merge that closed the item is the proof, so the lease does not matter.
    Kept, with why: an item still open there (the PR merged was not the one that closes it), a claim taken after the
    merge (``at`` later than ``merged_at``: another piece of work), one whose time cannot be read, one written by a
    newer engine, one that moved meanwhile (renewed claims are tried once more from their new sha). ``write`` false
    lists what would go (the plan). ClaimError (2) when the remote or the graph at ``where`` cannot be read."""
    project = check_name("project", project)
    merged = parse_time(merged_at)
    if merged is None:
        raise ClaimError(f"the merge's time {merged_at!r} cannot be read: no claim released", 2)
    names = None if items is None else set(items)
    picked = [c for c in read(st) if c.project == project and (names is None or c.item in names)]
    if not picked:
        return [], []
    finished = closed(sorted({c.item for c in picked}))
    done: list[Claim] = []
    kept: list[tuple[Claim, str]] = []
    for c in picked:
        why = _keep(c, merged, finished, where) or (_delete(st, c) if write else "")
        if why:
            kept.append((c, why))
        else:
            done.append(c)
    if write and done:
        _cache_clear(st)
        _drop_held(st, [c.ref for c in done])
    return done, kept


def _keep(c: Claim, merged: datetime, finished: set[str], where: str) -> str:
    """Why the merge does not release ``c`` ('' when it does)."""
    if c.v > V:
        return f"claim/v{c.v}, written by a newer engine: brain update"
    if c.item not in finished:
        return f"its item is not closed {where}: released once the PR that closes it merges"
    at = parse_time(c.at)
    if at is None:
        return f"its time {c.at or '(none)'} cannot be read: not known to be before the merge"
    return f"taken {c.at}, after the merge ({iso(merged)}): another piece of work" if at > merged else ""


def _delete(st: Store, c: Claim) -> str:
    """``c`` deleted from the sha it holds: '' when done, else why not. A claim renewed meanwhile (the same ``at``, a
    new sha: its seat's Stop hook) is deleted from its new sha, once; one that moved otherwise is kept."""
    why = _push_why(st, c.ref, c.sha)
    if why:
        try:
            now = _find(read(st), c.project, c.item)
        except ClaimError:
            now = None
        if now is not None and now.sha != c.sha and now.at == c.at and now.seat == c.seat and now.v <= V:
            why = _push_why(st, c.ref, now.sha)
    return f"not released ({why})" if why else ""


def _push_why(st: Store, ref: str, sha: str) -> str:
    try:
        return _push(st, ref, "", sha)
    except ClaimError as exc:
        return str(exc)


def closed_at(repo: Path, ref: str, store: Path, ids: list[str]) -> set[str]:
    """Those of ``ids`` whose node is closed (:data:`CLOSED`) in the graph store ``store`` as the commit ``ref`` of
    ``repo`` holds it (its ``nodes/*.yaml``, as the engine's graph reads them, with git and no checkout). ClaimError (2)
    when git cannot read it."""
    rel = Path(os.path.relpath(Path(store).resolve(), Path(repo).resolve())).as_posix()
    if rel.startswith(".."):
        raise ClaimError(f"the store {Path(store).as_posix()} is not in {Path(repo).as_posix()}", 2)
    prefix = "nodes/" if rel == "." else f"{rel}/nodes/"
    out = _ok(git(repo, "ls-tree", "-z", "--name-only", ref, "--", prefix), f"git ls-tree {ref}")
    files = [f for f in out.split("\0") if f.endswith(".yaml") and "/" not in f[len(prefix):]]
    if not files:
        return set()
    r = git(repo, "cat-file", "--batch", data="".join(f"{ref}:{f}\n" for f in files), raw=True)
    if r.returncode != 0:
        raise ClaimError(f"git cat-file could not read the graph at {ref}", 2)
    import yaml

    from . import graph
    wanted, status = set(ids), {}
    for text in _batch(r.stdout):
        try:
            rows = graph.load_yaml(text) if text else None
        except yaml.YAMLError:
            continue
        for n in rows if isinstance(rows, list) else []:
            if isinstance(n, dict) and n.get("id") in wanted:
                status[n["id"]] = n.get("status")
    return {i for i, s in status.items() if s in CLOSED}


def default_ref(repo: Path, remote: str = "origin") -> str:
    """The remote's default branch as last fetched (``origin/HEAD``, else ``origin/main``, else ``origin/master``);
    ClaimError (2) when none is known."""
    r = git(repo, "rev-parse", "--abbrev-ref", f"refs/remotes/{remote}/HEAD")
    name = r.stdout.strip() if r.returncode == 0 else ""
    if name and name != f"refs/remotes/{remote}/HEAD":
        return name
    for b in ("main", "master"):
        if git(repo, "rev-parse", "--verify", "--quiet", f"refs/remotes/{remote}/{b}").returncode == 0:
            return f"{remote}/{b}"
    raise ClaimError(f"no default branch of {remote} is known here (git fetch {remote})", 2)


def release_merged(top: Path, merged_at: str, commit: str) -> list[str]:
    """The merger's step after a merge (brain.ship.default_release): in the repo of ``top``, when it holds a
    registered project's graph store (its planning repo, where its claims live), the claims of that project whose
    item the merge ``commit`` closed (closed in its graph, open in its first parent's; any seat's, taken before the
    merge) released: an item closed long before keeps a claim taken since (its reopening). The lines to say;
    nothing when claims are off or the repo holds no store; never raises. A merge that closes no item (an engine PR,
    a coordinator's batch, an early PR of a lot) releases nothing."""
    from . import config, paths, projects
    try:
        if not commit or mode(config.load().data)[0] == "off":
            return []
        main = paths.main_checkout(top)
        if main is None:
            return []
        out = []
        for p in projects.load().values():
            store = next((s for s in projects.stores_of(p) if s.is_dir() and paths.main_checkout(s) == main), None)
            if store is not None:
                out += release_on_merge(store, p.name, merged_at=merged_at, at_ref=commit, since=f"{commit}^1")
        return out
    except Exception as exc:  # noqa: BLE001 - the merge stands: the claim's lease ends it otherwise
        return [f"claim: not released ({type(exc).__name__}: {exc}): its lease runs out, or brain claim <item> "
                "--break takes it down then"]


def release_on_merge(store_dir: Path, project: str, *, merged_at: str, at_ref: str = "", since: str = "",
                     items: list[str] | None = None, write: bool = True, root: Path | None = None,
                     cfg_data: dict | None = None) -> list[str]:
    """The closing paths' step (``brain close --write``, the merger after ``gh pr merge``): :func:`on_merge` on the
    planning repo of ``store_dir`` (its remote ``origin``, where ``brain claim`` takes them by default), an item
    closed as the commit ``at_ref`` holds the graph (default: origin's default branch as last fetched) and, with
    ``since`` (the merge's first parent), open there: closed by that merge; said in lines
    (``claim: ...``). Nothing at all when claims are off, when the store is in no git checkout or its remote is public
    (no claim can live there); never raises: a remote or a graph that cannot be read is one line, the caller's other
    steps go on."""
    from . import config
    try:
        on, _why = mode(config.load(root).data if cfg_data is None else cfg_data)
        if on == "off":
            return []
        r = git(Path(store_dir), "rev-parse", "--show-toplevel")
        if r.returncode != 0 or not r.stdout.strip():
            return []
        st = Store(Path(r.stdout.strip()))
        try:
            _private(st, root)
        except ClaimError:
            return []
        ref = at_ref or default_ref(st.repo)
        where = f"by the merge {ref[:8]}" if since else f"on {ref[:8] if at_ref else ref}"

        def closed(ids):   # with ``since``: closed at ``ref`` and open before it, so closed by that merge
            now = closed_at(st.repo, ref, Path(store_dir), ids)
            return now - closed_at(st.repo, since, Path(store_dir), sorted(now)) if since and now else now
        done, kept = on_merge(st, project, merged_at=merged_at, items=items, write=write, where=where, closed=closed)
    except Exception as exc:  # noqa: BLE001 - an optional step: the close and the merge stand without it
        why = str(exc) if isinstance(exc, ClaimError) else f"{type(exc).__name__}: {exc}"
        item = items[0] if items and len(items) == 1 else "<item>"
        return [f"claim: not released ({why}): its lease runs out, or brain claim {item} --break takes it down then"]
    verb = "released" if write else "to release"
    out = [f"claim: {verb} {c.project}/{c.item} ({c.seat or 'an unknown seat'}"
           + (f", lot {c.lot}" if c.lot else "") + ")" for c in done]
    out += [f"claim: kept {c.project}/{c.item} ({c.seat or 'an unknown seat'}): {why}" for c, why in kept]
    return out


# --- the claim taken by the work's start (wi-brain-no-double-work) ---

START_BUDGET = 6.5   # seconds, all the git calls of the first prompt's claim: it holds the prompt (midsession.sh's 10 s)
START_NOTE = "taken at the session's first prompt"
START_ITEM = re.compile(r"wi-[a-z0-9]+(?:-[a-z0-9]+)*")


def task_of(prompt: str) -> str:
    """The work item a session's first prompt gives it: brain.usage.task_item's id (the first id of the first
    paragraph of the task proper, the background of a side session skipped), a ``wi-`` one only; '' for none, or
    when the words before it ask for a coordinator (brain.succession.ROOT_WORDS: a coordinator names the items it
    hands out, it builds none)."""
    from . import succession, usage
    item = usage.task_item(prompt)
    if not START_ITEM.fullmatch(item):
        return ""
    text = str(prompt or "")
    if usage._SIDE in text and "\nTask:" in text:
        text = text.split("\nTask:", 1)[1]
    return "" if succession.ROOT_WORDS.search(text[:max(text.find(item), 0)]) else item


def _node(store: Path, item: str) -> dict | None:
    """The node ``item`` of the graph store ``store``: its own file (``nodes/<item>.yaml``) when there is one, else
    the store's index (brain.graph.node_index); None when the store holds no such node."""
    from . import graph
    f = Path(store) / "nodes" / f"{item}.yaml"
    if f.is_file():
        rows = graph.load_yaml_file(f)
        hit = next((n for n in rows if isinstance(n, dict) and n.get("id") == item), None) \
            if isinstance(rows, list) else None
        if hit is not None:
            return hit
    got = graph.node_index(Path(store)).get(item)
    return got[1] if isinstance(got, tuple) and isinstance(got[1], dict) else None


def at_start(payload: dict, env=None, cfg_data: dict | None = None) -> str:
    """The claim a session takes at its first prompt (UserPromptSubmit, brain.midsession; the second layer of
    wi-brain-no-double-work): the item its task names (:func:`task_of`), when claims are on (:func:`mode`), the item
    is open in the graph of the project of the session's folder (brain.standards.project_of_repo: the registered
    project at its root or the one that lists the repo, else the folder's own, as ``brain claim`` reads it) and the
    prompt is the session's first (its transcript holds no turn yet,
    brain.succession.first_prompt). Taken as ``brain claim ITEM`` takes it, for this seat and this session (the
    payload's ``session_id``), its git calls bounded by :data:`START_BUDGET` in all; renewed by the Stop hook, released by
    ``brain claim --release`` or the merge that closes the item. The line said to the session ('' when nothing was
    tried): claimed, held by another worker (do not build it), or not taken (claim it by hand). Never raises."""
    from . import config, paths, projects, resume, standards, succession
    try:
        sid, cwd = str(payload.get("session_id") or ""), str(payload.get("cwd") or "")
        prompt = str(payload.get("prompt") or "")
        if "wi-" not in prompt or not cwd or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", sid):
            return ""
        if mode(config.load().data if cfg_data is None else cfg_data)[0] == "off":
            return ""
        item = task_of(prompt)
        if not item:
            return ""
        transcript = paths.find_transcript(sid)
        if transcript is None or not succession.first_prompt(transcript):
            return ""
        p = standards.project_of_repo(Path(cwd)) or resume.project_for(Path(cwd))   # as brain claim reads it there
        store, node = next(((s, n) for s in projects.stores_of(p) if s.is_dir()
                            for n in [_node(s, item)] if n is not None), (None, None))
        if store is None or node.get("type", "WorkItem") != "WorkItem" or node.get("status") in CLOSED:
            return ""
    except Exception as exc:  # noqa: BLE001 - a prompt is never held up by its claim
        _log(f"at start: {type(exc).__name__}: {exc}")
        return ""
    seat = ""
    try:
        seat = my_seat(env)
        end = time.monotonic() + START_BUDGET
        st = planning_store(store, "origin", timeout=START_BUDGET, deadline=end)
        r = git(Path(cwd), "rev-parse", "--abbrev-ref", "HEAD", timeout=max(end - time.monotonic(), 0.1))
        branch = r.stdout.strip() if r.returncode == 0 and r.stdout.strip() != "HEAD" else ""
        c, = take(st, p.name, [item], seat=seat, session=sid, branch=branch, note=START_NOTE)
    except ClaimError as exc:
        if exc.code == 1:
            return held_line(p.name, item, str(exc), seat)
        return (f"Brain: the claim of {p.name}/{item}, this session's task, was not taken ({exc}). Claims are on: "
                f"take it before building it, `brain claim {item} --lot <lot>`, or ask who started this session.")
    except Exception as exc:  # noqa: BLE001 - never a crash of the prompt: said
        return (f"Brain: the claim of {p.name}/{item}, this session's task, was not taken ({type(exc).__name__}: "
                f"{exc}). Claims are on: take it before building it, `brain claim {item} --lot <lot>`.")
    return (f"Brain: claimed {c.project}/{item} for this session (its task's item; claims are on), until "
            f"{c.lease_until}, renewed while it works; `brain claim {item} --lot <lot>` adds the lot, `brain claim "
            f"{item} --release` lets it go, the merge that closes it releases it.")


def held_line(project: str, item: str, why: str, seat: str = "") -> str:
    """What a session whose task's item another worker holds is told: not to build it, and how the holder is found."""
    same = f" If the holder is a session of this seat (`{seat}`) this one takes over from, `brain claim {item} " \
           f"--release` releases it (a seat's session may release its claims by name), then `brain claim {item}`." \
        if seat and seat in why else ""
    return (f"Brain: {project}/{item}, this session's task, is held by another worker ({why}). Do not build it: two "
            f"machines on one item lose a lot. Tell whoever started this session; `brain claims` names the holder, "
            f"and `brain claim {item} --break` takes down a claim whose lease has run out.{same}")


# --- the Stop hook's renewal ---

def _rows(session: str) -> list[dict]:
    """The held record's rows of ``session`` (each with its ``key``)."""
    if not session:
        return []
    return [{**row, "key": key} for key, row in held().items()
            if isinstance(row, dict) and row.get("session") == session]


def due(session: str, now: datetime | None = None) -> list[dict]:
    """The held claims of ``session`` past half their own lease (and not asked to renew in :data:`RENEW_GAP`): read
    from the local record alone, no network."""
    now = now or _now()
    out = []
    for row in _rows(session):
        until, asked = parse_time(row.get("lease_until")), parse_time(row.get("renew_asked"))
        if until is None or until - now > _lease_of(row) / 2 or (asked and now - asked < RENEW_GAP):
            continue
        out.append(row)
    return out


def hook(session: str, spawn=None) -> int:
    """The Stop hook's part (brain.capture.stop): when a held claim of ``session`` is due, mark it asked and start
    :func:`hook_main` detached for it. How many were due; never raises."""
    try:
        rows = due(session)
        if not rows:
            return 0
        now = iso(_now())

        def mark(all_rows):
            for r in rows:
                if r["key"] in all_rows:
                    all_rows[r["key"]]["renew_asked"] = now
        _held_edit(mark)
        (spawn or _spawn)(job_argv(session))
        return len(rows)
    except Exception:  # noqa: BLE001 - a hook never fails the turn
        return 0


def job_argv(session: str) -> list[str]:
    package_parent = str(Path(__file__).resolve().parents[1])
    code = (f"import sys; sys.path.insert(0, {package_parent!r}); from brain.claims import hook_main; "
            f"sys.exit(hook_main({session!r}))")
    return [sys.executable, "-I", "-c", code]


def _spawn(argv: list[str]) -> None:
    from . import memory
    memory._spawn(argv)


def hook_main(session: str) -> int:
    """The detached renewal: each due claim of ``session`` renewed on its remote if it is still at the sha this
    machine pushed; one that moved or went is dropped from the record. Errors go to the ledger's errors.log."""
    code = 0
    for row in [r for r in _rows(session) if r.get("renew_asked")]:   # those the hook marked (a renew unmarks)
        st = None
        try:
            st = Store(Path(row["repo"]), row.get("remote") or "origin")
            got = renew(st, row["project"], [row["item"]], seat=row["seat"], lease=_lease_of(row),
                        expect={f"{NS}/{row['project']}/{row['item']}": row["sha"]})
            if not got:
                _drop_held(st, [f"{NS}/{row['project']}/{row['item']}"])
        except ClaimError as exc:
            code = 1
            _log(f"renew {row.get('project')}/{row.get('item')}: {exc}")
            if exc.code == 1:   # gone or another seat's: no longer this machine's
                _drop_held(st, [f"{NS}/{row['project']}/{row['item']}"])
    return code


def _log(text: str) -> None:
    from . import paths
    try:
        f = paths.ledger_dir() / "errors.log"
        f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("a", encoding="utf-8") as fh:
            fh.write(f"{iso(_now())} claims {text}\n")
    except OSError:
        pass

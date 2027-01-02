"""The engine's dependencies locked by hash (wi-brain-dependency-lock, threat T27): a compromised release of a
dependency or of a CI action must not run with the owner's rights.

**The lock.** ``packages/brain/locks/<group>.txt``, pip requirement files where every package is pinned
(``name==version``) with the sha256 of each of its files, written by ``uv pip compile --universal --generate-hashes``
(one file for every platform and Python 3.10+, by markers) and installed by ``pip install --require-hashes``: pip
refuses a file whose hash is not in the lock, and a package the lock does not name. The groups:

- ``base``: the engine's dependencies (both distributions' ``dependencies``, the engine's own distributions aside)
  and their build backend (``build-system.requires``: the engine is built with ``--no-build-isolation``, so pip
  fetches no unhashed setuptools);
- one per extra of ``packages/brain/pyproject.toml`` (``tui``, ``terminal``, ``lint``, ``meaning``): ``base`` and that extra;
- ``ci``: what the CI installs, ``base``, the ``tui``, ``terminal``, ``meaning`` and ``test`` extras,
  research-graph's ``test`` extra and the CI's
  tools (:data:`CI_TOOLS`).

Each ``<group>.in`` beside it is the group's input, generated from the pyproject files with ``locks/bounds.txt`` (the
reviewed upper bounds, Textual's major) as constraints; every group is compiled against ``ci.txt`` so a package has one
version everywhere. ``installer/deps_lock.py --refresh`` writes them all (it needs uv); ``--check`` (stdlib, the CI's
``supply-chain`` job and ``tests/test_depslock.py``) refuses a lock that drifted from the pyproject files.

**The install** (:func:`steps`): each wanted group's lock with ``--require-hashes``, then the engine's two
distributions from git at the tag with ``--no-deps --no-build-isolation`` (a VCS requirement cannot carry a hash: the
tag's signature answers for it, T26), then ``pip check``. The lock is read at the tag being installed (:func:`fetch`,
the raw file at that ref). A tag before :data:`LOCKED_SINCE` carries none: it is installed as before, said unlocked;
from that version on a tag without its lock is refused.

**The CI** (:func:`check_workflows`): every ``uses:`` names an action by a full commit sha with its tag in a comment
(``actions/checkout@<40 hex> # v4.3.0``) or a local path, and every ``pip install`` installs a lock with
``--require-hashes`` or this checkout's own distributions with ``--no-deps``.

Stdlib only, no import of the brain package: ``installer/deps_lock.py`` loads this file alone, before anything is
installed.
"""

from __future__ import annotations

import posixpath
import re
import shlex
from pathlib import Path

LOCKS = "packages/brain/locks"          # from the repo's root
WORKFLOWS = ".github/workflows"
ENGINE_DISTS = ("brain", "research-graph")
CI_TOOLS = ("ruff",)                    # installed by the CI beyond the extras
OWN_PATHS = (".", "packages/brain")     # this checkout's distributions, the only --no-deps targets a workflow names
GROUPS = ("base", "tui", "terminal", "lint", "meaning", "ci")
LOCKED_SINCE = (0, 9, 0)                # the first release whose tag carries its lock
RAW = "https://raw.githubusercontent.com/{repo}/{ref}/" + LOCKS + "/{group}.txt"
TIMEOUT_S = 10

_NAME = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)")
_PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;]+)\s*(?:;\s*(.+))?$")
_HASH = re.compile(r"--hash=sha256:([0-9a-f]{64})$")
_SHA = re.compile(r"^[0-9a-f]{40}$")
_USES = re.compile(r"^\s*(?:-\s+)?uses:\s*(['\"]?)([^\s'\"#]+)\1\s*(?:#\s*(\S.*))?$")


def norm(name: str) -> str:
    """A distribution name as PEP 503 compares it."""
    return re.sub(r"[-_.]+", "-", name).lower()


def version_of(tag: str) -> tuple[int, ...] | None:
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", tag or "")
    return tuple(int(x) for x in m.groups()) if m else None


def required(tag: str) -> bool:
    """True when a release at ``tag`` must carry its lock (from :data:`LOCKED_SINCE` on); a ref that is not a release
    tag (a branch, a commit) is installed with its lock when it has one."""
    v = version_of(tag)
    return bool(v and v >= LOCKED_SINCE)


# --- the inputs, from the pyproject files ---

def _toml(path: Path) -> dict:
    try:
        import tomllib
    except ImportError:   # Python 3.10: tomli, a dependency of the engine there
        import tomli as tomllib
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _own(req: str) -> bool:
    m = _NAME.match(req.strip())
    return bool(m) and norm(m.group(1)) in ENGINE_DISTS


def inputs(root: Path) -> dict[str, list[str]]:
    """Each group's requirements, from the two pyproject files: {group: [requirement, ...]} (sorted, no duplicate,
    the engine's own distributions left out)."""
    graph, brain = _toml(root / "pyproject.toml"), _toml(root / "packages/brain/pyproject.toml")
    base = [*graph["build-system"]["requires"], *brain["build-system"]["requires"],
            *graph["project"].get("dependencies", []), *brain["project"].get("dependencies", [])]
    extras = brain["project"].get("optional-dependencies", {})
    out = {"base": base}
    for extra, reqs in extras.items():
        if extra != "test":
            out[extra] = [*base, *reqs]
    out["ci"] = [*base, *extras.get("tui", []), *extras.get("terminal", []), *extras.get("meaning", []),
                 *extras.get("test", []),
                 *graph["project"].get("optional-dependencies", {}).get("test", []), *CI_TOOLS]
    return {g: sorted({r.strip() for r in reqs if not _own(r)}, key=lambda r: (norm(_NAME.match(r).group(1)), r))
            for g, reqs in out.items()}


def render_in(group: str, reqs: list[str]) -> str:
    """A group's ``.in`` file, as --refresh writes it."""
    head = [f"# The {group} group's input (brain.depslock.inputs), generated from pyproject.toml and",
            "# packages/brain/pyproject.toml by installer/deps_lock.py --refresh: never edited by hand."]
    return "\n".join([*head, *reqs]) + "\n"


# --- a lock file ---

def _logical(text: str) -> list[str]:
    """The lock's requirement lines, each joined across its continuations (``\\``), comments left out."""
    joined = []
    for raw in text.splitlines():
        line = "" if raw.lstrip().startswith("#") else raw.split(" #", 1)[0].rstrip()
        if joined and joined[-1].endswith("\\"):
            joined[-1] = joined[-1][:-1].rstrip() + " " + line.strip()
        elif line.strip():
            joined.append(line.strip())
    return [j.rstrip("\\").strip() for j in joined if j.rstrip("\\").strip()]


def _entry(line: str) -> tuple[dict | None, str]:
    """One requirement line read: (its entry, '') or (None, what is wrong with it)."""
    parts = line.split(" --hash=")
    head, hashes = parts[0].strip(), ["--hash=" + h.strip() for h in parts[1:]]
    if head.startswith("-"):
        return None, f"an option in the lock: {head.split()[0]} (the index and the sources are pip's own)"
    m = _PIN.match(head)
    if not m or "://" in head or " @ " in head:
        return None, f"not pinned by ==: {head}"
    good = [_HASH.search(h).group(1) for h in hashes if _HASH.search(h)]
    if not good or len(good) != len(hashes):
        return None, f"{m.group(1)}=={m.group(2)}: no sha256 for every file (--hash=sha256:<64 hex>)"
    return {"name": norm(m.group(1)), "version": m.group(2), "marker": (m.group(3) or "").strip(), "hashes": good}, ""


def parse(text: str) -> tuple[list[dict], list[str]]:
    """The entries of a lock ({name, version, marker, hashes}) and what is wrong with it: an entry not pinned by
    ``==``, one with no sha256, an editable or URL requirement, an option that moves the index."""
    read = [_entry(line) for line in _logical(text)]
    return [e for e, _ in read if e], [why for _, why in read if why]


def _packaging():
    """packaging's Requirement and Version: the installed one, else pip's own copy; None without either."""
    try:
        from packaging.requirements import Requirement
        from packaging.version import Version
    except ImportError:
        try:
            from pip._vendor.packaging.requirements import Requirement
            from pip._vendor.packaging.version import Version
        except ImportError:
            return None
    return Requirement, Version


def unmet(reqs: list[str], entries: list[dict]) -> list[str]:
    """The requirements the lock's entries do not satisfy: a name it does not pin, or (when packaging can be read)
    a pinned version outside the requirement's specifier."""
    by_name: dict[str, list[str]] = {}
    for e in entries:
        by_name.setdefault(e["name"], []).append(e["version"])
    pk = _packaging()
    out = []
    for r in reqs:
        name = norm(_NAME.match(r).group(1))
        if name not in by_name:
            out.append(f"{r}: not in the lock")
            continue
        if pk:
            spec = pk[0](r).specifier
            bad = [v for v in by_name[name] if not spec.contains(pk[1](v), prereleases=True)]
            if bad:
                out.append(f"{r}: the lock pins {', '.join(bad)}")
    return out


def check_locks(root: Path) -> list[str]:
    """What is wrong with the locks against the pyproject files: [] when every group's lock is complete, pinned,
    hashed and in step with its input, and a package has one version in every group."""
    out = []
    locks = root / LOCKS
    try:
        want = inputs(root)
    except (OSError, KeyError, ValueError) as exc:
        return [f"the pyproject files could not be read: {exc}"]
    if set(want) != set(GROUPS):
        out.append(f"the groups are {', '.join(sorted(want))}, not {', '.join(GROUPS)} (brain.depslock.GROUPS): "
                   "a new extra needs its group")
    versions: dict[tuple[str, str], dict[str, str]] = {}
    for group in sorted(want):
        src, lock = locks / f"{group}.in", locks / f"{group}.txt"
        if not src.is_file() or src.read_text(encoding="utf-8") != render_in(group, want[group]):
            out.append(f"{group}.in is not the group's input from the pyproject files: run "
                       "python packages/brain/installer/deps_lock.py --refresh")
        if not lock.is_file():
            out.append(f"{group}.txt is missing: run python packages/brain/installer/deps_lock.py --refresh")
            continue
        entries, problems = parse(lock.read_text(encoding="utf-8"))
        out += [f"{group}.txt: {p}" for p in problems]
        out += [f"{group}.txt: {u} (an unlocked dependency: run --refresh)" for u in unmet(want[group], entries)]
        for e in entries:
            versions.setdefault((e["name"], e["marker"]), {})[group] = e["version"]
    for (name, marker), seen in sorted(versions.items()):
        if len(set(seen.values())) > 1:
            out.append(f"{name}{f' ; {marker}' if marker else ''} has several versions: "
                       + ", ".join(f"{g} {v}" for g, v in sorted(seen.items())))
    return out


# --- the CI's workflows ---

def _run_lines(text: str) -> list[tuple[int, str]]:
    """The workflow's lines that are not YAML comments, with their numbers (a run: block's shell lines among them)."""
    return [(n, ln) for n, ln in enumerate(text.splitlines(), 1) if not ln.lstrip().startswith("#")]


def _pip_calls(line: str) -> list[list[str]]:
    """The pip install calls of one shell line: each one's arguments after ``install``."""
    calls = []
    for seg in re.split(r"&&|\|\||;|\|", line):
        try:
            words = shlex.split(seg, posix=True)
        except ValueError:
            words = seg.split()
        for i in range(len(words) - 1):
            w = words[i]
            if (w in ("pip", "pip3") or w.endswith(("/pip", "\\pip"))) and words[i + 1] == "install":
                calls.append(words[i + 2:])
                break
            if w == "-m" and words[i + 1] == "pip" and i + 2 < len(words) and words[i + 2] == "install":
                calls.append(words[i + 3:])
                break
    return calls


_INDEX = {"-i", "--index-url", "--extra-index-url", "-f", "--find-links", "--trusted-host"}
_VALUED = {"-r", "--requirement", "-c", "--constraint", "-e", "--editable", *_INDEX}


def _pip_args(args: list[str]) -> tuple[list[str], list[str], set[str]]:
    """A pip install's arguments sorted: (its requirement files, what it installs, its flags)."""
    files, targets, flags = [], [], set()
    it = iter(args)
    for a in it:
        if a in _VALUED:
            value = next(it, "")
            flags.add(a)
            if a in ("-r", "--requirement"):
                files.append(value)
            elif a in ("-e", "--editable"):
                targets.append(value)
        elif a.startswith("-"):
            flags.add(a.split("=", 1)[0])
        else:
            targets.append(a)
    return files, targets, flags


def pip_problem(args: list[str]) -> str:
    """'' when a pip install's arguments are locked: ``--require-hashes`` with requirement files from the locks and
    nothing else to install, or ``--no-deps`` with this checkout's distributions alone; else why not."""
    files, targets, flags = _pip_args(args)
    if flags & _INDEX:
        return "moves the index"
    if "--require-hashes" in flags:
        if not files or any(posixpath.dirname(posixpath.normpath(f.replace("\\", "/"))) != LOCKS for f in files):
            return f"--require-hashes with a file outside {LOCKS}"
        return "" if not targets else f"installs {' '.join(targets)} beside the lock"
    if "--no-deps" in flags:
        # this checkout's two distributions alone (an extra included): never a wheel or an archive fetched before
        own = all(posixpath.normpath(re.sub(r"\[[^\]]*\]$", "", t.replace("\\", "/"))) in OWN_PATHS for t in targets)
        return "" if targets and own else f"--no-deps with {' '.join(targets) or 'nothing'}: only {', '.join(OWN_PATHS)}"
    return f"unlocked: {' '.join(args) or '(nothing)'} (install a lock with --require-hashes)"


def check_workflow(name: str, text: str) -> list[str]:
    """What is wrong with one workflow file: an action not pinned by a full commit sha with its tag in a comment, a
    pip install not locked, a workflow that leaves its token's rights to the repo's default (no top-level
    ``permissions:``: an action that runs is handed whatever the setting gives)."""
    out = []
    if not re.search(r"^permissions:", text, re.M):
        out.append(f"{name}: no top-level permissions: (contents: read, then what a job needs)")
    for n, line in _run_lines(text):
        m = _USES.match(line)
        if m:
            ref = m.group(2)
            if ref.startswith("./"):
                continue
            if ref.startswith("docker://"):
                if not re.search(r"@sha256:[0-9a-f]{64}$", ref):
                    out.append(f"{name}:{n}: {ref} is not pinned by its digest (@sha256:...)")
                continue
            at = ref.rsplit("@", 1)
            if len(at) != 2 or not _SHA.match(at[1]):
                out.append(f"{name}:{n}: {ref} is not pinned by a full commit sha")
            elif not (m.group(3) or "").strip():
                out.append(f"{name}:{n}: {ref} names no tag in a comment (# vX.Y.Z): a reviewer cannot read it")
            continue
        for args in _pip_calls(line):
            why = pip_problem(args)
            if why:
                out.append(f"{name}:{n}: pip install {why}")
    return out


def check_workflows(root: Path) -> list[str]:
    folder = root / WORKFLOWS
    files = sorted([*folder.glob("*.yml"), *folder.glob("*.yaml")]) if folder.is_dir() else []
    return [p for f in files for p in check_workflow(f"{WORKFLOWS}/{f.name}", f.read_text(encoding="utf-8"))]


def check(root: Path) -> list[str]:
    """Every finding of the locks and the workflows; [] when T27's controls hold in this checkout."""
    return check_locks(root) + check_workflows(root)


# --- the install ---

def groups_for(extras: list[str]) -> list[str]:
    """The lock groups an install with these extras reads: base, then each extra that has one."""
    return ["base", *[e for e in sorted(set(extras)) if e in GROUPS and e not in ("base", "ci")]]


class Unreadable(Exception):
    """The lock at a ref could not be read (offline, a server error): never taken for « no lock »."""


class Missing(Unreadable):
    """An extra's lock is not at the ref, whose base lock is: a release before that extra."""

    def __init__(self, group: str, url: str) -> None:
        super().__init__(f"{url}: HTTP 404")
        self.group = group


def fetch(repo: str, ref: str, groups: list[str], opener=None) -> dict[str, str] | None:
    """The lock files of ``groups`` at ``ref`` of the engine's repo ({group: text}); None when the ref carries no
    lock (its ``base.txt`` is not found: a release before :data:`LOCKED_SINCE`). Raises :class:`Unreadable` when a
    file cannot be read, or a group is missing beside a base."""
    from urllib.error import HTTPError
    from urllib.request import urlopen

    out = {}
    for group in groups:
        url = RAW.format(repo=repo, ref=ref, group=group)
        try:
            with (opener or urlopen)(url, timeout=TIMEOUT_S) as resp:
                out[group] = resp.read().decode("utf-8")
        except HTTPError as exc:
            if exc.code == 404 and group == "base":
                return None
            if exc.code == 404:
                raise Missing(group, url) from exc
            raise Unreadable(f"{url}: HTTP {exc.code}") from exc
        except Exception as exc:
            raise Unreadable(f"{url}: {type(exc).__name__}: {exc}") from exc
    for group, text in out.items():
        _entries, problems = parse(text)
        if problems:
            raise Unreadable(f"{group}.txt at {ref}: {problems[0]}")
    return out


def engine_specs(repo: str, ref: str, extras: list[str]) -> list[str]:
    """The engine's two distributions from git at ``ref`` (installed with --no-deps: research-graph named, since
    brain's own pin of it is not followed)."""
    name = f"brain[{','.join(sorted(set(extras)))}]" if extras else "brain"
    url = f"git+https://github.com/{repo}.git@{ref}"
    return [f"research-graph @ {url}", f"{name} @ {url}#subdirectory=packages/brain"]


def steps(python: str, locks: list[str], specs: list[str]) -> list[list[str]]:
    """The pip commands of a locked install: each lock with --require-hashes, the engine with --no-deps
    --no-build-isolation, then pip check."""
    pip = [python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check"]
    return [*[[*pip, "--require-hashes", "-r", lock] for lock in locks],
            [*pip, "--no-deps", "--no-build-isolation", *specs],
            [python, "-m", "pip", "check"]]

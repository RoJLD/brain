"""A machine's repos root and the clone plan of the registry (wi-brain-projects-clone; the owner's answer WA-5: a repos
root declared per machine, and ``brain projects clone``, a plan then ``--apply``).

**The repos root** is the folder a machine keeps the registry's checkouts in: ``config.json`` ``hosts.<name>.repos_root``
(:data:`KEY`; ``<name>`` is brain.machine.name, ``$BRAIN_MACHINE`` else the host name), absolute or ``~``. Undeclared,
it is the folder the registry's main checkout sits in, the layout every registry already assumes (``root: ../lab``
beside the brain), and the plan prints the ``hosts`` line that declares it.

**The registry's relative paths resolve against the root**: the registry's main checkout is expected at
``<root>/<its folder name>``, and each project's ``root`` and each ``repos:`` path (relative to that root) is read from
there, as every other command reads them (brain.projects). A registry whose main checkout is elsewhere is said, and
``--apply`` refuses (exit 2): the other commands would not find the clones. A path that leaves the repos root
(``../../x``), or an absolute one, is not resolved against it: listed as skipped.

**What is planned**: each loaded project of the registry (brain.projects.load: never a project the brain only reads, a
tombstone, a mount or the notes home) or only ``--project``'s: its root, then each of its ``repos:``. A machine whose
recipe names its projects (``hosts.<name>.projects``, :func:`held`, brain.launch) plans those and the registry's own
alone; ``--project`` still names any. A production
checkout (``production:``, a service's working copy) is a placement, not a clone. Each target is ``here`` when a
folder is at its path (left alone, whatever it holds, a shallow clone included), ``clone`` when not, ``skipped`` when
it cannot be resolved against the root or has no remote.

**The remote** of a target is the registry's own ``origin`` with its last segment replaced by the target's folder name
(``https://host/owner/brain.git`` gives ``https://host/owner/lab.git`` for ``../lab``): the convention of a registry
whose repos sit side by side under one owner. The plan prints it with any user and password taken out.

**The apply** clones each ``clone`` target, the shallowest first (a repo nested in another comes with it, and is then
``here``): ``git clone -- <remote> <tmp>``, a normal clone on the remote's default branch (never shallow, never at a
tag: the engine's clone too), into a temporary folder beside the target, renamed to the target once complete, so that a
run cut halfway leaves no folder at the target that the plan would take for a checkout. A failure is said, the
temporary folder removed, and the next target goes on; the exit code is 1 when any clone failed. No terminal prompt
(``GIT_TERMINAL_PROMPT=0``); each clone is bounded (:data:`TIMEOUT_S`).
"""

from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import machine, paths, projects

KEY = "repos_root"
V = 1
TIMEOUT_S = 900
HERE, CLONE, SKIPPED = "here", "clone", "skipped"
TMP_PREFIX = ".brain-clone-"
_ABSOLUTE = re.compile(r"^(~([/\\].*)?|/.*|[A-Za-z]:[/\\].*)$")
_USERINFO = re.compile(r"(?<=//)[^/\s]*@")   # up to the last @ before the path: a raw @ in a password too
_LAST = re.compile(r"^(?P<head>.*[/:\\])(?P<name>[^/:\\]+?)(?P<git>\.git)?[/\\]*$")


class RootError(ValueError):
    """A repos root that cannot be used (declared but not absolute, or not a text), or a recipe's projects that are no
    list of names (exit 2)."""


@dataclass
class Root:
    path: Path
    declared: bool
    source: str


@dataclass
class Target:
    project: str
    kind: str          # root or repo
    rel: str           # its path relative to the repos root (posix), or as declared when skipped
    path: str          # absolute, '' when skipped
    state: str         # here, clone or skipped
    remote: str = ""   # shown: no user or password
    note: str = ""
    _url: str = field(default="", repr=False)

    def shown(self) -> dict:
        d = asdict(self)
        d.pop("_url")
        return d


@dataclass
class Plan:
    machine: str
    root: Root
    registry: Path | None
    origin: str = ""
    misplaced: str = ""      # why --apply refuses: the registry's checkout is not in the repos root
    projects: list[str] | None = None   # planned alone beside the registry's own (the recipe's); None: every project
    targets: list[Target] = field(default_factory=list)

    def count(self, state: str) -> int:
        return sum(1 for t in self.targets if t.state == state)


def redact(url: str) -> str:
    """``url`` without its user and password (the ``user:password@`` part before the host)."""
    return _USERINFO.sub("", url or "")


def sibling_remote(origin: str, folder: str) -> str:
    """The remote of the sibling ``folder``: ``origin`` with its last segment replaced, its ``.git`` kept; '' when
    ``origin`` has no segment to replace."""
    m = _LAST.match((origin or "").strip())
    if not m or not folder:
        return ""
    return f"{m.group('head')}{folder}{m.group('git') or ''}"


def declared_root(cfg_data: dict | None, me: str) -> str | None:
    """``hosts.<me>.repos_root`` as declared, None when it is not; RootError when it is not an absolute path or ``~``."""
    entry = machine.hosts(cfg_data).get(me)
    if not isinstance(entry, dict) or KEY not in entry:
        return None
    value = entry[KEY]
    if not isinstance(value, str) or not _ABSOLUTE.match(value.strip()):
        raise RootError(f"config.json hosts.{me}.{KEY} is {value!r}: an absolute path or ~ (~/code, D:/code)")
    return value.strip()


def repos_root(cfg_data: dict | None, me: str, registry_main: Path | None) -> Root:
    """This machine's repos root: declared, else the folder the registry's main checkout sits in."""
    value = declared_root(cfg_data, me)
    if value is not None:
        # resolved as the registry's checkout is (a junction, a symlink or a subst drive reads as its target in both)
        return Root(Path(os.path.expanduser(value)).resolve(), True, f"hosts.{me}.{KEY}")
    if registry_main is None:
        raise RootError(f"no registry found and no config.json hosts.{me}.{KEY}: nothing to resolve the paths against")
    return Root(registry_main.parent, False, "not declared: the folder the registry's checkout is in")


def _norm(p: Path | str) -> str:
    return os.path.normcase(os.path.normpath(str(p)))


def _inside(path: Path, root: Path) -> bool:
    try:
        return os.path.commonpath([_norm(path), _norm(root)]) == _norm(root)
    except ValueError:   # another drive
        return False


def _origin(checkout: Path) -> str:
    try:
        p = subprocess.run(["git", "-C", str(checkout), "remote", "get-url", "origin"], capture_output=True,
                           text=True, timeout=10, stdin=subprocess.DEVNULL,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return ""
    return p.stdout.strip() if p.returncode == 0 else ""


def _declared_paths(name: str, entry: dict, p: projects.Project) -> list[tuple[str, str]]:
    """[(kind, path relative to the registry's folder)] of a project: its root, then its repos (not its production
    checkouts); a path as declared, unresolved."""
    root = entry.get("root") if isinstance(entry.get("root"), str) and entry.get("root") else "."
    out = [("root", root)]
    for r in p.repos if isinstance(p.repos, list) else []:
        rel = r if isinstance(r, str) else r.get("path") if isinstance(r, dict) else None
        if isinstance(rel, str) and rel:
            out.append(("repo", rel if _absolute(rel) else f"{root}/{rel}"))
    return out


def _absolute(rel: str) -> bool:
    """An absolute path on any machine's OS (``/srv/x``, ``D:/x``, ``~/x``), whatever this one is: never resolved
    against the repos root (os.path.isabs reads ``/srv/x`` as relative on Windows from Python 3.13)."""
    return bool(_ABSOLUTE.match(rel)) or os.path.isabs(os.path.expanduser(rel))


def _target(project: str, kind: str, rel: str, plan: Plan, base: Path, registry_main: Path | None) -> Target:
    if _absolute(rel):
        return Target(project, kind, rel, "", SKIPPED, note="an absolute path: not resolved against the repos root")
    path = Path(os.path.normpath(base / rel))
    if not _inside(path, plan.root.path) or _norm(path) == _norm(plan.root.path):
        return Target(project, kind, rel, "", SKIPPED, note="outside the repos root")
    shown = Path(os.path.relpath(path, plan.root.path)).as_posix()
    if registry_main is not None and _norm(path) == _norm(registry_main):
        return Target(project, kind, shown, str(path), HERE, note="the registry's own checkout")
    if path.exists():
        return Target(project, kind, shown, str(path), HERE)
    url = sibling_remote(plan.origin, path.name)
    if not url:
        return Target(project, kind, shown, str(path), SKIPPED,
                      note="no remote: the registry's checkout has no origin to name its siblings from")
    return Target(project, kind, shown, str(path), CLONE, redact(url), _url=url)


def held(cfg_data: dict | None, me: str) -> list[str] | None:
    """The projects the machine ``me`` holds beside the registry's own, as its recipe names them
    (``hosts.<me>.projects``); None when it names none, RootError when it is no list of names (never read as none: the
    whole registry would be cloned)."""
    entry = machine.hosts(cfg_data).get(me)
    if not isinstance(entry, dict) or "projects" not in entry:
        return None
    names = entry["projects"]
    if not isinstance(names, list) or not all(isinstance(n, str) and n for n in names):
        raise RootError(f"config.json hosts.{me}.projects: a list of the registry's projects")
    return list(names)


def plan(root: Path | None, only: str | None = None, cfg_data: dict | None = None,
         names: list[str] | None = None) -> Plan:
    """The clone plan of the registry (or of project ``only``) on this machine (see the module's docstring): the
    registry's own project and ``names`` (default: the recipe's, :func:`held`; none named: every project).
    RootError for a repos root that cannot be used."""
    from . import config
    data = cfg_data if cfg_data is not None else config.load(root).data
    f = projects.registry_file(root)
    registry_main = (paths.main_checkout(f.parent) or f.parent).resolve() if f is not None else None
    me = machine.name()
    out = Plan(me, repos_root(data, me, registry_main), registry_main)
    if registry_main is None:
        return out
    out.origin = _origin(registry_main)
    base = out.root.path / registry_main.name
    if _norm(registry_main.parent) != _norm(out.root.path):
        out.misplaced = (f"the registry's checkout is {registry_main}, not in the repos root {out.root.path}: the brain "
                         f"reads the registry's paths from its folder, so it would not find these clones; clone it to "
                         f"{base}, or declare its folder as {KEY}")
    raw = projects.raw(root)
    seen: set[str] = set()
    out.projects = None if only else held(data, me) if names is None else list(names)
    own = {_norm(registry_main), _norm(f.parent.resolve())}   # the registry's own project: always held
    for name, p in projects.load(root).items():
        if only and name != only:
            continue
        if out.projects is not None and name not in out.projects and _norm(Path(p.root).resolve()) not in own:
            continue
        entry = raw.get(name) if isinstance(raw.get(name), dict) else {}
        for kind, rel in _declared_paths(name, entry, p):
            t = _target(name, kind, rel, out, base, registry_main)
            key = _norm(t.path) if t.path else f"{name}:{rel}"
            if key in seen:
                continue
            seen.add(key)
            out.targets.append(t)
    clones = [t for t in out.targets if t.state == CLONE]
    for t in clones:   # a repo nested in another planned clone may come with it
        outer = next((o for o in clones if o is not t and _inside(Path(t.path), Path(o.path))), None)
        if outer is not None:
            t.note = f"inside {outer.rel}: here once it is cloned, if it is part of it"
    return out


def _unlock(fn, p, *_):
    os.chmod(p, stat.S_IWRITE)
    fn(p)


def _rmtree(path: Path) -> None:
    """A temporary clone of this module's own removed, its read-only files (git's objects, on Windows) included; what
    cannot be removed now is left (the plan never reads a folder of :data:`TMP_PREFIX` as a checkout)."""
    if not path.exists():
        return
    try:
        shutil.rmtree(path, **({"onexc": _unlock} if sys.version_info >= (3, 12) else {"onerror": _unlock}))
    except OSError:
        pass


def _clone(url: str, target: Path, runner) -> tuple[bool, str]:
    """``url`` cloned to ``target``: into a temporary folder beside it, then renamed. (done, what to say). On a
    failure the temporary folder goes, and so do the parent folders this call made (left empty)."""
    made = [d for d in reversed(target.parents) if not d.exists()]   # the outermost first
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f"{TMP_PREFIX}{target.name}-{os.getpid()}"
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    try:
        res = runner(["git", "clone", "--quiet", "--", url, str(tmp)], timeout=TIMEOUT_S, text=True,
                     encoding="utf-8", errors="replace", env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as exc:
        return _undo(tmp, made, f"git clone did not finish: {type(exc).__name__}")
    if res.returncode != 0:
        lines = [ln.strip() for ln in redact(res.stderr or res.stdout or "").splitlines() if ln.strip()]
        return _undo(tmp, made, f"git clone failed (exit {res.returncode}): {' / '.join(lines[-2:]) or 'no output'}")
    try:
        os.replace(tmp, target)
    except OSError as exc:
        return _undo(tmp, made, f"cloned, but not moved into place ({type(exc).__name__}: {exc})")
    return True, "cloned"


def _undo(tmp: Path, made: list[Path], line: str) -> tuple[bool, str]:
    """A failed clone's traces removed: its temporary folder, then the parents made for it, the innermost first."""
    _rmtree(tmp)
    for d in reversed(made):
        try:
            d.rmdir()   # only an empty one
        except OSError:
            break
    return False, line


def apply(p: Plan, runner=None) -> list[dict]:
    """Each ``clone`` target of ``p`` cloned, the shallowest first; [{rel, done, line}]. A target that is there by
    then (it came with the repo it is nested in) is left alone; one nested in a target whose clone failed is not
    tried, so that no folder is made at the failed target (its parents would be, and the next plan would read it as
    here)."""
    from .engineclone import bounded
    runner = runner or bounded
    out, failed = [], []
    for t in sorted((t for t in p.targets if t.state == CLONE), key=lambda t: len(Path(t.path).parts)):
        target = Path(t.path)
        outer = next((f for f in failed if _inside(target, Path(f.path))), None)
        if outer is not None:
            out.append({"rel": t.rel, "done": False, "line": f"not tried: inside {outer.rel}, whose clone failed"})
            failed.append(t)
            continue
        if target.exists():
            t.state, t.note = HERE, "came with the repo it is in"
            out.append({"rel": t.rel, "done": True, "line": t.note})
            continue
        done, line = _clone(t._url, target, runner)
        if done:
            t.state = HERE
        else:
            failed.append(t)
        out.append({"rel": t.rel, "done": done, "line": line})
    return out


def describe(p: Plan) -> dict:
    """The plan with stable keys (``brain projects clone --json``)."""
    return {"v": V, "machine": p.machine,
            "repos_root": {"path": p.root.path.as_posix(), "declared": p.root.declared, "source": p.root.source},
            "registry": p.registry.as_posix() if p.registry else None, "origin": redact(p.origin),
            "misplaced": p.misplaced, "projects": p.projects, "targets": [t.shown() for t in p.targets],
            "counts": {s: p.count(s) for s in (CLONE, HERE, SKIPPED)}}


def declare_line(p: Plan) -> str:
    """The ``hosts`` line that declares the repos root this plan used (an undeclared one)."""
    return f'"hosts": {{"{p.machine}": {{"{KEY}": "{p.root.path.as_posix()}"}}}}'

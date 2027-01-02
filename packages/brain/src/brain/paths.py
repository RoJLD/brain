"""Where things live: the local ledger (outside any repo), the transcripts, the brain repo and its graph store."""

from __future__ import annotations

import functools
import json
import os
import re
import subprocess
from pathlib import Path

from . import lazyre


def brain_home() -> Path:
    """Machine-local brain data: $BRAIN_HOME, default ~/.brain (kept when a plugin is uninstalled). A test that lost
    its temporary BRAIN_HOME (``monkeypatch.undo()`` drops the conftest's) is stopped before it writes the real one."""
    env = os.environ.get("BRAIN_HOME")
    if not env and os.environ.get("PYTEST_CURRENT_TEST"):
        raise RuntimeError("a test reached the real ~/.brain (BRAIN_HOME is unset): tests keep the conftest's "
                           "temporary one (monkeypatch.context(), never monkeypatch.undo())")
    return Path(env).expanduser() if env else Path.home() / ".brain"


def pushback_file() -> Path:
    """This machine's switch of the push-back, which brain.pushback reads and writes and the guards keep a session from
    (here, so that the guard hook learns the path without importing the owner's card)."""
    return brain_home() / "owner" / "pushback.json"


def home_folders() -> list[Path]:
    """The ``.brain`` folders that exist under each home a hook may spell, when $BRAIN_HOME is unset: Python's
    (``Path.home()``, %USERPROFILE% on Windows) first, then $USERPROFILE's and $HOME's (the bash hooks before 0.3.2
    started the venv from ``$HOME/.brain``); two or more means bash and Python may each use their own
    (wi-brain-hook-contracts). An MSYS spelling of $HOME (``/c/Users/x``) is read as ``C:/Users/x``."""
    if os.environ.get("BRAIN_HOME"):
        return []
    out: list[Path] = []
    for home in (str(Path.home()), os.environ.get("USERPROFILE") or "", os.environ.get("HOME") or ""):
        if not home:
            continue
        if os.name == "nt":
            home = re.sub(r"^/([A-Za-z])(?:/|$)", r"\1:/", home)
        d = Path(home) / ".brain"
        try:
            if d.is_dir() and not any(d.samefile(o) for o in out):
                out.append(d)
        except OSError:
            continue
    return out


def ledger_dir() -> Path:
    return brain_home() / "ledger"


def sessions_dir() -> Path:
    return brain_home() / "sessions"


def backup_dir() -> Path:
    """The copies taken before a write-back of a foreign file in a git work tree (brain.permissions)."""
    return brain_home() / "backup"


def projects_dir() -> Path:
    """Claude Code's transcripts: $CLAUDE_CONFIG_DIR/projects, default ~/.claude/projects (read only)."""
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(env).expanduser() if env else Path.home() / ".claude") / "projects"


def find_transcript(session_id: str) -> Path | None:
    """The main transcript of a session, ``<projects>/<project>/<session_id>.jsonl``, or None."""
    root = projects_dir()
    if not root.is_dir():
        return None
    hits = sorted(root.glob(f"*/{session_id}.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
    return hits[0] if hits else None


def relative_transcript(path: str | Path) -> str:
    """A transcript path relative to the projects dir when it is inside it (no home path in records)."""
    p = Path(path)
    try:
        return p.resolve().relative_to(projects_dir().resolve()).as_posix()
    except (ValueError, OSError):
        return p.name


SHOWN = "BRAIN_TUI_NEXT"   # set in the cockpit of another brain (brain.cockpitroots)
PERSONAL = "personal.json"   # <BRAIN_HOME>/personal.json: {"root": <the personal brain's main checkout>}


def personal_file() -> Path:
    """The machine's pointer to its personal brain, written by the installer (install.ps1 -Personal)."""
    return brain_home() / PERSONAL


def pointer_root() -> Path | None:
    """The root <BRAIN_HOME>/personal.json names (a relative one read from BRAIN_HOME), or None: no file, not JSON,
    no root. A BOM is read over, as the installer and the hooks do: Windows PowerShell 5.1 writes one."""
    try:
        data = json.loads(personal_file().read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    root = data.get("root") if isinstance(data, dict) else None
    if not isinstance(root, str) or not root:
        return None
    p = Path(root).expanduser()
    return p if p.is_absolute() else brain_home() / p


def other_brain() -> str:
    """The brain this process shows instead of the owner's own (brain.cockpitroots), '' when it is the owner's."""
    return os.environ.get("BRAIN_PERSONAL", "") if os.environ.get(SHOWN) else ""


def personal_root() -> Path | None:
    """The personal brain this machine runs: ``$BRAIN_PERSONAL``, else the pointer <BRAIN_HOME>/personal.json, else
    None."""
    env = os.environ.get("BRAIN_PERSONAL")
    return Path(env).expanduser() if env else pointer_root()


def bases(root: str | Path | None = None) -> list[Path]:
    """Where the personal brain's files (config.json, projects.yaml, permissions.yaml) are looked for, in order:
    ``$CLAUDE_BRAIN_DIR``, ``$BRAIN_PERSONAL``, the repo acted on (``root``: a worktree of the personal brain reads its
    own files), the pointer <BRAIN_HOME>/personal.json, then, for an install from a checkout of a personal brain that
    still holds the engine, the checkout that holds this package and the clone installed editable. While another brain
    is shown, that brain alone: what it lacks is not read from the owner's."""
    out: list[Path] = []
    own = () if other_brain() else (pointer_root(), package_repo(), installed_checkout())
    for base in (os.environ.get("CLAUDE_BRAIN_DIR"), os.environ.get("BRAIN_PERSONAL"), root, *own):
        if base and Path(base) not in out:
            out.append(Path(base))
    return out


def brain_dir(at: str | Path | None = None, worktree: bool = True) -> Path | None:
    """The one folder whose config.json, projects.yaml, scopes.yaml and permissions.yaml hold for every project: the
    personal brain's (:func:`personal_root`, ``$CLAUDE_BRAIN_DIR`` before it, as :func:`bases` orders them), whatever the
    folder acted on holds itself. ``at`` takes its place only when it is another checkout of that same brain (a
    worktree; never for a hook, which passes ``worktree`` False) and neither variable names the brain: every reader of
    those files puts the variables first. With no personal brain named, ``at`` itself, then the places
    :func:`bases` ends on. None when no place holds a brain's file."""
    env = os.environ.get("CLAUDE_BRAIN_DIR")
    named = Path(env).expanduser() if env else personal_root()
    if named is not None and _holds_brain(named):
        if worktree and at is not None and not (env or os.environ.get("BRAIN_PERSONAL")) and _holds_brain(Path(at)):
            main = main_checkout(at)
            if main is not None and main == main_checkout(named):
                return Path(at)
        return named
    return next((b for b in bases(at) if _holds_brain(b)), None)


def _holds_brain(folder: Path) -> bool:
    return any((folder / name).is_file() for name in ("config.json", "projects.yaml"))


def package_repo() -> Path | None:
    """The git checkout that holds this package as a plugin's folder (plugins/<core plugin>/brain -> repo root), when
    there is one: a personal brain that still holds the engine. None for an installed package."""
    root = Path(__file__).resolve().parents[3]
    return root if (root / ".git").exists() and (root / "notes" / "graph").is_dir() else None


def installed_checkout() -> Path | None:
    """The clone the brain command is installed from when it is installed editable (in <BRAIN_HOME>/venv), read from
    its direct_url.json: how a hook run from the plugin's cached copy found the Brain's projects.yaml before the
    installer wrote personal.json. Read once per process and venv (bases() asks on every config read)."""
    return _installed_checkout(str(brain_home() / "venv"))


@functools.lru_cache(maxsize=4)
def _installed_checkout(venv_dir: str) -> Path | None:
    venv = Path(venv_dir)
    for f in (*venv.glob("Lib/site-packages/brain-*.dist-info/direct_url.json"),
              *venv.glob("lib/python3*/site-packages/brain-*.dist-info/direct_url.json")):
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        url = data.get("url") or ""
        if (data.get("dir_info") or {}).get("editable") and url.startswith("file:"):
            return file_url_path(url)
    return None


def file_url_path(url: str) -> Path:
    """The path of a file: URL (file:///E:/work/brain, file:///srv/brain, file://server/share/x) without
    urllib.request, whose import costs a hook ~50 ms: urllib.parse only."""
    from urllib.parse import unquote, urlparse

    u = urlparse(url)
    path = unquote(u.path)
    if os.name == "nt":
        if re.match(r"^/[A-Za-z]:", path):
            path = path[1:]
        if u.netloc and u.netloc != "localhost":
            path = f"//{u.netloc}{path}"
    elif u.netloc and u.netloc != "localhost":
        path = f"//{u.netloc}{path}"
    return Path(path)


_MAIN: dict[str, Path] = {}   # folder -> its main checkout, for this process (wi-brain-yaml-fast-load)
_ME: list[str] = []           # this process's account, once read (_mine)
# what makes git look elsewhere than at the .git above a folder, or judge its owner otherwise: git is asked then
GIT_SETS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY", "GIT_CEILING_DIRECTORIES",
            "GIT_DISCOVERY_ACROSS_FILESYSTEM", "GIT_TEST_ASSUME_DIFFERENT_OWNER", "GIT_CONFIG", "GIT_CONFIG_COUNT",
            "GIT_CONFIG_PARAMETERS")
_HEAD = lazyre.compile(r"(?:ref:\s*refs/\S+|[0-9a-f]{40}(?:[0-9a-f]{24})?)\s*", re.ASCII)
# a repo's config that may move its work tree or its format: an extension, an include, or one of these three keys
# with another value than a plain repo's
_SECTIONS = lazyre.compile(r"(?i)\[\s*(?:extensions|include)")
_KEYS = lazyre.compile(r"(?im)(?:^|\])[ \t]*(worktree|bare|repositoryformatversion)\b[ \t]*([^\n]*)$")
_PLAIN = {"bare": "=false", "repositoryformatversion": "=0"}


def git_place(d: str | Path) -> tuple[Path | None, Path | None] | None:
    """(the top of the git checkout the folder ``d`` is in, its main checkout), both None in no repo, read from the
    file system with no git run; None when only git can say it, and the caller asks git.

    A guard is a new process, and each git run costs it 30 to 100 ms on Windows, more on a loaded machine: a commit
    guard made 131 of them (wi-brain-guard-push-deadline-under-load). Two shapes only are settled here, where git's
    answer follows from the files: a ``.git`` folder, and a linked worktree's ``.git`` file (``gitdir:`` to a folder
    whose ``commondir`` names the main one's). The HEAD, the objects and the refs are there, the config moves nothing
    (:data:`_KEYS`), the folders are the account's own (git refuses another's: safe.directory) and no path is a link.
    A bare repo, a submodule, a separate git dir, a broken ``.git``, one of git's variables set
    (:data:`GIT_SETS`), anything unread: None."""
    if any(os.environ.get(k) is not None for k in GIT_SETS):
        return None
    try:
        here = os.path.abspath(str(d))
        if len(here) > 240 or here.startswith(("\\\\", "//")) or not os.path.isdir(here) or not _unlinked(here):
            return None
        folder, device = os.path.realpath(here), os.stat(here).st_dev   # the case the file system gives it
        while True:
            dot = os.path.join(folder, ".git")
            if os.path.lexists(dot):
                return _checkout(folder, dot)
            if os.path.lexists(os.path.join(folder, "HEAD")):   # it may be a bare repo, or inside a .git
                return None
            up = os.path.dirname(folder)
            if up == folder:
                return None, None
            if os.stat(up).st_dev != device:   # git stops at a file system's border
                return None
            folder = up
    except (OSError, ValueError):
        return None


def _checkout(folder: str, dot: str) -> tuple[Path, Path] | None:
    """:func:`git_place`'s answer for the ``folder`` that holds the ``.git`` ``dot``; None when git must be asked."""
    if not _unlinked(dot):
        return None
    if os.path.isdir(dot):
        gitdir = common = dot
        if os.path.lexists(os.path.join(dot, "commondir")):
            return None
    else:
        gitdir = _named(dot, "gitdir: ", folder)
        common = _named(os.path.join(gitdir, "commondir"), "", gitdir) if gitdir else ""
        if not (gitdir and common and _unlinked(gitdir) and _unlinked(common)):
            return None
        if os.path.basename(common) != ".git":   # a bare repo's worktree
            return None
    # git takes a .git for a repo's when its HEAD is one and its objects and refs can be entered (is_git_directory: any
    # name it may access); a folder is asked of them here, which is stricter: git reads the rest
    held = [os.path.join(common, name) for name in ("objects", "refs")]
    if not (all(os.path.isdir(f) and os.access(f, os.X_OK) for f in held)
            and _HEAD.fullmatch(_short(os.path.join(gitdir, "HEAD"))) and _plain(os.path.join(common, "config"))
            and _mine(folder, dot, gitdir)):
        return None
    return Path(folder), Path(os.path.realpath(common)).parent


def _unlinked(path: str) -> bool:
    """Whether ``path`` is spelled as the file system resolves it: no link, junction or short name on the way."""
    return os.path.normcase(os.path.realpath(path)) == os.path.normcase(os.path.normpath(path))


def _short(path: str, most: int = 4096) -> str:
    """The text of a small regular file; '' for a link, a longer one or one that is not UTF-8."""
    if os.path.islink(path) or not os.path.isfile(path) or os.path.getsize(path) > most:
        return ""
    try:
        return Path(path).read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return ""


def _named(path: str, prefix: str, base: str) -> str:
    """The folder that the one line of ``path`` names after ``prefix``, from ``base``; '' when it is not one line."""
    m = re.fullmatch(re.escape(prefix) + r"([^\s\x00](?:[^\r\n\x00]*[^\s\x00])?)[\r\n]*", _short(path))
    return os.path.normpath(os.path.join(base, m.group(1))) if m else ""


def _plain(config: str) -> bool:
    """Whether a repo's config leaves its checkout where its ``.git`` is (:data:`_SECTIONS`, :data:`_KEYS`)."""
    text = _short(config, 1 << 20)
    return bool(text) and not re.search(r"\x00|\r(?!\n)", text) and not _SECTIONS.search(text) and all(
        "".join(m.group(2).split()).lower() == _PLAIN.get(m.group(1).lower()) for m in _KEYS.finditer(text))


def _mine(*found: str) -> bool:
    """Whether this process's account owns every path of ``found``; False when an owner cannot be read."""
    if os.name != "nt":
        return all(os.lstat(p).st_uid == os.geteuid() for p in found)
    from . import floor
    if not _ME:
        _ME.append(floor.account())
    return bool(_ME[0]) and all(floor.owner(p) == _ME[0] for p in found)


def main_checkout(d: str | Path) -> Path | None:
    """The main checkout of the git repo ``d`` is in (itself when it is not a worktree), or None. Read from the file
    system (:func:`git_place`), git asked for the shapes it leaves to it; a folder that is not there starts no git
    (a registry names the projects of other machines). An answer is kept for the process (a command asked git 25 to
    56 times for the same few folders); None is not, so a repo made later is seen."""
    key = os.path.normcase(os.path.abspath(str(d)))
    if key in _MAIN:
        return _MAIN[key]
    if not os.path.isdir(str(d)):   # as it is spelled: the key's case is folded, and a folder may tell cases apart
        return None
    place = git_place(d)
    if place is not None:
        main = place[1]
    else:
        try:
            common = subprocess.run(["git", "-C", str(d), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                    capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return None
        main = Path(common).parent if common else None
    if main is not None:
        _MAIN[key] = main
    return main


def worktree_top(d: str | Path) -> Path | None:
    """The nearest folder at or above ``d`` whose ``.git`` is a file, resolved: a linked worktree's top (also a
    submodule's or a ``--separate-git-dir`` checkout's, which a caller tells apart with :func:`main_checkout`); None
    when the nearest ``.git`` is a folder (a main checkout), for a folder in no git repo or one that cannot be read.
    Read from the file system alone, no git run: brain.projects.seen_from asks it on every read of the registry's
    other stores."""
    try:
        here = Path(d).resolve()
    except (OSError, RuntimeError):
        return None
    for folder in (here, *here.parents):
        dot = folder / ".git"
        try:
            if dot.is_file():
                return folder
            if dot.is_dir():
                return None
        except OSError:
            return None
    return None


def main_twin(d: str | Path) -> Path:
    """What ``d`` is in the main checkout when it lies in a linked worktree (the same path under the main checkout's
    top), resolved; ``d`` itself elsewhere."""
    here = Path(d).resolve()
    top = worktree_top(here)
    main = linked_main(top)
    return here if main is None else main / here.relative_to(top)


def linked_main(top: str | Path | None) -> Path | None:
    """The main checkout (resolved) of the linked worktree whose top is ``top`` (:func:`worktree_top`); None for None,
    when git cannot say it, for ``top`` itself, and for a submodule's or a ``--separate-git-dir`` checkout (the folder
    git names holds no ``.git`` folder of a main checkout)."""
    if top is None:
        return None
    main = main_checkout(top)
    if main is None:
        return None
    main = main.resolve()
    if os.path.normcase(str(main)) == os.path.normcase(str(Path(top).resolve())) or not (main / ".git").is_dir():
        return None
    return main


def main_checkouts(dirs, workers: int = 8) -> dict[str, Path | None]:
    """:func:`main_checkout` of each folder of ``dirs``, the git runs of those not known yet made side by side
    (``workers`` at once): a queue places its projects and folders by their main checkout, one git run each, ~0.1 s
    apiece on Windows. The same answers, kept the same way."""
    todo = list(dict.fromkeys(str(d) for d in dirs))
    fresh = [d for d in todo if os.path.normcase(os.path.abspath(d)) not in _MAIN]
    if len(fresh) < 2:
        return {d: main_checkout(d) for d in todo}
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(fresh)))) as pool:
        got = dict(zip(fresh, pool.map(main_checkout, fresh)))
    return {d: got[d] if d in got else main_checkout(d) for d in todo}


def find_root(start: str | Path | None = None) -> Path:
    """The repo to act on: $BRAIN_ROOT, else the nearest ancestor of ``start`` (cwd) with notes/graph/schema.yaml,
    else the personal brain ($BRAIN_PERSONAL, then <BRAIN_HOME>/personal.json), else the checkout that holds this
    package."""
    env = os.environ.get("BRAIN_ROOT")
    if env:
        return Path(env).expanduser().resolve()
    here = Path(start or os.getcwd()).resolve()
    for d in (here, *here.parents):
        if (d / "notes" / "graph" / "schema.yaml").is_file():
            return d
    for pkg in (personal_root(), package_repo()):
        if pkg and (pkg / "notes" / "graph" / "schema.yaml").is_file():
            return pkg.resolve()
    reg = os.environ.get("BRAIN_PROJECTS")
    if reg and Path(reg).expanduser().is_file():
        return Path(reg).expanduser().resolve().parent  # a registry named outright: its brain's folder (--all)
    raise SystemExit("brain: no notes/graph/schema.yaml above the current folder and no personal brain "
                     "($BRAIN_PERSONAL, <BRAIN_HOME>/personal.json); pass --root, set BRAIN_ROOT, or run brain init")

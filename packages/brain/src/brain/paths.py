"""Where things live: the local ledger (outside any repo), the transcripts, the brain repo and its graph store."""

from __future__ import annotations

import functools
import json
import os
import re
import subprocess
from pathlib import Path


def brain_home() -> Path:
    """Machine-local brain data: $BRAIN_HOME, default ~/.brain (kept when a plugin is uninstalled). A test that lost
    its temporary BRAIN_HOME (``monkeypatch.undo()`` drops the conftest's) is stopped before it writes the real one."""
    env = os.environ.get("BRAIN_HOME")
    if not env and os.environ.get("PYTEST_CURRENT_TEST"):
        raise RuntimeError("a test reached the real ~/.brain (BRAIN_HOME is unset): tests keep the conftest's "
                           "temporary one (monkeypatch.context(), never monkeypatch.undo())")
    return Path(env).expanduser() if env else Path.home() / ".brain"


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


PERSONAL = "personal.json"   # <BRAIN_HOME>/personal.json: {"root": <the personal brain's main checkout>}


def personal_file() -> Path:
    """The machine's pointer to its personal brain, written by the installer (install.ps1 -Personal)."""
    return brain_home() / PERSONAL


def pointer_root() -> Path | None:
    """The root <BRAIN_HOME>/personal.json names (a relative one read from BRAIN_HOME), or None: no file, not JSON,
    no root."""
    try:
        data = json.loads(personal_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    root = data.get("root") if isinstance(data, dict) else None
    if not isinstance(root, str) or not root:
        return None
    p = Path(root).expanduser()
    return p if p.is_absolute() else brain_home() / p


def personal_root() -> Path | None:
    """The personal brain this machine runs: ``$BRAIN_PERSONAL``, else the pointer <BRAIN_HOME>/personal.json, else
    None."""
    env = os.environ.get("BRAIN_PERSONAL")
    return Path(env).expanduser() if env else pointer_root()


def bases(root: str | Path | None = None) -> list[Path]:
    """Where the personal brain's files (config.json, projects.yaml, permissions.yaml) are looked for, in order:
    ``$CLAUDE_BRAIN_DIR``, ``$BRAIN_PERSONAL``, the repo acted on (``root``: a worktree of the personal brain reads its
    own files), the pointer <BRAIN_HOME>/personal.json, then, for an install from a checkout of a personal brain that
    still holds the engine, the checkout that holds this package and the clone installed editable."""
    out: list[Path] = []
    for base in (os.environ.get("CLAUDE_BRAIN_DIR"), os.environ.get("BRAIN_PERSONAL"), root, pointer_root(),
                 package_repo(), installed_checkout()):
        if base and Path(base) not in out:
            out.append(Path(base))
    return out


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


def main_checkout(d: str | Path) -> Path | None:
    """The main checkout of the git repo ``d`` is in (itself when it is not a worktree), or None. An answer is kept
    for the process (a command asked git 25 to 56 times for the same few folders); None is not, so a repo made later
    is seen."""
    key = os.path.normcase(os.path.abspath(str(d)))
    if key in _MAIN:
        return _MAIN[key]
    try:
        common = subprocess.run(["git", "-C", str(d), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    if not common:
        return None
    _MAIN[key] = Path(common).parent
    return _MAIN[key]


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

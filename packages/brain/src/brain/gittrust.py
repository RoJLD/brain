"""git asked about a repository nobody vouched for: one found in a temp folder, unpacked from an archive perhaps.

A repository's own config names commands git starts: ``git status`` runs a ``filter.<x>.clean``, a partial clone that
lacks an object fetches it with ``core.sshCommand``. brain tidy asks git there each hour, with nobody to see it. So:

- :func:`distrust` reads the config as data, before git acts on it, and says what in it no ordinary clone has. It is a
  list of what is known to be harmless, not of what is not: a key a later git reads is in doubt from its first day;
- :func:`ask` runs git there, its hooks and its file watcher off, and nothing fetched;
- :func:`own_worktree` says whether a folder is still the worktree its repository made: its config is that one's then.

A repository of the registry, and the one a person stands in, are vouched for: their config is the owner's.
"""

from __future__ import annotations

import os
import re
import stat
import subprocess

# what git clone, git init, git push -u, git submodule, gh and git lfs write in a repository's config, and what an
# owner commonly adds, that names no command and no other file. As git lists a key: its section and its name in small
# letters, what is between them as it was written
HARMLESS = re.compile(
    r"core\.(?:repositoryformatversion|filemode|bare|logallrefupdates|ignorecase|precomposeunicode|symlinks|autocrlf"
    r"|eol|safecrlf|longpaths|hidedotfiles|quotepath|sharedrepository|sparsecheckout|sparsecheckoutcone"
    r"|untrackedcache|hookspath)"   # the hooks' folder (husky's): :func:`ask` names another
    r"|extensions\.(?:objectformat|worktreeconfig|relativeworktrees|noop)"
    r"|remote\.(?:pushdefault|.+\.(?:url|pushurl|fetch|push|mirror|prune|prunetags|tagopt|skipfetchall"
    r"|skipdefaultupdate|followremotehead|gh-resolved))"
    r"|submodule\.(?:active|recurse|alternatelocation|alternateerrorstrategy|.+\.(?:url|active|branch))"
    r"|lfs\.(?:repositoryformatversion|.+\.(?:access|locksverify))"
    r"|(?:branch|user|color|advice)\..+"
    r"|(?:commit|tag)\.gpgsign|gc\.auto|maintenance\.(?:auto|strategy)|index\.(?:version|sparse)|push\.(?:default"
    r"|autosetupremote|followtags)|pull\.(?:rebase|ff)|fetch\.(?:prune|prunetags|parallel|writecommitgraph)"
    r"|worktree\.userelativepaths|rerere\.enabled|receive\.denynonfastforwards"   # the last, git init --shared's
    r"|init\.defaultbranch", re.DOTALL)
SUBMODULE_UPDATES = ("checkout", "rebase", "merge", "none")   # or a command, after a !
REF_STORES = ("files", "reftable")   # extensions.refStorage may also name a place, on another machine perhaps
# nothing fetched: a missing object is an error, which keeps the folder. The first is git 2.45's; the second, older,
# allows no protocol at all
NO_NETWORK = {"GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": ""}
NO_PROMPT = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
# a filter of the owner's own config, ``python -m MODULE``, runs in the found folder: it takes no module lying there
OWN_MODULES = {"PYTHONSAFEPATH": "1"}
# git reads the files of a repository whole: a pipe or a device there would hold it, or fill its memory. Not looked at:
# its objects (:func:`_borrowed`), its submodules (each judged on its own), what no command asked here reads
NOT_READ = ("objects", "modules", "hooks", "lfs")
# those that grow with the repository, as its logs/; refs is info/refs, a line per ref
LONG = ("index", "packed-refs", "shallow", "refs", "FETCH_HEAD")
MOST, MOST_LONG = 1 << 20, 1 << 28           # bytes: of a ref, a HEAD, a list of patterns; of one of LONG
TIMEOUT_S = 60
SMALL = 1 << 16   # bytes of a .git file or a list of alternates
STORES = 20       # how many stores of objects one may borrow from, one through the other


def elsewhere(path: str) -> bool:
    """Whether ``path`` is on another machine (``//host/share``): opening it on Windows signs in there."""
    return path.replace("\\", "/").startswith(("//", "/??/"))


def small(path: str, most: int = SMALL) -> bytes:
    """What the file ``path`` holds. OSError unless it is a plain file of ``most`` bytes or fewer: a pipe would be
    waited for and a device read for ever, by a pass nobody watches; and a link may lead git, run in another folder, to
    another file than this process (``/proc/self/cwd``)."""
    st = os.lstat(path)
    if not stat.S_ISREG(st.st_mode) or st.st_size > most:
        raise OSError(f"{path} is no small file")
    with open(path, "rb") as f:
        return f.read(most)


def _run(args: list[str], cwd: str) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, timeout=TIMEOUT_S, stdin=subprocess.DEVNULL,
                       env={**os.environ, **NO_NETWORK, **NO_PROMPT, **OWN_MODULES})
    if r.returncode:
        raise OSError(f"git {args[0]} failed")
    return os.fsdecode(r.stdout)   # a path in it is looked for on the disk: no byte of it is replaced


def ask(gitdir: str, top: str, *args: str) -> str:
    """git's answer about the repository ``gitdir``, its working tree ``top`` ('' for a bare one, or one not looked
    at), once :func:`distrust` found nothing. No lock and no index refresh: a look must not write in what it looks at.
    The working tree is always given: a ``core.worktree`` is never followed. OSError when git fails."""
    return _run(["--no-optional-locks", "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}",
                 f"--git-dir={gitdir}", f"--work-tree={top or gitdir}", *args], top or gitdir)


def _settings(config: str) -> list[tuple[str, str]]:
    """The (key, value) of the file ``config``, what it includes not read, [] when there is none. From the file system's
    root, where git finds no repository whose config it would read first."""
    if not os.path.lexists(config):
        return []
    small(config, 1 << 20)   # git reads it, once it is known to end
    listed = _run(["config", "--file", config, "--no-includes", "--null", "--list"], os.path.abspath(os.sep))
    return [(k, v) for k, _, v in (x.partition("\n") for x in listed.split("\0") if x)]


def _strange(key: str, value: str, submodule: bool) -> bool:
    if key == "extensions.refstorage":
        return value not in REF_STORES
    if key.startswith("submodule.") and key.endswith(".update"):
        return value not in SUBMODULE_UPDATES
    if key == "core.worktree":   # git writes one in each submodule's; :func:`ask` follows none
        return not submodule
    return not HARMLESS.fullmatch(key)


def printable(name: str) -> str:
    """A key or a path of a repository nobody vouched for, as a reason names it: one line, no control character."""
    return "".join(c if c.isprintable() else "?" for c in name)[:80]


def _borrowed(gitdir: str) -> bool:
    """Whether the objects of ``gitdir`` come from another machine, by their alternates or by those of one of them.
    OSError for a quoted line, whose escapes only git reads, or a list without end."""
    objects = os.path.join(gitdir, "objects")
    todo, seen = [objects], set()
    while todo:
        d = todo.pop()
        if elsewhere(d):
            return True
        if d in seen:
            continue
        seen.add(d)
        if len(seen) > STORES:
            raise OSError(f"{gitdir} borrows from more than {STORES} stores")
        try:
            lines = [os.fsdecode(x).strip() for x in small(os.path.join(d, "info", "alternates")).splitlines()]
        except FileNotFoundError:
            continue
        if any(x.startswith('"') for x in lines):
            raise OSError(f"{d}: a quoted alternate")
        todo += [x if elsewhere(x) else os.path.normpath(os.path.join(d, x)) for x in lines
                 if x and not x.startswith("#")]
    return False


def _plain(gitdir: str) -> None:
    """OSError unless all that git may read in ``gitdir`` is plain: files of a size to be what they say, folders, and no
    link, which git writes none of. By a rule and not by names: git has more files than a list would. And a symbolic ref
    names a ref: git opens whatever file it names."""
    todo = [(gitdir, "")]
    while todo:
        folder, within = todo.pop()   # within: refs or logs, '' elsewhere
        for e in os.scandir(folder):
            if folder == gitdir and e.name in NOT_READ:
                continue
            st = e.stat(follow_symlinks=False)
            if stat.S_ISDIR(st.st_mode) and not getattr(st, "st_reparse_tag", 0):   # a junction is a link
                todo.append((e.path, within or (e.name if e.name in ("refs", "logs") else "")))
                continue
            long = within == "logs" or not within and e.name in LONG
            if not stat.S_ISREG(st.st_mode) or st.st_size > (MOST_LONG if long else MOST):
                raise OSError(f"{e.path} is no plain file, or too big")
            if within == "refs" or not within and e.name == "HEAD":
                kind, _, to = small(e.path).partition(b":")
                if kind == b"ref" and not to.strip().startswith(b"refs/"):
                    raise OSError(f"{e.path} names no ref")


def distrust(gitdir: str, submodule: bool = False) -> str:
    """Why git is not to be run in the repository ``gitdir``, '' when nothing in it is out of the ordinary; read as
    data, with none of its commands started. OSError when it cannot be read."""
    if os.path.lexists(os.path.join(gitdir, "commondir")):   # git would read that one's config, not this one's
        return "a config that is another folder's (commondir)"
    _plain(gitdir)
    if _borrowed(gitdir):
        return "a list of alternates: it borrows its objects from another machine"
    found = _settings(os.path.join(gitdir, "config")) + _settings(os.path.join(gitdir, "config.worktree"))
    strange = sorted({printable(k) for k, v in found if _strange(k, v, submodule)})
    if not strange:
        return ""
    more = f" and {len(strange) - 3} more" if len(strange) > 3 else ""
    return f"a config git is not run with (it sets {', '.join(strange[:3])}{more})"


def linked(base: str, name: str) -> bool:
    """Whether the path ``name``, from ``base`` when it is relative, goes through a link: it may then lead git to
    another place than this process (:func:`small`)."""
    drive, rest = os.path.splitdrive(name)
    at = drive + os.sep if os.path.isabs(name) else base
    for part in rest.replace("\\", "/").split("/") if os.name == "nt" else rest.split("/"):
        at = os.path.join(at, part) if part else at
        if part and os.path.islink(at):
            return True
    return False


def gitdir_of(top: str) -> str:
    """The repository of the checkout ``top``: its ``.git`` folder, or the one its ``.git`` file names, read to the
    letter as git reads it: a more lenient reader takes one folder for another. OSError when it is out of the ordinary
    or goes through a link (git writes neither), names no folder here, or one on another machine."""
    dot = os.path.join(top, ".git")
    if os.path.isdir(dot) and not os.path.islink(dot):
        return dot
    text = os.fsdecode(small(dot))
    named = text.removeprefix("gitdir: ").rstrip("\r\n")
    if not text.startswith("gitdir: ") or named != named.strip() or re.search(r"[\r\n\0]", named) or elsewhere(named):
        raise OSError(f"{dot} names no repository here")
    gitdir = os.path.join(top, named)
    if linked(top, named) or not os.path.isdir(gitdir):
        raise OSError(f"{gitdir} is not there, or behind a link")
    return gitdir


def own_worktree(path: str, common: str) -> bool:
    """Whether the folder ``path`` is a linked worktree of the repository whose git folder is ``common``: its ``.git``
    is a file, and names a record there. git lists a worktree by its folder's name, whatever lies in it by now."""
    if not common:
        return False
    try:
        records = os.path.normcase(os.path.realpath(os.path.join(common, "worktrees")))
        return os.path.normcase(os.path.dirname(os.path.realpath(gitdir_of(path)))) == records
    except (OSError, ValueError):
        return False

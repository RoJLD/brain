"""What a path, or a text that names one, is to the proofs of the brain's home: the part of brain.stampguard that reads no
command (wi-brain-guard-brain-home-stamps; docs/guards.md, « The proofs of the brain's home »)."""

from __future__ import annotations

import fnmatch
import os
import re
import stat

from . import guards as g
from . import lazyre, paths

# Read whole as a proof: each folder, then in cache/ each entry (a name, or a folder of it)
FOLDERS = ("public-check", "merge-ready", "reviews/stamps")
CACHE = ("never.json", "node-clis.txt", "private-text.json", "private-ids.json", "owned-paths.json", "governor.json", "governor-app.json", "sessions-app.json",
         "yaml", "index")
KEPT = (*FOLDERS, *(f"cache/{name}" for name in CACHE))
REBUILT = ("cache/yaml", "cache/index")   # their removal only makes the next command compute them again: it passes

# What a path is to the check, the worst last: outside, a folder over the home, a folder of the home that holds a proof (the
# home, cache/, reviews/), a path the guard cannot read which may be a proof, a proof.
OUT, OVER, HOLDER, UNREAD, PROOF = range(5)
UNKNOWN = "$__unknown"   # what a call computes, as a word: a variable the check finds no value for
SEAM = "\x01"   # where a name in braces ends, before a character of a name: ${T}_list.txt


def engine(text: str) -> bool:
    """Whether a text names the engine's own writer of a stamp, for inline code instead of the command that earns it."""
    return "stamp" in text and all(re.search(rx, text) for rx in (r"\bbrain\b", r"\bstamp", r"\b(?:public|mergeready|review|mergetogether)\b"))


# --- a proof in a text (code, a substitution, a call no one could judge) -------------------------------------------------

_HOMES: dict[str, re.Pattern] = {}
NAMED = lazyre.compile(r"(?<![\w.-])(?:public-check|merge-ready|reviews[\\/]+stamps)(?![\w-]|\.\w)|"
                   r"(?<![\w.-])(?:never\.json|node-clis\.txt|private-(?:text|ids)\.json|owned-paths\.json|governor(?:-app)?\.json|sessions-app\.json)", re.I)


def home_rx() -> re.Pattern:
    """The home as a text names it: BRAIN_HOME, brain_home(), .brain, or its own path."""
    home = str(paths.brain_home())
    if home not in _HOMES:
        parts = [re.escape(p) for p in re.split(r"[\\/]+", os.path.splitdrive(os.path.abspath(home))[1]) if p]
        _HOMES[home] = re.compile(r"(?i)\bbrain_home\b(?!\s*=)(?:\s*\(\s*\))?|(?<![\w-])\.brain(?![\w-])|[\\/]"
                                  + r"[\\/]+".join(parts) + r"(?![\w-])")
    return _HOMES[home]


_PART = r"[^\\/'\"`,+()\[\]{}\s;|&<>]+"
# what follows the home in a text: a separator in the same string, or a join of the next (« '.brain' / 'cache' »)
_NEXT = lazyre.compile(rf"(?P<same>[}}]?[\"']?[\\/]+)(?!\s*[rfb]?[\"'])(?P<a>{_PART})?|"
                       rf"(?P<join>[\"'`)\]}}]*\s*(?:/|,|\+)\s*)(?P<q>[rfb]?[\"'][\\/]*)?(?P<b>{_PART})?")


def text_kind(text: str) -> int:
    """What the homes a text names lead to, the worst of them: « $HOME/.brain/$d » UNREAD, « Path.home() / '.brain' »
    HOLDER, « .brain/public-check/x » PROOF, « .brain/handover » and a text that names no home OUT."""
    return max((_parts_kind(_parts(text, m.end())) for m in home_rx().finditer(text)), default=OUT)


_JOINING = lazyre.compile(r"(?i)\b(?:join|joinpath|resolve|Path|PurePath|Combine|catfile)\s*\(")


def _joins(text: str, at: int) -> bool:
    """Whether the comma at ``at`` is between the parts of a path: in join(a, b) or [a, b].join('/'), not in « home, sha =
    '~/.brain', 'x' »."""
    for m in _JOINING.finditer(text, max(0, at - 400), at):
        depth = 0
        for c in text[m.end():at]:
            depth += (c == "(") - (c == ")")
            if depth < 0:
                break   # it closed before
        else:
            return True
    return bool(re.match(r"[^\[\]\n]*\]\s*\.join\(", text[at:at + 400]))


def concerns(text: str) -> bool:
    """Whether a text has to do with a proof: it names one, a folder that holds one, or the home and a proof's own name."""
    return text_kind(text) >= HOLDER or bool(NAMED.search(text) and home_rx().search(text))


def _parts(text: str, pos: int) -> list[str]:
    """The next two parts of the path a home at ``pos`` opens, '' for one no one can read (a name in code, a variable)."""
    parts: list[str] = []
    while len(parts) < 2 and (n := _NEXT.match(text, pos)):
        part, comma = n["a"] or n["b"], "," in (n["join"] or "")
        if n["join"] and re.match(r"[A-Za-z]:$|~", part or "") or comma and not (
                n["q"] and _joins(text, n.start("join") + n["join"].index(","))):
            break   # « Move('<home>/cache', 'C:/x') », « f(home(), x) », « home, sha = ... »: another path, another argument
        if part is None and (comma or not text[n.end():].strip(" \t\"')")):
            break   # « .brain/ »
        if part is None or n["join"] and not n["q"] or re.match(r"[$%*?@]", part):
            return [*parts, ""]
        parts.append(part.lower())
        pos = n.end()
    return parts


def _parts_kind(parts: list[str]) -> int:
    """What the first parts of a path in the home are."""
    if not parts:
        return HOLDER
    first, second = parts[0], parts[1] if len(parts) > 1 else None
    if first in ("public-check", "merge-ready"):
        return PROOF
    if first not in ("cache", "reviews"):
        return OUT if first else UNREAD
    if second is None:
        return HOLDER
    if second == "" or re.search(r"[*?$\[]", second):
        return UNREAD
    names = CACHE if first == "cache" else ("stamps",)
    return PROOF if any(second == n or second.startswith(n + ".") for n in names) else OUT


# --- a path ----------------------------------------------------------------------------------------------------------------

_DRIVES: dict[str, bool] = {}


def asked(path: str) -> bool:
    """Whether the file system may be asked about ``path``: not a network path, nor a drive letter mapped to a share (one
    that is down answers after 20 s, and a word like N:.metadata.name reads as one). Such a path is judged as written."""
    if os.name != "nt":
        return True
    drive = path[:2].lower()
    if drive[1:] != ":":
        return False
    if drive not in _DRIVES:
        own = os.path.abspath(str(paths.brain_home()))[:2].lower()
        _DRIVES[drive] = drive == own or _local_disk(drive)
    return _DRIVES[drive]


def absolute(word: str, d: str) -> str:
    """``word`` as an absolute path from the folder ``d`` (guards._path). « v:refname » is a path of the drive V: to Windows,
    which asks that drive for its folder: a word of a drive that is no local disk stays a name of ``d``."""
    word = word.replace(SEAM, "")
    if os.name == "nt" and re.match(r"[A-Za-z]:(?![\\/])", word) and not asked(word):
        word = "./" + word[2:]
    return g._path(word, d)


def top(folder: str) -> str:
    """The top git gives for ``folder``: the nearest folder, itself or over it, that holds a .git; '' when none does."""
    path = os.path.abspath(folder)
    while asked(path) and not os.path.lexists(os.path.join(path, ".git")):
        if os.path.dirname(path) == path:
            return ""
        path = os.path.dirname(path)
    return path if asked(path) else ""


def _local_disk(drive: str) -> bool:
    import ctypes  # here: a call that names another drive only
    return ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") in (2, 3, 5, 6)


def _lstat(path: str) -> os.stat_result | None:
    try:
        return os.lstat(path)
    except (OSError, ValueError):
        return None


def _is_link(st: os.stat_result | None) -> bool:
    """Whether what ``st`` tells of is a link or a junction."""
    return st is not None and (stat.S_ISLNK(st.st_mode) or
                               getattr(st, "st_reparse_tag", 0) == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 1))


class Home:
    """The proofs of this machine's home, and what a path is to them, told with few system calls: a word of every call of
    a session comes here, and resolving a path costs about 0.5 ms on Windows, an lstat 0.02. A path is resolved only when
    it may lead elsewhere than it says: a part of it is a link, a junction or an 8.3 name."""

    def __init__(self):
        self.path = os.path.normcase(os.path.abspath(paths.brain_home()))
        try:
            st = os.stat(self.path)
            self.id = (st.st_dev, st.st_ino)
        except (OSError, ValueError):
            self.id = None
        self.states: dict[str, str] = {}
        self.kinds: dict[str, int] = {}
        self.real, self._kept = "", []

    def kept(self) -> list[str]:
        """The proofs as the file system resolves them, each by its own name and through the home's."""
        if not self._kept:
            self.real, out = g._real(self.path), set()
            for k in KEPT:
                path, links = self.real, False
                for part in k.split("/"):
                    path = os.path.join(path, part)
                    links = links or _is_link(_lstat(path))
                out |= {os.path.normcase(path)} | ({g._real(path)} if links else set())
            self._kept = sorted(out)
        return self._kept

    def _state(self, path: str) -> str:
        """« home » when ``path`` or a folder over it is the home, « link » when a part of it is another place's name, else
        '' (each folder asked once per call)."""
        chain, out = [], ""
        while len(chain) < 200:
            if path in self.states:
                out = self.states[path]
                break
            chain.append(path)
            st, over = _lstat(path), os.path.dirname(path)
            if st is not None and (st.st_dev, st.st_ino) == self.id:
                out = "home"
            elif re.search(r"~\d", os.path.basename(path)) or _is_link(st):
                out = "link"
            if out or over == path:
                break
            path = over
        self.states.update(dict.fromkeys(chain, out))
        return out

    def kind(self, path: str) -> int:
        """What ``path`` (absolute, as a program opens it) is to the proofs."""
        try:
            path = os.path.abspath(path)
            low = os.path.normcase(path)
            if low not in self.kinds:
                self.kinds[low] = self._kind(path, low)
            return self.kinds[low]
        except (OSError, ValueError):   # a character no file name holds: no program opens it either
            return OUT

    def _kind(self, path: str, low: str) -> int:
        inside, over = g._under(low, self.path), g._under(self.path, low)
        if not asked(low):
            return self._place(low) if inside or over else OUT
        if not (inside or over or self._state(low)):
            return OUT
        return self._place(g._real(path))

    def _place(self, real: str) -> int:
        kept = self.kept()
        if any(g._under(real, k) or (os.path.splitext(k)[1] and real.startswith(k + ".")) for k in kept):
            return PROOF   # NAME.tmp beside a file too: written there to replace it
        if any(g._under(k, real) for k in kept):
            return HOLDER if g._under(real, self.real) else OVER
        return OVER if g._under(self.real, real) else OUT

    def inside(self, path: str) -> bool:
        """Whether ``path`` is the home or in it."""
        self.kept()
        return g._under(g._real(path), self.real)

    def rebuilt(self, path: str) -> bool:
        """Whether ``path`` is one of the caches (or in one) whose removal costs a computation and lifts nothing."""
        self.kept()
        real = g._real(path)
        return any(g._under(real, os.path.normcase(os.path.join(self.real, *k.split("/")))) for k in REBUILT)

    def beside(self, folder: str, start: str, rest: str) -> bool:
        """Whether a name that opens with ``start`` in ``folder`` (the home, reviews/ or cache/), then goes on with what no one can
        read, then ``rest``, is no proof: none opens so (x.json.bak-$(date)). One computed whole is a review's packet when it holds
        a file that is no stamp (reviews/$SHA/review.md): a stamp is a .json there, and has no extension in public-check/."""
        kept, real, start = self.kept(), g._real(folder), os.path.normcase(start)
        if re.search(r"[*?\[]", folder + start):
            return False
        if not start:
            return real == os.path.normcase(os.path.join(self.real, "reviews")) and bool(re.fullmatch(r"(?:[\\/][\w.-]*\w)*[\\/][\w.-]*\.\w+", rest)) and \
                not re.search(r"(?i)\.json$|^[\\/]stamps\b", rest)
        names = {os.path.relpath(k, real).split(os.sep)[0] for k in kept if g._under(k, real) and k != real}
        plain = start.rstrip(". ") if os.name == "nt" else start   # Windows drops them: « cache. » is cache
        return bool(names) and not any(n.startswith(plain) or start.startswith(f"{n}:") or os.path.splitext(n)[1] and start.startswith(f"{n}.") for n in names)

    def globbed(self, path: str, dots: bool = True) -> int:
        """What a glob may name: compared with each proof part by part, then with the folders over it. Without ``dots`` (bash),
        a part that does not open with a dot names nothing that does: ~/* is not ~/.brain."""
        path = os.path.abspath(path)
        if (cut := re.search(r"[^\\/]*[*?\[]", path)) and asked(path):   # the folder before it, by its own name: a link, an 8.3 one
            path = os.path.join(g._real(path[:cut.start()]), path[cut.start():])
        parts, best = re.split(r"[\\/]+", os.path.normcase(path)), OUT
        for k in self.kept():
            own = re.split(r"[\\/]+", k)
            if all(fnmatch.fnmatchcase(a, b) and (dots or a[:1] != "." or b[:1] == ".") for a, b in zip(own, parts, strict=False)):
                deep = len(re.split(r"[\\/]+", self.real))
                best = max(best, PROOF if len(own) <= len(parts) else HOLDER if len(parts) >= deep else OVER)
        return best

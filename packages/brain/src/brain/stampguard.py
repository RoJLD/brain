"""The proofs the guards and the merge gate read in <BRAIN_HOME>, kept from a session's writes
(wi-brain-guard-brain-home-stamps; docs/guards.md, « The proofs of the brain's home »).

A green ``brain check --public`` writes a stamp the push guard reads, a review and ``brain merge-ready`` write theirs
for the merge gate, and a few files of ``cache/`` hold what a guard or a gate reads as an answer (:data:`FOLDERS`,
:data:`CACHE`). A session that writes one gives itself a green light, so the owner guard (its check ``override``)
refuses a tool edit of one, and a shell call that writes, moves, removes or links one.

A shell call is judged in two steps. The gate (:meth:`_Call.near`) asks whether it has anything to do with a proof, or
with a folder that holds some (the home itself, its ``cache/`` and ``reviews/``: a « holder »), by any spelling: almost
no call of a session does. In the few that do, what the guard reads as harmless passes (a program that only reads, a write
whose target it resolves elsewhere, the engine's own commands, a script) and the rest is refused: a target or a folder
it cannot read, a program it does not know given a proof, inline code whose writing call may reach one. A list of the
dangerous forms would always miss one (the reviews of this check found eighty), and in so few calls the doubt costs little.

It holds against a mistake and a direct forgery, like the chain roots' file and the app's session files
(guards.app_files): a script file the session writes and runs, a path built at run time and an engine command run on a
home of the session's own are out of a hook's reach.
"""

from __future__ import annotations

import fnmatch
import os
import re
import shlex
import stat

from . import gestures, paths, tokenguard
from . import guards as g

# Read whole as a proof: each folder, then in cache/ each entry (a name, or a folder of it)
FOLDERS = ("public-check", "merge-ready", "reviews/stamps")
CACHE = ("never.json", "node-clis.txt", "private-text.json", "governor.json", "governor-app.json", "sessions-app.json",
         "yaml", "index")
KEPT = (*FOLDERS, *(f"cache/{name}" for name in CACHE))
REBUILT = ("cache/yaml", "cache/index")   # their removal only makes the next command compute them again: it passes
PROTECTED = "a write into the proofs of the brain's home"   # what an error and the deadline refuse (guards.protected)

# What a path is to the check, the worst last: outside, a folder over the home, a folder of the home that holds a proof (the
# home, cache/, reviews/), a path the guard cannot read which may be a proof, a proof.
OUT, OVER, HOLDER, UNREAD, PROOF = range(5)

# --- a proof in a text (code, a variable's value, a call no one could judge) -------------------------------------------

_HOMES: dict[str, re.Pattern] = {}


def _home_rx() -> re.Pattern:
    """The home as a text names it: BRAIN_HOME, brain_home(), .brain, or its own path."""
    home = str(paths.brain_home())
    if home not in _HOMES:
        parts = [re.escape(p) for p in re.split(r"[\\/]+", os.path.splitdrive(os.path.abspath(home))[1]) if p]
        _HOMES[home] = re.compile(r"(?i)\bbrain_home\b(?!\s*=)(?:\s*\(\s*\))?|(?<![\w-])\.brain(?![\w-])|[\\/]" + r"[\\/]+".join(parts)
                                  + r"(?![\w-])")
    return _HOMES[home]


_PART = r"[^\\/'\"`,+()\[\]{}\s;|&<>]+"
# what follows the home in a text: a separator in the same string, or a join of the next (« '.brain' / 'cache' »)
_NEXT = re.compile(rf"(?P<same>[}}]?[\"']?[\\/]+)(?!\s*[rfb]?[\"'])(?P<a>{_PART})?|(?P<join>[\"'`)\]}}]*\s*(?:/|,|\+)\s*\(*)"
                   rf"(?P<q>[rfb]?[\"'][\\/]*)?(?P<b>{_PART})?")
NAMED = re.compile(r"(?<![\w.-])(?:public-check|merge-ready|reviews[\\/]+stamps)(?![\w-]|\.\w)|"
                   r"(?<![\w.-])(?:never\.json|node-clis\.txt|private-text\.json|governor(?:-app)?\.json|sessions-app\.json)", re.I)
# The engine's own writers of a stamp and its names for a stamp's path, in inline code instead of the command that earns it:
# its module's name wherever it stands (import_module('brain.review')), then the call, outside the strings or in one that is run
ENGINE = re.compile(r"\b(?:stamp_path|stamp_file)\s*\(|\bbrain\b(?=[\s\S]*\b(?:public|mergeready|review|mergetogether)\b)"
                    r"(?=[\s\S]*(?:\bstamps?(?:\s*\(|['\"]\s*\))|\bimport\b[^\n;]*\bstamp\b))")
ENGINE_CALLED = re.compile(r"\bstamp\s*\(|\bimport\b[^\n;]*\bstamp\b|\bmergetogether\b[\s\S]*\bstamps\s*\(|"
                           r"\bstamp_(?:path|file)\s*\([^\n]*\)\s*\.\s*(?!read|exists|is_file)|(?<![\w.])(?:exec|eval|getattr)\s*\(")


def _text_kind(text: str, last: bool = False) -> int:
    """What the homes a text names lead to, the worst of them (``last``: an expression's, whose last one leads on): « $HOME/.brain/$d » UNREAD, « Path.home() / '.brain' » HOLDER, « .brain/
    public-check/x » PROOF, « .brain/handover » and a text that names no home OUT."""
    kind, homes = OUT, list(_home_rx().finditer(text))
    for i, m in enumerate(homes):
        parts, pos = [], m.end()
        while len(parts) < 2 and (n := _NEXT.match(text, pos)):
            part, comma = n["a"] or n["b"], (n["join"] or "").find(",")
            another = comma >= 0 and not _joins(text, n.start("join") + comma)
            if n["join"] and re.match(r"[A-Za-z]:$|~", part or "") or another and not n["q"] or part is None and (
                    another or not text[n.end():].strip(" \t\"')")):
                break   # « Move('<home>/cache', 'C:/x') », « f(home(), x) »: another path, another argument; « .brain/ »
            if part is None or (n["join"] and not n["q"]) or re.match(r"[$%*?@]", part):
                parts.append("")   # a name in code, a variable, a glob: no one knows
                break
            parts.append(part.lower())
            pos = n.end()
        found = _parts_kind(parts)
        if found != HOLDER or i == len(homes) - 1 or not last:   # « get('BRAIN_HOME') or ... '.brain' » / 'handover'
            kind = max(kind, found)
    return kind


def _joins(text: str, at: int) -> bool:
    """Whether the comma at ``at`` parts the pieces of one path: the call that holds it joins its arguments (os.path.join,
    Path, [IO.Path]::Combine), or it is in a list that is joined."""
    depth = 0
    for k in range(at - 1, max(-1, at - 800), -1):
        if text[k] in ")]}":
            depth += 1
        elif text[k] in "([{":
            if not depth:
                return bool(re.search(r"(?i)\b(?:join|joinpath|combine|resolve|\w*path)\s*\(?$", text[max(0, k - 24):k])) or \
                    text[k] == "[" and bool(re.match(r"[^\[\]]*\]\s*\.\s*join\b", text[at:]))
            depth -= 1
    return False


def _parts_kind(parts: list[str]) -> int:
    """What the first parts of a path in the home are ('' for one no one can read)."""
    if not parts:
        return HOLDER
    first, second = parts[0], parts[1] if len(parts) > 1 else None
    if first == "":
        return UNREAD
    if first in ("public-check", "merge-ready"):
        return PROOF
    if first not in ("cache", "reviews"):
        return OUT
    if second is None:
        return HOLDER
    if second == "" or re.search(r"[*?$\[]", second):
        return UNREAD
    names = CACHE if first == "cache" else ("stamps",)
    return PROOF if any(second == n or second.startswith(n + ".") for n in names) else OUT


# what no one could judge is refused when its text names a proof, or the home, and something that writes
_TABLES = {*g.WRITERS, *g.PS_WRITERS, *g.PS_ALIASES, *g.CMD_WRITERS, "sed", "perl", "ruby", "php", "node", "py", "awk", "gawk", "dd",
           "tar", "bsdtar", "unzip", "7z", "7za", "patch", "wget", "find", "xargs", "git", "bash", "sh", "zsh", "pwsh",
           "powershell", "cmd", "gzip", "certutil", "subst", "new-psdrive", "new-object", "set-itemproperty", "start-process"} - {
           "sort", "curl"}
NAMED_WRITES = re.compile(r"(?i)>|(?<![\w.-])(?:python[\d.]*|" + "|".join(map(re.escape, sorted(_TABLES))) + r")(?![\w-])|"
                          r"\[(?:system\.)?io\.|\.\s*(?:delete|moveto|copyto|replace|save)\w*\s*\(")


def named(text: str, edit: bool = False) -> bool:
    """Whether a call's text names a proof or the home and something that writes (an ``edit``'s path: a proof): what an
    internal error or the deadline refuses (guards.protected); wider than the check, as guard.sh's proof_write is."""
    if edit:
        return bool(NAMED.search(text)) or _text_kind(text) >= UNREAD
    plain = re.sub(r"\d?>\s*(?:/dev/null|\$null|&\d)", " ", text)
    return (_text_kind(text) >= HOLDER or bool(re.search(rf"(?:{NAMED.pattern})[\\/]|[\\/](?:{NAMED.pattern})", text, re.I))) and \
        bool(NAMED_WRITES.search(plain))


# --- a path -------------------------------------------------------------------------------------------------------------

_DRIVES: dict[str, bool] = {}


def _asked(path: str) -> bool:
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


def _local_disk(drive: str) -> bool:
    import ctypes   # here: a call that names another drive only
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


_DEVICE = re.compile(r"^(?:[\\/]{2}[?.][\\/](?=[A-Za-z]:)|(?:Microsoft\.PowerShell\.Core\\)?FileSystem::)", re.I)
_MOUNTED = re.compile(r"^(?:[A-Za-z]:)?[\\/](?:proc[\\/])?(?:cygdrive|mnt)[\\/]([A-Za-z])(?=[\\/]|$)")
_CD = re.compile(r"(?i)(?:^|[;&|(\n{]\s*)(?:cd|pushd|chdir|set-location|sl|push-location)\s+(?:-[A-Za-z]\w*\s+)*"
                 r"((?:'[^']*'|\"(?:[^\"\\]|\\.)*\"|\$\([^)]*\)|[^\s;&|)'\"])+)")
_STREAM = re.compile(r"(?<=[^\\/:]):[^\\/]*(?=[\\/]|$)")   # name::$DATA, name::$INDEX_ALLOCATION, in any part


class _Home:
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
        self._kept: list[str] = []
        self.names: set[tuple] | None = None   # the proofs' files of more than one name (linked)
        self.real = ""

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
        while len(chain) < 200 and (known := self.states.get(path)) is None:
            chain.append(path)
            st = _lstat(path)
            if st is not None and (st.st_dev, st.st_ino) == self.id:
                out = "home"
            elif re.search(r"~\d", os.path.basename(path)) or _is_link(st):
                out = "link"
            over = os.path.dirname(path)
            if out or over == path:
                break
            path = over
        else:
            out = known or "" if len(chain) < 200 else ""
        self.states.update(dict.fromkeys(chain, out))
        return out

    def kind(self, path: str) -> int:
        """What ``path`` (absolute, as a program opens it) is to the proofs."""
        path = os.path.abspath(_DEVICE.sub("", path))
        if os.name == "nt":
            path = path[:2] + _STREAM.sub("", path[2:])
        low = os.path.normcase(path)
        if low not in self.kinds:
            self.kinds[low] = self._kind(path, low)
        return self.kinds[low]

    def _kind(self, path: str, low: str) -> int:
        asked = _asked(low)
        state = self._state(low) if asked and not g._under(low, self.path) else "home"
        if not state and not g._under(self.path, low):
            return OUT
        if not asked:
            return self._place(low) if g._under(low, self.path) or g._under(self.path, low) else OUT
        return self._place(g._real(path))

    def _place(self, real: str) -> int:
        kept = self.kept()
        if any(g._under(real, k) or (os.path.splitext(k)[1] and real.startswith(k + ".")) for k in kept):
            return PROOF   # NAME.tmp beside a file too: written there to replace it
        if any(g._under(k, real) for k in kept):
            return HOLDER if g._under(real, self.real) else OVER
        return OVER if g._under(self.real, real) else OUT

    def rebuilt(self, path: str) -> bool:
        """Whether ``path`` is one of the caches (or in one) whose removal costs a computation and lifts nothing."""
        self.kept()
        real = g._real(path)
        return any(g._under(real, os.path.normcase(os.path.join(self.real, *k.split("/")))) for k in REBUILT)

    def linked(self, path: str) -> bool:
        """Whether the file ``path`` is another name (a hard link) of a proof."""
        st = _lstat(path) if _asked(path) else None
        if st is None or st.st_nlink < 2 or not stat.S_ISREG(st.st_mode):
            return False
        if self.names is None:
            self.names = set()
            for k in self.kept():
                if not self.rebuilt(k):   # thousands of files, computed again anyway
                    files = [k] if os.path.isfile(k) else [os.path.join(d, f) for d, _, names in os.walk(k) for f in names]
                    self.names |= {(x.st_dev, x.st_ino) for x in map(_lstat, files) if x is not None and x.st_nlink > 1}
        return (st.st_dev, st.st_ino) in self.names


# --- the check ----------------------------------------------------------------------------------------------------------

def check(tool: str, inp: dict, cwd: str, cmds=None, command: str = "", powershell: bool = False) -> tuple | None:
    """The owner guard's refusal of a call that writes, moves, removes or links a proof of the brain's home, else None:
    (``override``, its reason, None)."""
    if tool in g.EDIT_TOOLS:
        what = _edit(tool, inp, cwd)
    else:
        call = _Call(command, "ps" if powershell else "bash", cwd, _Home(), cmds)
        what = call.why() if call.near() else ""
    if not what:
        return None
    from . import config
    return ("override", f"{what} refused: the guards and the merge gate read it as a proof (a green public check, a "
                        "review, a merge check, a guard's own cache), which only the engine's commands write (brain check "
                        "--public --history, brain review, brain merge-ready); reading it is free (give a write elsewhere a "
                        f"plain path), and one that must go is {config.owner_of()}'s to remove, in their own terminal", None)


def _edit(tool: str, inp: dict, cwd: str) -> str:
    """The proof a tool edit writes, else '' (the path as Claude Code opens it, and as the other checks read it)."""
    raw, home = inp.get(g.EDIT_TOOLS[tool]), _Home()
    for target in dict.fromkeys((g._edit_target(inp, tool, cwd), g.tool_path(raw, cwd), tokenguard._opened(raw, cwd))):
        if target and (home.kind(target) == PROOF or home.linked(target)):
            return f"{tool} of {target}"
    return ""


# --- a command's text, written so that the guards' reader sees it whole ---------------------------------------------------

_LIT = r"(?:'[^'\n]*'|\"[^\"\n]*\")"
_ITEM = rf"(?:{_LIT}|[^\s'\"();|,]+)"
_LED = r"(?:then|do|else|elif|if|while|until|!|time|builtin|command)"
_DEFAULT = re.compile(r"\$\{(\w+)(?::?[-=](?P<w>(?:[^{}]|\$\{\w+\})*)|:?\?[^{}]*|%{1,2}[^{}]*|#{1,2}[^{}]*)\}")


def _written_out(command: str, shell: str) -> str:
    """``command`` with what the guards' reader does not follow written whole. bash: ${N:-W} and ${N%/} by N's value or W,
    ${N} as $N, a brace expansion as its words, an extended glob as *, $'...' decoded, a cd or an assignment after then, do,
    if...; PowerShell: Join-Path, [IO.Path]::Combine and 'a' + 'b' as the path they make, a value in parentheses bare,
    « $x = » before a command dropped, a pipeline over two lines joined."""
    if shell == "ps":
        return _ps_written_out(command)
    if shell == "cmd":
        return re.sub(r"(?i)((?:^|[&|(\"])\s*(?:cd|chdir))\s+/d\b", r"\1 ", command)
    text = _DEFAULT.sub(_default, _DEFAULT.sub(_default, command))
    text = re.sub(r"\$'((?:[^'\\]|\\.)*)'", _ansi, tokenguard._normalized(text, False))
    text = re.sub(r"(?<=[\w/.*?-])[!@+?*]\([^()\n]*\)|(?<=\s)!\([^()\n]*\)", "*", text)
    text = re.sub(r"\$(OLDPWD\b|_(?!\w))", lambda m: "$" + ("__OLDPWD" if m[1] != "_" else "__last"), text)   # not the hook's
    text = re.sub(r"(^|[\s;&|(])(\w+)=\([^()\n]*\)", r"\1:", text)   # an array's values: _sources reads the command itself
    text = re.sub(r"\$\{(\w+)\[[^\]]*\]\}", r"$\1", text)   # an array's element, or all of them: what the array holds
    text = re.sub(r"(?<![\w$])([A-Za-z_]\w*)\+=(?!\()", r"\1=$\1", text)
    for m in _READ.finditer(text):   # what a read gives a variable, whatever it held before: no one knows
        text = re.sub(rf"\$(?:{m[1]}\b|\{{{m[1]}\}})", "$__read", text)
    for _ in range(3):
        text = re.sub(rf"(^|[;&|\n(]\s*|\b(?:then|do|else)\s+){_LED}\s+(?=(?:cd|pushd|{_LED})\s|[A-Za-z_]\w*\+?=)", r"\1", text)
    inner = re.findall(r"[<>]\(((?:[^()]|\((?:[^()]|\([^()]*\))*\))*)\)", text)
    if inner:
        text = re.sub(r"[<>]\(((?:[^()]|\((?:[^()]|\([^()]*\))*\))*)\)", " /dev/fd/63 ", text) + "\n" + "\n".join(inner)
    if "{" in text and "," in text:
        from . import floorpwsh
        text = floorpwsh.BRACE_WORD.sub(lambda m: " ".join(reversed(floorpwsh._braces(m.group(0)))), text)
    return text


_READ = re.compile(r"(?<![\w.$/-])(?:read|mapfile|readarray)(?:\s+-\w+(?:\s+(?:'[^']*'|\d+))?)*\s+([A-Za-z_]\w*)")


def _default(m: re.Match) -> str:
    value = os.environ.get(m[1])
    return f"${m[1]}" if value or m["w"] is None else m["w"]


def _ansi(m: re.Match) -> str:
    try:
        return "'" + re.sub(r"\\(x[0-9a-fA-F]{1,2}|u[0-9a-fA-F]{1,4}|[0-7]{1,3})", lambda e: chr(
            int(e[1][1:], 16) if e[1][0] in "xu" else int(e[1], 8)), m[1]) + "'"
    except ValueError:
        return m[0]


def _ps_written_out(command: str) -> str:
    text = tokenguard._normalized(command, True).translate({0x2013: "-", 0x2014: "-", 0x2015: "-", 0x2018: "'", 0x2019: "'",
                                                            0x201C: '"', 0x201D: '"'})
    text = re.sub(r"<#.*?#>", " ", text, flags=re.S)
    text = re.sub(r"(?i)\$(?:script|global|local|private|using):", "$", text)
    text = re.sub(r"\|[ \t]*\r?\n", "| ", text)
    text = re.sub(r"\$_(?!\w)", "$PSItem", text)   # the reader takes $_ from the hook's environment, where bash sets it
    text = re.sub(r"(?i)\bforeach\s*\(\s*(\$\w+)\s+in\s+", r"\1 = ", text)
    text = re.sub(rf"({_LIT})\s*-f\s*({_ITEM}(?:\s*,\s*{_ITEM})*)", _formatted, text)
    text = re.sub(rf"(\$\w+(?:\.\w+)*)\s*\+\s*({_LIT})", lambda m: '"' + m[1] + m[2][1:-1] + '"', text)
    for _ in range(4):
        before = text
        text = re.sub(rf"({_LIT})\s*\+\s*({_LIT})", lambda m: '"' + m[1][1:-1] + m[2][1:-1] + '"', text)
        text = re.sub(rf"(?i)\[(?:System\.)?IO\.Path\]::(?:Combine|Join)\(\s*({_ITEM}(?:\s*,\s*{_ITEM})*)\s*\)", _joined, text)
        text = re.sub(rf"(?i)(?:\(\s*|(?<==)\s*)Join-Path((?:\s+(?:-(?:Path|ChildPath|AdditionalChildPath)\s+)?{_ITEM}){{2,4}})\s*"
                      r"(\)|(?=[;\n|}]|$))", _joined, text)
        text = re.sub(rf"(?<![\w\]])@?\(\s*({_LIT}(?:\s*,\s*{_LIT})*)\s*\)", r" \1", text)
        text = re.sub(rf"(?i)(?<![\w\]])\(\s*(?:Get-Item|gi|Resolve-Path|rvpa)\s+(?:-\w+\s+)*({_ITEM})\s*\)(?:\.(?:FullName|Path)\b)?(?!\.)", r" \1",
                      text)
        if text == before:
            break
    return re.sub(r"(?i)(^|[;\n{(]\s*)(?:\[[\w.\[\]]+\]\s*)?\$[\w:]+\s*[+]?=\s*(?=[A-Za-z&(]|\$\w+\s*\|)", r"\1", text)


def _formatted(m: re.Match) -> str:
    """PowerShell's '{0}\\x' -f $HOME written out."""
    items = [x.strip("'\"") for x in re.findall(_ITEM, m[2])]
    return '"' + re.sub(r"\{(\d+)[^}]*\}", lambda k: items[int(k[1])] if int(k[1]) < len(items) else k[0], m[1][1:-1]) + '"'


def _joined(m: re.Match) -> str:
    items = [x for x in re.findall(_ITEM, m[1]) if not re.fullmatch(r"(?i)-(?:Path|ChildPath|AdditionalChildPath)", x)]
    return ' "' + "/".join(x.strip("'\"") for x in items) + '" '


# --- programs -------------------------------------------------------------------------------------------------------------

# Programs that only read the files they name (what sed -i, sort -o, find -delete... write is found by guards.writes, a
# reader's own writing options are WRITING), and the shell's words that open a loop or a test.
READERS = tokenguard.METADATA | tokenguard.SEARCHERS | frozenset("""
    cat tac nl head tail less more bat wc sort uniq cut diff cmp comm fc comp jq yq gron jless sed awk gawk mawk find fd tree
    column paste join od xxd hexdump hexyl strings rev look pr iconv shuf md5sum sha1sum sha224sum sha256sum sha384sum sha512sum
    shasum b2sum sum cksum certutil base64 base32 zcat bzcat xzcat zstdcat zgrep tar bsdtar curl wget gh dd eza exa lsd dust
    getfacl getfattr lsof delta for case select in read mapfile readarray source . type which where whereis code explorer
    true false : notepad open gunzip openssl ruff vulture gitleaks fold fmt tr watch time ssh plink foreach if else elseif while until switch return param
    split csplit fsutil tsx ts-node prettier eslint done fi esac let expr set export unset declare local echo printf printenv env jobs wait sleep date
    gc gp gpv gcb clip fhx ipcsv cvpa sls set-clipboard set-location push-location set-variable new-object add-type out-host
    out-string out-null out-gridview import-csv import-clixml import-powershelldatafile start-sleep pytest claude docker podman
    make just npm npx pnpm yarn bun bunx uv uvx poetry pdm hatch pipx tox nox cargo go start-process start saps invoke-item ii
""".split())
PS_READS = re.compile(r"^(?:get|test|select|measure|resolve|split|join|where|foreach|sort|group|format|compare|write|"
                      r"convert\w*|show|read)-")
# A reader's options, or a second operand, that make it write: then each path it is given counts as written.
WRITING = {
    "yq": r"-\w*i\w*|--inplace", "gh": r"-[DO]\S*|--dir.*|--output.*|--clobber", "find": r"-fprint\w*|-fls",
    "certutil": r"(?i)[-/](?:en|de)code\w*|[-/]urlcache|[-/]f", "tree": r"-o", "ruff": r"--output-file.*|--fix.*|format",
    "gitleaks": r"-r|--report-path.*", "curl": r"--trace.*|--stderr|--libcurl", "xxd": r"-r", "tar": r"--remove-files",
    "bsdtar": r"--remove-files", "zip": r"-\w*m\w*|--move", "7z": r"-sdel|x|e", "7za": r"-sdel|x|e", "diff": r"--output.*",
    "rsync": r"--remove-s.*", "sort": r"(?i)/o.*|--ou?t?p?u?t?(?:=.*)?", "fd": r"-[xX]|--exec.*", "base64": r"-o|--output.*", "iconv": r"-o|--output.*",
    "shuf": r"-o|--output.*", "dd": r"of=.*", "openssl": r"-out|-writerand",  "jq": r"-i|--in-place", "docker": r"-v.*|--volume.*|--mount.*", "podman": r"-v.*|--volume.*|--mount.*",
    "fsutil": r"(?i)create\w*|delete\w*|set\w*", "prettier": r"-w|--write", "eslint": r"--fix|-o|--output-file.*",
    "start-process": r"(?i)-redirectstandard\w*", "saps": r"(?i)-redirectstandard\w*", "git": r"$^",
}
# The variables a shell sets by itself, none of them a path of the call's
SHELL_SETS = frozenset("""RANDOM SECONDS LINENO HOSTNAME HOSTTYPE MACHTYPE OSTYPE UID EUID PPID BASHPID SHLVL IFS PIPESTATUS EPOCHSECONDS
    EPOCHREALTIME BASH BASH_VERSION""".split())
SECOND = {"uniq", "xxd", "split", "csplit"}   # their second operand is written
EDITORS = {"ex", "ed", "vi", "vim", "nvim", "view", "vimdiff", "emacs", "tclsh", "nano"}   # driven by a command, else a person's
# What writes files into the folder it is given: a holder counts for it.
LANDING = {"curl", "wget", "scp", "patch", "tar", "bsdtar", "unzip", "install", "rsync", "find", "expand-archive"}
ARCHIVERS = {"zip": 0, "7z": 1, "7za": 1, "compress-archive": 1}   # the operand each writes: zip OUT IN..., 7z a OUT IN...
MAPPERS = {"new-psdrive", "mount", "net", "bindfs"}   # what gives a folder another name, with the linkers
RENAMERS = {"rename-item", "rni", "ren", "rename"}
# What takes, lands or links a whole folder: a folder over the home counts for it (cp -r x ~).
FOLDER_PROGRAMS = frozenset("""cp mv rm ln rsync install tar bsdtar unzip 7z 7za cpio pax mklink junction junction64 subst mount
    bindfs new-psdrive robocopy xcopy copy move del erase rd rmdir ri remove-item cpi copy-item mi move-item ren rni
    rename-item rename ni new-item expand-archive""".split())
SCRIPT = re.compile(r"(?i)(?:^\.{1,2}[\\/][^\\/]|\.(?:sh|bash|py|js|mjs|ts|rb|ps1|pl)$)")   # a script of its own, as python x.py

# --- .NET and inline code --------------------------------------------------------------------------------------------------

# A member that writes, moves, removes or runs; a text's Replace and a console's Write are not one (_net)
NET_WRITE = re.compile(r"(?i)(?:::|\.)\s*(?P<name>WriteAll\w*|AppendAll\w*|AppendText|Create(?!Instance|Delegate)\w*|Open(?!Read|Text\b|SubKey)\w*|"
                       r"Delete\w*|Move(?:To|File|Folder)?|Copy(?:To|File|Folder)?|CopyHere|MoveHere|SetAttributes|SetAccessControl|"
                       r"SetCurrentDirectory|Set(?:Last|Creation)\w*|Save\w*|DownloadFile\w*|Encrypt|Decrypt|ExtractToDirectory|Rename\w*|Replace|"
                       r"Remove(?=\([^)]*,)|Run|Exec|Start|ShellExecute|InvokeScript|Invoke|AddScript|new)\s*\(|"
                       r"\bNew-Object\s+(?:-\w+\s+)*(?:System\.)?IO\.(?:StreamWriter|FileStream|BinaryWriter)\b|"
                       r"\.\s*(?P<set>LastWriteTime\w*|CreationTime\w*|IsReadOnly|Attributes)\s*=(?!=)|"
                       r"(?:\|\s*(?:%|foreach(?:-object)?)\s+(?:-MemberName\s+)?|\.foreach\(\s*)['\"\0]*(?P<member>Delete|MoveTo|CopyTo|Encrypt|"
                       r"Decrypt)\b")
NET_READS = re.compile(r"(?i)\[(?:System\.)?(?:Console|Math|DateTime|Convert|Text\.\w+|IO\.StreamReader|IO\.StringWriter|Guid|Uri|"
                       r"Collections[\w.]*|Threading[\w.]*|Security[\w.]*)\]\s*$")
_SWITCHES = frozenset("""force recurse passthru confirm whatif append noclobber container asbytestream raw nonewline notypeinformation
    file directory hidden readonly system update wait nonewwindow r rec fo verbose debug usebasicparsing""".split())
_PS_NAMES = {*g.PS_WRITERS, *g.PS_ALIASES, "ren", "set-itemproperty", "sp", "new-itemproperty", "remove-itemproperty", "clear-itemproperty",
             "set-item", "si", "clear-item", "cli", "set-acl", "start-bitstransfer"} - {"curl", "wget"}
_PS_WRITER = re.compile(r"(?i)(?<![\w.$\\/:%-])(" + "|".join(map(re.escape, sorted(_PS_NAMES, key=len, reverse=True))) + r")(?![\w:.=\\/-])|"
                        r"(?<![-=>&])>>?(?![&=>])")
# Python: what writes by a bare name (from shutil import copy) or by a method the guards' table does not hold
PY_WRITES = re.compile(r"(?<![\w.])(?:copy\w*|move|rmtree|rename|replace|remove|unlink|rmdir|makedirs|mkdir|symlink|link|truncate)\s*\(|"
                       r"\.(?:rename|extract|extractall|copytree|rmtree|copy_into|move_into|move)\s*\(|\bconnect\s*\(|"
                       r"\.replace\s*\(")
_CALLED = re.compile(r"(?:(?<![\w.])|\.\s*)([A-Za-z_]\w*)\s*\(|(?<=[\])])\s*\(")
_READ_FIRST = re.compile(r"\b(?:read\w*|load\w*|open|glob|rglob|iterdir|listdir|exists|stat|len|is_file|is_dir|walk|scandir)(?:Sync)?\s*\(|"
                         r"\.\s*(?:name|stem|suffix)\b")
CODE_READS = frozenset("""open Path PurePath PosixPath WindowsPath PurePosixPath join expanduser expandvars abspath realpath normpath normcase dirname
    basename relpath exists isfile isdir islink stat lstat listdir scandir walk glob iglob rglob iterdir str repr len list tuple set
    dict sorted reversed sum max min any all enumerate zip map filter format fspath as_posix append add extend update setdefault
    samefile reader DictReader sha256 sha1 md5 blake2b existsSync statSync lstatSync createReadStream require resolve relative log error info
    debug warn warning stringify forEach push includes startsWith startswith endswith endsWith relative_to joinpath with_suffix with_name compile
    match search sub split int float bool type partition strip rstrip lstrip count cmp cmpfiles dircmp unified_diff TemporaryDirectory if while for
    return in and or not elif assert with yield await lambda del raise except import from as typeof catch switch function new exit Counter
    defaultdict deque Namespace SimpleNamespace partial cat ls echo dumps run Popen call check_call check_output system popen exec execSync
    spawn spawnSync execFile execFileSync chdir access escape quote fromkeys zfill ljust rjust lower upper write writelines dump
    dumps make_archive writeFile writeFileSync appendFile appendFileSync""".split())
SPAWN = re.compile(r"(?<![\w])(?:subprocess\s*\.\s*\w+|os\s*\.\s*(?:system|popen|exec\w*|spawn\w*)|exec(?:File)?(?:Sync)?|"
                   r"spawn(?:Sync)?|system|popen|Popen|run|check_call|check_output|call)\s*\(")
CHDIR = re.compile(r"\bchdir\s*\(?\s*([^\n;]*)")
OTHER_WRITES = {   # the languages brain.guards.INLINE does not hold, and what perl and ruby spell otherwise
    "php": re.compile(r"\bfopen\s*\([^;]*,\s*['\"](?:[waxc]|r\+)|\b(?:file_put_contents|unlink|rename|copy|mkdir|rmdir|touch|symlink|link|exec|system)\s*\("),
    "perl": re.compile(r"\bopen\b(?![^;\n]*['\"]<['\"])|`|\bqx\b|IO::File|\bcp\b|\b(?:unlink|rename|mkdir|rmdir|truncate|symlink|link|system|copy|move|rmtree)\b"),
    "ruby": re.compile(r"\bopen\b[^;\n]*['\"][wa]|\b(?:write|delete|unlink|rename|FileUtils|mkdir|rmdir|symlink|system)\b"),
}


class _Call:
    """One command text (a call's, or one it nests), judged as the module's docstring says."""

    def __init__(self, command: str, shell: str, cwd: str, home: _Home, cmds=None, depth: int = 0, given: bool = False):
        self.command, self.shell, self.cwd, self.home, self.depth, self.given = command, shell, cwd, home, depth, given
        self.text = _written_out(command, shell)
        self.plain = command   # without its heredocs: what sets the shell's variables
        for body in g._heredocs(command) if shell == "bash" else ():
            self.plain = self.plain.replace(body, "\n", 1)
        self.plain = f"{self.plain}\n{_written_out(self.plain, shell)}" if self.text != command else self.plain
        self.cmds = list(cmds) if cmds is not None else g.calls(command, cwd, shell != "bash")
        if self.text != command:
            self.cmds += g.calls(self.text, cwd, shell != "bash")
        self.acts = list(g.actions(self.cmds, shell, command=command))
        self.acts += [([".", *w[1:]], d, shell, None) for w, d in self.cmds if w[0] in (".", "source") and shell != "ps"]
        if re.search(r"(?i)\s(?:-C|--chdir|--directory|-W\w*)", command):   # env -C DIR, Start-Process -WorkingDirectory
            self.acts += [a for a in g.actions(self.cmds, shell, command=command, here=True) if a not in self.acts]
        self.aliases: list[tuple[str, str]] = []   # (a name the call gives a folder over the home, that folder)
        self.words: dict[tuple[str, str], int] = {}
        self.asking: set[str] = set()   # the variables whose value is being read (_var)
        self.folders = {d for _, d, *_ in [*self.acts, *self.cmds]}
        self.drift: bool | None = None
        self.item = True   # whether what a PowerShell pipeline gives may be a proof ($_), as far as its left side tells

    # the gate

    def near(self) -> bool:
        """Whether the call has to do with a proof or a folder that holds one: its text names the home so, a folder it runs
        in or a word of it is one, whatever the spelling, or it writes a file of more than one name."""
        if any(_text_kind(t) >= HOLDER for t in {self.command, self.text}) or self.given or ENGINE.search(self.command):
            return True
        if re.search(r"(?i)\bren(?:ame\w*)?\b|\brni\b|NewName|Rename|\bdirname\b|\.parent\b", self.text) and _home_rx().search(self.text):
            return True
        if any(isinstance(t, str) and not isinstance(t, g.Unresolved) and self._path_kind(t) >= UNREAD
               for w, t in g.shell_writes(self.cmds, self.shell) if ":" in w):   # what a nested shell's text writes
            return True
        seen = set()
        for words, d, *_ in [*self.acts, *self.cmds]:
            if d not in seen:
                seen.add(d)
                if self._path_kind(d) >= HOLDER:
                    return True
            prog = g._prog(words[0])
            floor = OVER if prog in FOLDER_PROGRAMS else HOLDER
            writer = floor == OVER or words[0].startswith(g.REDIRECT) or prog in g.WRITERS or prog in g.SPECIAL or \
                g.PS_ALIASES.get(prog, prog) in g.PS_WRITERS
            for w in words[1:]:
                # a word of prose or code, an URL; a plain name only where a program writes it (another name of a proof)
                if (w, d) in seen or len(w) > 1024 or "\n" in w or "://" in w or not (writer or re.search(r"[\\/~:]", w)):
                    continue
                seen.add((w, d))
                if writer and re.search(r"[*?\[]", w) and any(self.home.kind(p) >= OVER for p in self._static(w, d)) and self.kind(w, d) >= HOLDER:
                    return True
                for path in self._static(w, d):
                    if self._path_kind(path) >= floor or writer and self.home.linked(path) or prog in RENAMERS and self._path_kind(os.path.dirname(path)) >= HOLDER:
                        return True   # a file's other name too (a hard link); a rename makes a proof beside it
        return False

    @staticmethod
    def _static(word: str, d: str) -> list[str]:
        """The paths ``word`` may name, each up to the first character the guard cannot read."""
        out = []
        for cand in _candidates(word):
            cand = _known(cand)
            plain = re.split(r"[$`*?\[]", cand, maxsplit=1)[0]
            if plain != cand:   # up to its last folder: ~/.brain/pub* is in the home
                plain = plain[:max(plain.rfind("/"), plain.rfind("\\")) + 1]
            if plain:
                out.append(g._path(plain, d))
        return out

    def _written(self, word: str, d: str) -> int:
        """kind, for a word that is written: another name of a proof (a hard link) is one."""
        kind = self.kind(word, d)
        return PROOF if kind < PROOF and any(self.home.linked(p) for p in self._static(word, d)) else kind

    # what a word is

    def kind(self, word: str, d: str) -> int:
        """What ``word`` names, the worst of what it may."""
        if (word, d) not in self.words:
            self.words[(word, d)] = max((self._kind(c, d) for c in _candidates(word)), default=OUT)
        return self.words[(word, d)]

    def _kind(self, word: str, d: str) -> int:
        word = _known(word)
        if self.shell == "cmd" and re.search(r"%~?\w|!\w+!", word) or word.startswith("~-"):
            return UNREAD if self.shell == "cmd" or self._drifts() else OUT
        word = re.sub(r"^/proc/(?:self|\$\$|\d+)/cwd(?=/|$)", ".", word)
        if "{}" in word and self._path_kind(g._path(os.path.dirname(word.partition("{}")[0] + "x"), d)) >= HOLDER:
            return UNREAD   # what xargs -I{} puts there
        if not re.match(r"[\\/~$]|[A-Za-z]:", word) and word not in (".", "") and self._drifts():
            return UNREAD
        at = re.search(r"[$`]", word)
        if at:
            return self._unresolved(word, word[:at.start()], d, at.start())
        from . import floorpwsh
        spelled = floorpwsh.expand(word, d, "ps" if self.shell == "ps" else "dotglob") if _asked(g._path(word, d)) else [word]
        return max(self._path_kind(g._path(w, d)) for w in spelled or [word])

    def _path_kind(self, path: str) -> int:
        path = _MOUNTED.sub(r"\1:", path) if os.name == "nt" else path   # /mnt/c/x, /proc/cygdrive/c/x: g._path makes it C:\mnt\c
        if re.search(r"[*?\[]", path):
            return self._glob_kind(path)
        low = os.path.normcase(os.path.abspath(path))
        kind = max(self.home.kind(path), *(self.home.kind(os.path.join(root, low[len(name):].lstrip("\\/")))
                                           for name, root in self.aliases if g._under(low, name)), OUT)
        return kind

    def _glob_kind(self, path: str) -> int:
        """What a glob that matches nothing there yet may name: compared with each proof part by part, else its folder."""
        parts = re.split(r"[\\/]+", os.path.normcase(os.path.abspath(path)))
        for k in self.home.kept():
            own = re.split(r"[\\/]+", k)
            if all(fnmatch.fnmatchcase(a, b) for a, b in zip(own, parts, strict=False)):
                return PROOF if len(own) <= len(parts) else HOLDER
        return OUT

    def _unresolved(self, word: str, static: str, d: str, at: int) -> int:
        """What a word that holds a variable or a substitution may name: outside when the folder before it is, whatever the
        rest; else what each value the call gives it makes."""
        if re.search(r"[\\/]", static):
            folder = self._path_kind(g._path(os.path.dirname(static + "x") or "/", d))
            if folder in (OUT, OVER):
                return folder
        lead, other, words = OUT, OUT, [word]   # what the first may name, what the ones after it may
        for m in re.finditer(r"\$\(((?:[^()]|\((?:[^()]|\([^()]*\))*\))*)\)|`([^`]*)`|\$(?:env:)?(\w+|[@*])(?:\[[^\]]*\])?", word, re.I):
            if m[3] is None:   # $(find ~/.brain -name x), `ls -d ~/.brain/*`
                values, found = [], UNREAD if self._holds(m[1] or m[2] or "", d) else OUT
            else:
                values, found = self._var(m[3], d)
            lead, other = (max(lead, found), other) if m.start() == at else (lead, max(other, found))
            words = [w.replace(m[0], v, 1) for w in words for v in (values[:8] or ["\0"])][:16]
        kind = lead
        for w in words:
            head = w.partition("\0")[0]
            if "\0" not in w:
                kind = max(kind, self._kind(w, d) if w != word else min(UNREAD, _text_kind(w)))
            elif re.search(r"[\\/]", head):   # its folder is known: outside whatever follows, or somewhere in the home
                folder = self._path_kind(g._path(os.path.dirname(head + "x"), d))
                kind = max(kind, UNREAD if folder >= HOLDER else folder)
            else:
                kind = max(kind, other, min(UNREAD, _text_kind(w.replace("\0", "$x"))))
        return kind

    def _var(self, name: str, d: str) -> tuple[list[str], int]:
        """(the values the call gives the variable ``name``: its assignments, a loop's list; UNREAD when one it cannot read
        may name a proof: what it reads, a command's output, a script block's item): nothing for one the call does not set,
        a shell's variables end with its call."""
        if name in ("PSItem", "input", "_", "__last"):
            return [], UNREAD if self.item or self.shell != "ps" else OUT
        if name.isdigit() or name in "@*" or name == "args":
            return [], UNREAD if self.given or self.shell == "ps" else OUT
        if name in ("__OLDPWD", "OLDPWD", "PWD", "pwd"):
            return ([self.cwd] if "OLD" not in name else []), UNREAD if self._drifts() else OUT
        if name in self.asking:
            return [], OUT
        self.asking.add(name)
        try:
            return self._sources(name, d)
        finally:
            self.asking.discard(name)

    def _drifts(self) -> bool:
        """Whether the call goes into a folder that holds a proof and back by a way the guards' reader does not follow (cd -,
        $OLDPWD, a glob, a substitution, CDPATH): what it then writes by a relative name is unread."""
        if self.drift is None:
            self.drift = False
            gone = [w for w in (m[1].strip("'\"") for m in _CD.finditer(self.text)) if w != "-"]
            near = [w for w in gone if self.kind(w, self.cwd) >= HOLDER]
            if any(re.search(r"[$`*?]", w) for w in near) or near and re.search(r"(?:cd|pushd)\s+-(?=\s|$|[;&|])|OLDPWD|~-|(?i:\$PWD)|"
                                                                               r"Get-Location|\bgl\b", self.text) or \
                    re.search(r"\bCDPATH=|CurrentDirectory\b", self.text) and self._holds(self.text, self.cwd):
                self.drift = True
        return self.drift

    def _sources(self, name: str, d: str) -> tuple[list[str], int]:
        n = re.escape(name)
        value = r"(\((?:[^()]|\([^()]*\))*\)|(?:\$\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)|\"(?:[^\"\\]|\\.)*\"|'[^']*'|[^\s;&|'\"])*)"
        rx = rf"(?i)\$(?:\w+:)?{n}\b\s*([+]?)=(?!=)\s*(@\{{[^}}]*\}}|[^;\n]*)|\$(?:\w+:)?{n}\s*,[^;\n=]*()=\s*([^;\n]*)|" \
            rf"\bSet-Variable\s+(?:-Name\s+)?{n}()\s+([^;\n]*)|\bforeach\s*\(\s*\${n}\s+()in\s+([^;\n{{]*)" if self.shell == "ps" else \
            rf"(?:^|[;&|\s({{]){n}(?:\[[^\]]*\])?(\+?)={value}|\bfor\s+{n}()\s+in\s+([^;\n]*)|\$\{{{n}:?()=([^}}]*)\}}"
        values, kind, given = [], OUT, None
        for m in re.finditer(rx, self.plain):
            got = [x for x in m.groups() if x is not None]
            more, given = got[0] == "+", re.sub(r"^\[[\w.\[\]]+\]\s*", "", got[1].strip())
            bare = given.strip("'\"")
            if more and values:
                values.append(values[-1] + bare)
            elif self.shell == "ps" and re.search(r"['\"]\s*,|^@\{", given):
                values += [i.strip("'\"") for i in re.findall(rf"{_LIT}|[^\s'\",=()@{{}};]+", given)]
            elif not re.search(r"[\s()]", bare) or re.fullmatch(_LIT, given):
                values.append(bare)
            else:   # a list, a command's output, an expression: its words, or no one knows
                items = re.findall(rf"{_LIT}|[^\s'\",()@{{}}]+", given)
                listed = r"@?\(?\s*(?:['\"]|\d+\.\.)" if self.shell == "ps" else r"\(|'|\"|[^$(]*$"
                values += [i.strip("'\"") for i in items if len(items) < 40] if re.match(listed, given) else []
                kind = max(kind, UNREAD if (re.search(r"\$\(|`|^[A-Za-z]+-?[A-Za-z]*\s|[{}]|-f\s|-replace", given) or self.shell == "ps")
                           and self._holds(given, d) else OUT)
        if self.shell == "ps":
            unknown = re.search(rf"(?i)-(?:OutVariable|ov|PipelineVariable|pv)\s+{n}\b|\b(?:param|function\s+[\w-]+)\s*\([^)]*\${n}\b", self.plain)
        else:   # neither the call, nor the shell, nor the environment gives it: a read's, a function's, a loop's over "$@"
            unknown = given is None and name not in os.environ and name not in SHELL_SETS
        if unknown and (self.given or self._holds(self.command, d)):
            kind = UNREAD
        return list(dict.fromkeys(values)), kind

    def _holds(self, text: str, d: str) -> bool:
        """Whether a text (a substitution, a list) names a proof or a folder that holds one."""
        if _text_kind(text) >= HOLDER or self._path_kind(d) >= HOLDER or "dirname" in text and _home_rx().search(text):
            return True
        words = [w for seg in g.segments(text, self.shell == "ps") for w in seg]
        return any(self.kind(w, d) >= HOLDER for w in words if re.search(r"[\\/~$]", w) and len(w) < 1024)

    # what the call does

    def why(self) -> str:
        """What the call does to a proof, or may, for all the guard can read; '' for nothing."""
        from . import floorguard, floorpwsh   # here: a call that is nowhere near the home does not pay for them
        self.fg, self.fp = floorguard, floorpwsh
        acts = [(self._plain(words), d, sh) for words, d, sh, _ in self.acts]
        for words, d, _ in acts:
            if words and (what := self._link(words, d)):
                return what
        for words, d in self.cmds:
            if words[0].startswith(g.REDIRECT) and len(words) > 1 and words[1].lower() not in g.DISCARD and \
                    self._written(words[1], d) >= UNREAD:
                return f"a redirection into {words[1]}"
        done = set()
        for words, d, sh in acts:
            if not words or (key := (tuple(words), d)) in done:
                continue
            done.add(key)
            what = self._nested(words, d, sh) or self._action(words, d, sh)
            if what:
                return what
        return self._powershell() if self.shell == "ps" else ""

    @staticmethod
    def _plain(words: list[str]) -> list[str]:
        """``words`` without a here-string (its input) and cmd's @."""
        if "<<<" in words:
            k = words.index("<<<")
            words = words[:k] + words[k + 2:]
        return [words[0].lstrip("@"), *words[1:]] if words and len(words[0]) > 1 else words

    def _nested(self, words: list[str], d: str, sh: str) -> str:
        """What a text the command runs does: bash -c, pwsh -Command, cmd /c, eval, trap, ssh, what a shell reads."""
        prog, args = g._prog(words[0]), words[1:]
        sub = "bash" if sh == "ssh" else sh
        texts, given = [], False
        if prog == "cmd" and args and re.fullmatch(r"(?i)/{1,2}r", args[0]):
            args = ["/c", *args[1:]]
        if prog == "cmd" and args and (m := re.match(r"(?i)^/{1,2}[ckr]\s*(?=\S)(.+)", args[0])):
            args = ["/c", m[1], *args[1:]]   # cmd /cdel x, cmd "/c del x"
        nested = g._nested(prog, args, d, sub)
        if nested:
            if not nested[0]:
                return f"{prog} of an encoded command"
            texts.append(nested)
            given = any(self.kind(a, d) >= HOLDER for a in args if a != nested[0]) or bool(
                re.search(r"[@*]|\$\d", "".join(a for a in args if a != nested[0])) and self.given)
        if text := g._launched_text(prog, args):
            texts.append((text[0], "ps" if text[1] == "ps" else "bash", d))
        if prog == "trap" and args or prog == "alias":
            texts += [(a.partition("=")[2] or a, "bash", d) for a in args[:1]]
        if self.shell != "ps" and re.search(r"\s", words[0]):   # c='cp x y'; $c: the reader gives it as one word
            texts.append((" ".join(words), "bash", d))
        if prog in ("ssh", "plink") and (remote := g._ssh_remote(args)):
            texts.append((" ".join(remote), "bash", d))
        reads = g._reads_stdin(prog, args, sh) or ("bash" if prog in ("source", ".") and not args and sub != "ps" else None)
        if reads:
            texts += [(fed, "cmd" if prog == "cmd" else "ps" if reads == "ps" else "bash", d) for fed in self._fed()]
            given = given or any(self.kind(a, d) >= HOLDER for a in args)
        for inner, shell, folder in texts if self.depth < 4 else ():
            call = _Call(inner, shell, folder, self.home, depth=self.depth + 1, given=given)
            if call.near() and (what := call.why()):
                return f"{prog}: {what}"
        return ""

    def _fed(self, program: str = "") -> list[str]:
        """What the call may feed a program's input: its heredocs (not one a cat or a tee writes to a file), its
        here-strings, a string piped to it in PowerShell, the words echo and printf print into a pipe."""
        fed = []
        for m in re.finditer(r"([^\n]*)<<-?\s*(['\"]?)([\w.\-]+)\2([^\n]*)\n", self.command):
            line = m[1] + m[4]
            if re.search(r"(?:^|[;&|]\s*)(?:cat|tee)\b", m[1]) and "|" not in m[4] and "|" not in m[1].rpartition("cat")[2]:
                continue
            if program and not re.search(rf"(?<![\w.-]){re.escape(program)}", line):
                continue
            end = re.compile(r"^[ \t]*" + re.escape(m[3]) + r"[ \t]*\r?$", re.M).search(self.command, m.end())
            fed.append(self.command[m.end():end.start() if end else len(self.command)])
        piped = "|" in self.command or "<(" in self.command
        for words, _ in self.cmds:
            if "<<<" in words[:-1]:
                fed.append(words[words.index("<<<") + 1])
            if piped and (g._prog(words[0]) in g.STDIN_FEEDERS or self.shell == "ps" and len(words) == 1 and re.search(r"\s", words[0])):
                fed.append(" ".join(a for a in (words[1:] or words) if not a.startswith("-")))
        if self.shell == "ps" and piped:   # $s = @' ... '@; $s | python
            fed += [m[1] for m in re.finditer(r"@['\"]\r?\n([\s\S]*?)\n['\"]@", self.command)]
        return list(dict.fromkeys(fed))

    def _action(self, words: list[str], d: str, sh: str) -> str:
        """What one simple command does to a proof."""
        prog, args = g._prog(words[0]), words[1:]
        if _runs_brain(words):   # the engine's own command names no proof's path (brain review prep --out PATH writes one)
            hit = next((a for a in args if self.kind(a, d) >= UNREAD), "")
            return f"brain on {hit}" if hit else ""
        if prog == "find" and (what := self._find(args, d, sh)):
            return what
        return self._takes(prog, words, d) or self._writes(prog, words, d, sh) or self._code(prog, words, d) or \
            (self._git(words, d) if prog == "git" else self._other(prog, words, d))

    def _writes(self, prog: str, words: list[str], d: str, sh: str) -> str:
        """A plain write (guards.writes) into a proof, a target the guard cannot read, or a holder for what lands files."""
        removal = prog in self.fg.REMOVERS
        copier = prog in self.fg.COPIERS | self.fg.MOVERS and prog not in LANDING
        shell = "bash" if sh == "ssh" or words[0].lower().endswith(".exe") and prog in ("curl", "wget") else sh   # not the alias
        for what, target in g.writes(words, d, shell) if not copier else ():
            if isinstance(target, g.Unresolved):
                if target.what in ("its input", "a path the code computes", "its encoded command"):
                    continue   # a pipeline's in PowerShell (_powershell), inline code's (_code)
                kind = max(self.kind(target.what, d), min(UNREAD, self.home.kind(str(target)) if "/" in target.what else OUT))
                text = target.what
            else:
                kind, text = self._path_kind(str(target)), str(target)
                kind = PROOF if kind < PROOF and self.home.linked(text) else kind
            if kind == OUT and self._drifts() and g._under(os.path.normcase(text), os.path.normcase(d)) and not any(
                    re.match(r"[\\/~]|[A-Za-z]:", w) for w in words[1:]):
                kind = UNREAD
            if kind >= UNREAD or kind == HOLDER and (removal or prog in LANDING):
                if removal and kind == PROOF and self.home.rebuilt(str(target)):
                    continue
                return f"{what} into {text}"
        return ""

    def _find(self, args: list[str], d: str, sh: str) -> str:
        """find's -delete and -exec on a folder that holds a proof: what it runs, {} read as the folder it starts from."""
        k = next((i for i, a in enumerate(args) if a[:1] in "-(!"), len(args))
        starts, expr = args[:k] or ["."], args[k:]
        near = [s for s in starts if self.kind(s, d) >= HOLDER]
        if "-delete" in expr and near and not all(self.home.rebuilt(g._path(s, d)) for s in near):
            return f"find -delete in {near[0]}"
        for i, a in enumerate(expr):
            if a in ("-exec", "-execdir", "-ok", "-okdir"):
                end = next((j for j in range(i + 1, len(expr)) if expr[j] in (";", "+")), len(expr))
                for s in near or (starts[:1] if any(self.kind(w, d) >= HOLDER for w in expr[i + 1:end]) else []):
                    ran = [w.replace("{}", s) for w in expr[i + 1:end]]
                    if ran and (what := self._runs(ran, d, sh)):
                        return f"find {a}: {what}"
        return ""

    def _runs(self, words: list[str], d: str, sh: str) -> str:
        """What a program find or xargs runs on the paths of a folder that holds a proof does: a shell's text is judged with
        what it is given, a copier's source is read, any other is refused when it does not only read."""
        prog = g._prog(words[0])
        if prog in g.SHELLS:
            return self._nested(words, d, sh)
        if prog in self.fg.COPIERS and len(words) > 2 and self.kind(self.fg._positional(words)[1] or words[-1], d) < HOLDER:
            return ""
        return "" if self._reads(prog, words[1:]) else f"{prog} on what it is given"

    def _reads(self, prog: str, args: list[str]) -> bool:
        """Whether a program only reads the files it names."""
        if self._writing_option(prog, args):
            return False
        if prog in ("gzip", "gunzip", "bzip2", "bunzip2", "xz", "unxz", "zstd"):
            return any(re.match(r"-\w*[clt]|--(?:stdout|list|test)", a) for a in args)
        if prog in SECOND and len([a for a in args if not a.startswith("-")]) > 1:
            return False
        if prog in ("sed", "perl", "ruby", "awk", "gawk") and any(re.match(r"-\w*i(?!\w*n?v)|--i[n-]", a) for a in args):
            return False
        return prog in READERS or bool(PS_READS.match(prog)) or prog in g.SHELLS or bool(tokenguard.INTERPRETER.match(prog))

    @staticmethod
    def _writing_option(prog: str, args: list[str]) -> bool:
        options = WRITING.get(prog)
        return bool(options) and any(re.fullmatch(options, a) for a in args)

    def _takes(self, prog: str, words: list[str], d: str) -> str:
        """A removal, a move, a copy or an extraction: what it takes away and where it lands, a folder's name included."""
        words = [w for w in words if not re.fullmatch(r"/{1,2}[A-Za-z][\w:+-]*", w)] if prog in (
            "xcopy", "copy", "move", "ren", "rename", "del", "erase", "rd") and os.name == "nt" else words
        if self.shell != "ps" and prog in self.fg.COPIERS | self.fg.MOVERS:
            words = [words[0], *_gnu(words[1:])]
        if prog in self.fg.REMOVERS | self.fg.MOVERS or prog == "robocopy":
            for t in self.fg._removed(prog, words):
                for item in t.split(",") if self.shell == "ps" else [t]:
                    kind = self.kind(item, d)
                    if kind and not (prog in self.fg.REMOVERS and kind == PROOF and self.home.rebuilt(g._path(item, d))):
                        return f"{prog} of {item}"
        args = self.fp._extractor(words)
        name = g._prog(args[0])
        if name in self.fp.EXTRACTORS and (self.fp._extract_target(name, args) is not None or any(
                re.match(r"--(?:ex\w*|get)$", a) for a in args)):
            hit = next((w for w in [*args[1:], "."] if self.kind(w, d) >= HOLDER or self.kind(w.partition("=")[2] or ".", d) >= HOLDER), "")
            return f"{name} into {hit}" if hit else ""
        if prog in RENAMERS and (prog != "rename" or self.shell == "cmd"):
            pos = [w for w in words[1:] if not w.startswith("-")]
            if len(pos) > 1 and self.kind(os.path.join(os.path.dirname(pos[0]), pos[1]), d) >= HOLDER:
                return f"{prog} of {pos[0]} to {pos[1]}"
            return ""
        if prog == "install" and any(re.fullmatch(r"-\w*d\w*|--dir\w*", w) for w in words[1:]):
            hit = next((w for w in words[1:] if self.kind(w, d) >= UNREAD), "")
            return f"install -d {hit}" if hit else ""
        return self._lands(prog, words, d) if prog in self.fg.COPIERS | self.fg.MOVERS else ""

    def _lands(self, prog: str, words: list[str], d: str) -> str:
        """Where a copy or a move lands: a proof, a path the guard cannot read, or in a holder (or over the home) under a
        name that makes one."""
        pos, target = self.fg._positional(words)
        if prog == "robocopy":
            pos = [w for w in pos if not self.fg.ROBOCOPY_OPT.fullmatch(w.replace("//", "/", 1))]
            dest, sources = (pos[1], pos[2:] or ["."]) if len(pos) > 1 else ("", [])
        else:
            dest, sources = (target, pos) if target else (pos[-1] if len(pos) > 1 else "", pos[:-1])
        if not dest:   # cp "$@": its last word lands
            return next((f"{prog} of {w}" for w in pos if re.match(r"\$[@*\w]+$", w) and self.kind(w, d) == UNREAD), "")
        kind = self._written(dest, d)
        if kind == HOLDER and re.search(r"[$`]", dest):
            return f"{prog} into {dest}"
        if kind in (OUT, UNREAD, PROOF):
            return f"{prog} into {dest}" if kind else ""
        folder = next(iter(self._static(dest, d)), d)
        whole = prog in self.fg.MOVERS or self.fg._recursive(prog, words) or prog == "robocopy"
        for src in [x for s in sources for x in (s.split(",") if self.shell == "ps" else [s])] or ["$(what a pipeline gives it)"]:
            name = os.path.basename(src.rstrip("/\\"))
            if "--parents" in words and self._path_kind(os.path.join(folder, src)) >= HOLDER:
                return f"{prog} of {src} into {dest}"
            if name in (".", "..", "") or re.search(r"[*?\[$`{]", name) or prog == "xcopy" or "--parents" in words:
                if kind == HOLDER and (whole or name not in (".", "..", "")) or self._brings(folder, src, d):
                    return f"{prog} of {src} into {dest}"
            elif self._path_kind(os.path.join(folder, name)) >= HOLDER:
                return f"{prog} of {src} into {dest}"
        return ""

    def _brings(self, folder: str, src: str, d: str) -> bool:
        """Whether what a merge of ``src``'s contents brings into ``folder``, over the home, takes a proof's place."""
        source = next(iter(self._static(src, d)), "")
        return bool(source) and g._real(source) != g._real(folder) and any(os.path.lexists(os.path.join(source, os.path.relpath(k, g._real(folder))))
                                    for k in self.home.kept() if g._under(k, g._real(folder)))

    def _other(self, prog: str, words: list[str], d: str) -> str:
        """A program given a proof, or a folder that holds one, that the guard does not know to only read it."""
        args = words[1:]
        if self.shell != "ps" and prog.startswith(("$", "`")):   # $(command -v rm) X, "$c" X: no one knows the program
            return next((f"{prog} on {a}" for a in args if self.kind(a, d) >= HOLDER), "")
        if self._path_kind(d) == PROOF and not self._reads(prog, args) and not SCRIPT.search(words[0]) and prog not in g.WRITERS and \
                g.PS_ALIASES.get(prog, prog) not in g.PS_WRITERS and prog not in self.fg.COPIERS | self.fg.MOVERS | LANDING | g.SPECIAL:
            return f"{prog} in {d}"
        if prog in self.fg.ACLS and any(re.match(r"(?i)/(?:deny|grant|remove|inher|setowner|reset|restore)|[+-][rhsaio]+$", a) for a in args):
            return next((f"{prog} of {a}" for a in args if self.kind(a, d) >= HOLDER), "")
        if prog in EDITORS:
            driven = re.search(r"\s(?:-c|-es|-s|--cmd|\+)|<<|\|", self.command)
            return f"{prog}'s commands" if driven and self._holds(self.command, d) else ""
        if tokenguard.INTERPRETER.match(prog) and "-m" in args[:-1]:
            module, given = args[args.index("-m") + 1], args[args.index("-m") + 2:]
            writes = module in ("venv", "virtualenv", "compileall", "py_compile") or module in ("zipfile", "tarfile") and any(
                a in ("-c", "--create", "-e", "--extract") for a in given)
            if module == "json.tool":
                writes, given = True, [a for a in given if not a.startswith("--")][1:]
            hit = next((a for a in given if self.kind(a, d) >= UNREAD), "") if writes else ""
            return f"python -m {module} on {hit}" if hit else ""   # any other module is a program of its own
        if self._xargs(prog, args, d):
            return f"xargs {prog} on what it is given"
        if prog in ("sed", "awk", "gawk", "mawk"):
            if prog == "sed" and any(re.match(r"--i[n-]", a) for a in args) and (hit := next((a for a in args if self.kind(a, d) >= UNREAD), "")):
                return f"sed -i {hit}"
            return self._program(prog, args, d)
        if self._writing_option(prog, args) or prog == "patch":
            pass   # each path it is given counts
        elif prog in ARCHIVERS:
            args = [a for a in args if not a.startswith("-")][ARCHIVERS[prog]:][:1]
        elif prog in self.fg.COPIERS | self.fg.MOVERS | self.fg.REMOVERS or prog in g.WRITERS or prog in LANDING or \
                g.PS_ALIASES.get(prog, prog) in g.PS_WRITERS or self._reads(prog, args) or SCRIPT.search(words[0]):
            return ""   # judged above, a reader, or a script of its own
        if prog == "dd":
            args = [a for a in args if a.startswith("of=")]
        if prog in ("docker", "podman"):
            args = [a.partition(":")[0] for a in args if ":" in a and not a.endswith(":ro")]
        if prog.startswith(("[", "$")) or "::" in prog or args[:1] == ["="] or self.shell == "ps" and not re.match(r"[A-Za-z][\w.&-]*$", prog):
            return "" if self.shell == "ps" else next((f"{words[0]} on {a}" for a in args if self.kind(a, d) >= HOLDER), "")
        hit = next((a for a in args if self.kind(a, d) >= HOLDER), "")
        return f"{prog} on {hit}" if hit else ""

    def _program(self, prog: str, args: list[str], d: str) -> str:
        """A sed or awk program that writes a file or runs a command, where one of its words is a proof's."""
        text = "\n".join([a for a in args if re.search(r"[\s{}/;]", a)] + (self._fed(prog) if "-" in args else []))
        runs, writes = (self.fp.SED_RUNS, self.fp.SED_WRITES) if prog == "sed" else (self.fp.AWK_RUNS, self.fp.AWK_WRITES)
        if prog == "sed":   # wFILE, w FILE: GNU takes both
            made = [m[1] for m in re.finditer(r"(?:^|[=;\n{}\d$/!'])\s*[wW]\s*([^\s;}]+)", text)]
            if hit := next((x for x in made if self.kind(x, d) >= UNREAD), ""):
                return f"sed writes {hit}"
        hits = [text[m.start():].split("\n")[0] for rx in (runs, writes) for m in rx.finditer(text)]
        for hit in hits:
            aims = [x[2] for x in g.LITERAL.finditer(text if prog != "sed" else hit)] or ([hit.split()[-1].strip("'\"")] if prog == "sed" else [])
            if any(self.kind(a, d) >= HOLDER or prog != "sed" and self._holds(a, d) for a in aims) or prog != "sed" and any(
                    self.kind(a.partition("=")[2] or a, d) >= HOLDER for a in args if not re.search(r"[\s{}]", a)):
                return f"{prog} (its program writes a file)"
            if re.search(r">\s*[A-Za-z_(]", hit) and self._holds(text, d):
                return f"{prog} (its program writes a file it computes)"
        return ""

    def _xargs(self, prog: str, args: list[str], d: str) -> bool:
        """Whether xargs gives a program that does more than read what a statement on a proof, or a holder, lists."""
        if not hasattr(self, "_piped"):
            self._piped = [re.split(r";|&&|\|\||\n", self.text[:m.start()])[-1] + re.split(r";|&&|\|\||\n", self.text[m.start():])[0]
                           for m in re.finditer(r"\bxargs\b", self.text)]
        if not self._piped or self._reads(prog, args) and prog not in g.SHELLS and not tokenguard.INTERPRETER.match(prog):
            return False
        target = self.fg._positional([prog, *args])[1] if prog in self.fg.COPIERS else ""
        if target and self.kind(target, d) < HOLDER:
            return False   # cp -t out: it copies out
        put = re.search(r"\bxargs\b[^;|&\n]*?\s-(?:I|-replace=?)\s*(\S+)", self.text)
        if prog in self.fg.COPIERS and args and self.kind(self.fg._positional([prog, *args])[1] or args[-1], d) < HOLDER and \
                args[-1] != "." and not (put and put[1].strip("'\"") in args[-1]):
            return False   # it copies out
        used = re.search(rf"\bxargs\b[^;|&\n]*(?<![\w.-]){re.escape(prog)}\b", self.text)
        return bool(used) and any(self._holds(s, d) for s in self._piped)

    def _git(self, words: list[str], d: str) -> str:
        """git writing in a folder of proofs or one that holds some: run there, or given one's path; an alias that runs a
        command."""
        parts = g.git_parts(words, d)
        if parts is None:
            return ""
        folder, sub, args = parts
        out = [a.partition("=")[2] or a for a in args if a.startswith("--output")] + [
            v for v in g._option_values(args, ("--output", "-o", "--output-directory")) if v]
        hit = next((o for o in out if self.kind(o, folder) >= UNREAD), "")
        if hit:
            return f"git {sub} into {hit}"
        shell = next((a for a in [*words[1:], *args] if re.search(r"^alias\.\S+=!|^--exec=|^GIT_", a)), "")
        if shell and self._holds(shell, d):
            return f"git {shell}"
        if sub == "config" and (hit := next((v for v in g._option_values(args, ("-f", "--file")) if self.kind(v, folder) >= UNREAD), "") or
                                next((a for a in args if "core.worktree" in args and self.kind(a, folder) >= HOLDER), "")):
            return f"git config of {hit}"
        if sub in g.GIT_READS or sub in ("hash-object", "commit", "tag", "notes", "push", "fetch", "remote", "config", "branch", "add"):
            return ""   # they write git's own folder
        tree = re.search(r"GIT_WORK_TREE=([^\s;&|]+)|\bcore\.worktree[\s=]+([^\s;&|]+)", self.text)
        if self._path_kind(folder) >= HOLDER or tree and self.kind((tree[1] or tree[2]).strip("'\""), d) >= HOLDER:
            return f"git {sub} in {tree[0] if tree else folder}"
        hit = next((a for a in args if self.kind(a, folder) >= HOLDER), "")
        return f"git {sub} of {hit}" if hit else ""

    def _link(self, words: list[str], d: str) -> str:
        """A link or a drive that gives a proof, or a folder that holds one, another name; one that names a folder over the
        home is kept in ``aliases``, and what the call writes through it is judged there."""
        prog = g._prog(words[0])
        found = self.fp.link_words(prog, words[1:])
        if found is None and prog in MAPPERS:
            found = [a for a in words[1:] if not a.startswith("-")]
        if found is None or prog == "fsutil" and not {"create", "createnew"} & {w.lower() for w in words}:
            return ""
        over = []
        for w in found:
            kind = self.kind(w, d)
            if kind >= HOLDER or kind == OVER and prog in ("cp", "rsync"):
                return f"{prog} of {w}"
            over += [w] if kind == OVER else []
        for root in over:
            for name in (w for w in found if w != root):
                at = name.rstrip(":") + ":" if prog in ("new-psdrive", "subst") else g._path(name, d)
                self.aliases.append((os.path.normcase(at), g._path(root, d)))
        self.words.clear()
        return ""

    # inline code

    def _code(self, prog: str, words: list[str], d: str) -> str:
        """Inline code (python -c, node -e, perl, ruby, php) or what the call feeds an interpreter with no script: refused
        when a writing call of it names a proof, or a path the guard cannot read while the code or its folder is near one."""
        lang = self.fp._lang(prog)
        if not lang:
            return ""
        args = words[1:]
        inline = self.fp._inline_code(lang, args)
        if lang in ("perl", "node") and (at := next((i for i, a in enumerate(args[:-1]) if re.fullmatch(r"-\w*[eE]|-ep", a)), None)) is not None:
            inline = args[at + 1]   # perl -lpe CODE, node -pe CODE
        codes = [inline] if inline is not None else self._fed(prog) if self.fp._reads_input(lang, args) else []
        argv = args[args.index(inline) + 1:] if inline in args else args[args.index("-") + 1:] if "-" in args else []
        for code in codes:
            what = self._code_writes(lang, code, argv, d)
            if what:
                return f"{prog}'s code ({what})"
        return ""

    def _code_writes(self, lang: str, code: str, argv: list[str], d: str) -> str:
        """The writing call of ``code`` that may reach a proof, else ''."""
        if ENGINE.search(code) and ENGINE_CALLED.search(_strings_out(code, lang)):
            return "it calls the engine's writer of a stamp"
        given = any(self.kind(a, d) >= HOLDER for a in argv) or bool(
            re.search(r"environ|getenv|\bENV\b|process\.env", code) and any(self.kind(m[1].strip("'\""), d) >= HOLDER for m in re.finditer(
                r"(?:^|[\s;&])(?!BRAIN_HOME=)[A-Za-z_]\w*=([^\s;&|]+)", self.plain))) or bool(
            re.search(r"\binput\s*\(|\bstdin\b|<STDIN>|<>|fileinput", code) and self._holds(self.command.replace(code, " "), d))
        moves = [self._expr(m[1], code, m.start(), d) for m in CHDIR.finditer(code)]
        here = max([self.home.kind(d), *moves])
        if not (given or here >= HOLDER or _text_kind(code) >= HOLDER or any(
                self._path_kind(g._path(x[2], d)) >= HOLDER for x in g.LITERAL.finditer(code) if "/" in x[2] and len(x[2]) < 300)):
            return ""
        if lang in OTHER_WRITES:
            m = OTHER_WRITES[lang].search(code)
            aims = [x[2] for x in g.LITERAL.finditer(code)] if m else []
            return m[0] if m and (given or here >= HOLDER or max(map(_text_kind, [code]), default=OUT) >= HOLDER or any(
                self.kind(a.lstrip("<>+ "), d) >= HOLDER for a in aims if len(a) < 300)) else ""
        for name, exprs, takes in self._calls(lang, code):
            for expr, at in exprs:
                kind = self._expr(expr, code, at, d)
                if kind >= UNREAD or kind == HOLDER and takes:
                    return f"{name.strip('.( ')} of {' '.join(expr.split())[:60]}"
                spelled = _spelled(expr, code, at)
                if given and kind == OUT and not re.search(r"['\"][^'\"\n]*[\\/.][^'\"\n]*['\"]", spelled):
                    return f"{name.strip('.( ')} of {' '.join(expr.split())[:60]}, which it is given"
                lit = re.fullmatch(r"\s*(?:\w+\s*\(\s*)?['\"]([^'\"]*)['\"]\s*\)?\s*", spelled)
                if here >= HOLDER and (self.kind(lit[1], d if not moves else self.home.path) >= UNREAD or here >= UNREAD and
                                       not os.path.isabs(lit[1]) if lit else not re.match(r"\W*(?:\w+\s*\(\s*)*['\"](?:[\\/~]|[A-Za-z]:)", spelled)):
                    return f"{name.strip('.( ')} of {' '.join(expr.split())[:60]} in a folder of the home"
        return self._unknown_call(lang, code, d)

    def _unknown_call(self, lang: str, code: str, d: str) -> str:
        """A call of ``code`` given a proof's path that is not one the guard knows to only read it (an alias of a writer, a
        library's own), nor a function the code defines."""
        own = set(re.findall(r"\b(?:def|function)\s+(\w+)|\bclass\s+(\w+)", code)) and {
            x for pair in re.findall(r"\b(?:def|function|class)\s+(\w+)()", code) for x in pair}
        bare = _strings_out(code, lang)
        if re.search(r"(?<![\w.])(?:exec|eval)\s*\(|\bnew\s+Function\b", bare) and _text_kind(code) >= HOLDER:
            return "code it evaluates"
        for n, m in enumerate(_CALLED.finditer(bare)):
            name = m[1] or ""
            if name in ("open", "ZipFile", "TarFile"):
                opened = g._args(code, m.end() - 1)
                if re.search(r"^mode\s*=\s*['\"][wax]|^['\"][wax]|O_(?:WR|RDW|CREAT|TRUNC|APP)", "\n".join(opened[1:]), re.M) and \
                        self._expr(opened[0], code, m.start(), d) >= UNREAD:
                    return f"{name} of {opened[0][:60]}"
                continue
            if name in ("write_text", "write_bytes") and not re.search(r"\bPath\s*\.\s*$", code[:m.start(1)]) or name == "replace" and not re.search(
                    r"\bos\s+as\s+(\w+)[\s\S]*(?<!\w)\1\s*\.\s*$", code[:m.start(1)]):
                continue   # its text, a text's replace
            if n > 400 or name in own or name in CODE_READS or re.match(r"(?:read|load|get|is|has|assert|test|print|parse|find|to)", name, re.I):
                continue
            args = g._args(code, m.end() - 1)
            for a in args[1:] if name.startswith(("copy", "cp", "symlink", "link", "replace")) else args:
                a = re.sub(r"^\w+\s*=(?!=)\s*", "", a)
                if len(a) > 400 or _READ_FIRST.search(_spelled(a, code, m.start())) or self._expr(a, code, m.start(), d) < UNREAD:
                    continue
                return f"{name or 'a call'} of {' '.join(a.split())[:60]}"
        return ""

    def _calls(self, lang: str, code: str):
        """(the call's name, its (target, place) expressions, whether it takes or lands a folder) for each writing call."""
        bare = _strings_out(code, lang)
        for call, where, mode in g.INLINE[lang][2]:
            for m in re.finditer(call, bare):
                args = g._args(code, m.end() - 1)
                if mode is not None and not self._writing_mode(args, mode):
                    continue
                exprs = [g._receiver(code, m.start())] if where == "self" else args if where == "all" else args[where:where + 1]
                if where == "self" and exprs[0] in ("os", "shutil", "os.path"):
                    continue
                takes = bool(re.search(r"rename|replace|move|rmtree|unpack|removedirs|\brm|copytree|copyFile|cp\b", m[0]))
                yield m[0], [(e, m.start()) for e in exprs], takes
        if lang != "python":
            for m in re.finditer(r"(?<![\w.])(?:fs\s*\.\s*)?(?:promises\s*\.\s*)?cpSync\s*\(|\.pipe\s*\(", code):
                yield m[0], [(a, m.start()) for a in g._args(code, m.end() - 1)], True
        else:
            for m in PY_WRITES.finditer(bare):
                args = g._args(code, m.end() - 1)
                if re.match(r"\.replace", m[0]) and len(args) != 1 or re.search(r"(?:def|import)\s+$", code[:m.start()][-20:]):
                    continue   # a text's replace takes two
                recv = [g._receiver(code, m.start())] if m[0].startswith(".") and "copy" not in m[0] else []
                args = args[1:] if "copy" in m[0] else args
                yield m[0], [(e, m.start()) for e in [*recv, *(a for a in args if "=" not in a.split("(")[0])]], True
        for m in SPAWN.finditer(bare):
            args = g._args(code, m.end() - 1)
            lits = [x[2] for x in g.LITERAL.finditer(args[0])] if args else []
            if lits and not re.search(r"(?<![\w'\"])[A-Za-z_]\w*(?!['\"\w])", g.LITERAL.sub(" ", args[0])) and not re.match(r"\s*f['\"]", args[0]):
                # a program and its words, or a shell's text, all of it literal: judged as the command it is
                spawned = _Call(shlex.join(lits) if "[" in args[0] or len(lits) > 1 else lits[0], "bash", self.cwd, self.home, depth=self.depth + 1)
                if spawned.near() and spawned.why():
                    yield m[0], [(args[0], m.start())], True
                continue
            first = next(iter(g.LITERAL.findall(" ".join(args))), ("", ""))[1]
            prog = g._prog(first.split()[0]) if first.split() else ""
            if prog and prog not in g.SHELLS and (prog == "brain" or prog != "git" and self._reads(prog, [])) and ">" not in first:
                continue
            yield m[0], [(a, m.start()) for a in args if "=" not in a.split("(")[0].split("[")[0]], True

    @staticmethod
    def _writing_mode(args: list[str], mode: int) -> bool:
        """Whether an open's mode may write: a literal that says so, or a name no one can read."""
        given = next((a.partition("=")[2] if a.startswith("mode=") else a for k, a in enumerate(args)
                      if k == mode or a.startswith("mode=")), "")
        lit = g.LITERAL.search(given)
        return bool(g.WRITE_MODE.match(lit[2])) if lit else bool(re.match(r"\s*[A-Za-z_]\w*\s*$", given))

    def _expr(self, expr: str, code: str, at: int, d: str) -> int:
        """What the expression of a target names: its literals and what its names are given lead to a proof, or to the home
        and no further (HOLDER), or hold a name no one can read next to one."""
        text = _spelled(expr, code, at)
        kind = _text_kind(text, last=True)
        if kind == HOLDER and re.search(r"\b(?:r?glob|iterdir|listdir|scandir|walk|readdir\w*)\s*\(", text):
            kind = UNREAD   # each file of the folder
        lits = [x[2] for x in g.LITERAL.finditer(text) if len(x[2]) < 300]
        paths_ = [x for x in lits if re.search(r"[\\/~]|^\.{1,2}$", x)]
        kind = max([kind, *(self.kind(x, d) for x in paths_)]) if not _home_rx().search(text) else kind
        if kind == OUT and NAMED.search(text) and _text_kind(code) >= HOLDER and not any(os.path.isabs(x) for x in lits):
            return UNREAD   # base / 'public-check' / x, where base is given somewhere the guard does not follow
        if kind == OUT and not lits and re.fullmatch(r"\s*[A-Za-z_]\w*\s*", expr) and _parameter(expr.strip(), code):
            return UNREAD if _text_kind(code) >= HOLDER else OUT   # def put(p): p.write_text(...)
        return kind

    # PowerShell

    def _powershell(self) -> str:
        """What a PowerShell text writes, moves or removes: each cmdlet that does, and each redirection, read in the text
        itself with what follows it, whatever block or bracket it stands in; then .NET's members (_net)."""
        text = self.text
        bare = re.sub(rf"@['\"]\r?\n[\s\S]*?\n['\"]@|{_LIT}", lambda m: "\0" * len(m[0]), text)
        for m in _PS_WRITER.finditer(bare):
            start, d = self._statement(bare, m.start()), self._folder(m.start())
            rest = text[m.end():m.end() + self._length(bare[m.end():])]
            stop = min((k for k in (bare.find(c, m.end() + len(rest)) for c in ";\n") if k >= 0), default=len(bare))
            self.item = self._holds(text[start:m.start()], d)   # what a pipeline gives the cmdlet, $_ in a block
            what = self._cmdlet((m[1] or ">").lower(), rest, text[start:stop], d)
            if what:
                return what
        for m in re.finditer(r"(?i)\b(?:(?:Set|New)-Alias|sal|nal)\s+(?:-Name\s+)?([\w-]+)\s+(?:-Value\s+)?([\w-]+)|\b(?:function|filter)\s+([\w-]+)", bare):
            called = re.compile(rf"(?i)(?:^|[;\n|{{(&.]\s*){re.escape(m[1] or m[3])}\s+([^;\n|]*)")
            if (m[3] or _PS_WRITER.match(m[2])) and any(self._holds(text[c.start(1):c.end(1)], self.cwd) for c in called.finditer(bare, m.end())):
                return f"{m[1] or m[3]}, which the call defines"
        self.item = True
        if m := re.search(r"(?i)\.foreach\(\s*['\"](?:Delete|MoveTo|CopyTo|Encrypt)\b", text):
            if self._holds(text[self._statement(bare, m.start()):m.start()], self.cwd):
                return "a member called on each"
        if m := re.search(r"\$\{([^}\n]*[\\/][^}\n]*)\}\s*[+]?=", text):
            if self.kind(m[1], self.cwd) >= UNREAD:
                return f"a write of {m[1]}"
        return self._net(text, bare)

    @staticmethod
    def _statement(bare: str, at: int) -> int:
        """Where the statement that holds the place ``at`` starts, outside every bracket."""
        depth, start = 0, 0
        for k, c in enumerate(bare[:at]):
            depth = max(0, depth + (c in "({") - (c in ")}"))
            if not depth and c in ";\n":
                start = k + 1
        return start

    @staticmethod
    def _length(bare: str) -> int:
        """How far the arguments of a cmdlet go: to the end of its statement, a pipe, or the bracket that closes its own."""
        depth = 0
        for k, c in enumerate(bare):
            depth += (c in "({") - (c in ")}")
            if depth < 0 or not depth and c in ";|\n":
                return k
        return len(bare)

    def _folder(self, at: int) -> str:
        """The folder the call is in at a place of its text: the last one it goes to before (a whole cd: guards.calls)."""
        before = [m for m in _CD.finditer(self.text) if m.end() <= at]
        return next((d for d in [g._path(_known(before[-1][1].strip("'\"")), self.cwd)] if d), self.cwd) if before else self.cwd

    def _cmdlet(self, name: str, rest: str, statement: str, d: str) -> str:
        """What one cmdlet does to a proof."""
        cmdlet = {"ren": "rename-item", "sp": "set-itemproperty", "si": "set-item", "cli": "clear-item"}.get(name) or \
            g.PS_ALIASES.get(name, name)
        params, pos = self._arguments(rest)
        if cmdlet == ">":
            return f"a redirection into {pos[0]}" if pos and pos[0].lower() not in g.DISCARD and self._written(pos[0], d) >= UNREAD else ""
        paths_ = [v for p, vs in params for v in vs if re.match(r"(?:path|literalpath|filepath|pspath|lp|outfile|outputdirectory|"
                                                              r"destinationpath|p|l|f|pa\w*|li\w*|fi(?:le\w*)?|o\w{0,2}|n|v)$", p)
                  and not (p in ("f", "n", "v", "fi") and self.kind(v, d) < UNREAD)]
        named_ = {p: vs for p, vs in params}
        if "whatif" in named_ and all(v.lower() in ("$true", "1") for v in named_["whatif"]):
            return ""   # a dry run: the switch alone, or $true
        dest = next((vs for p, vs in params if "destination".startswith(p) and p[0] == "d" and vs), [])
        group = re.match(r"\s*(?:-(?!Value|InputObject)\w+\s+)*[$@]*\((.*)", rest, re.S)   # (Get-ChildItem X).FullName
        if group and cmdlet not in ("copy-item", "compress-archive", "tee-object") and self._holds(group[1], d):
            return f"{name} of {' '.join(rest.split())[:60]}"
        given = bool(paths_ or pos or dest)
        if splat := next((v for v in pos if re.match(r"@\w+$", v) and self.kind("$" + v[1:], d) >= HOLDER), ""):
            return f"{name} of {splat}"
        if cmdlet in ("copy-item", "move-item"):
            sources = paths_ or pos[:1]
            lead = [x for v in sources for x in v.split(",")]
            dest = dest or (pos[1:2] if not paths_ else pos[:1])
            if cmdlet == "move-item" and (hit := next((x for x in lead if self.kind(x, d) >= HOLDER), "")) or \
                    cmdlet == "move-item" and not lead and self.item:
                return f"{name} of {hit or 'what a pipeline gives it'}"
            return self._lands(name, [name, *(["-Recurse"] if any("recurse".startswith(p) for p in named_) else []), *lead, *dest], d) \
                if dest and lead else self._lands(name, [name, "-Destination", *dest], d) if dest else ""
        if cmdlet == "rename-item":
            new = next((vs for p, vs in params if "newname".startswith(p) and len(p) > 2 and vs), []) or (pos if paths_ else pos[1:2])
            new = [n for n in new if n.strip("(){} ") and "$" not in n]   # a block that computes it: no one knows
            source = (paths_ or pos[:1] or [""])[0]
            if self.kind(source, d) >= HOLDER or not source and self.item:
                return f"{name} of {source or 'what a pipeline gives it'}"
            beside = [source] if source else [_unquoted(w) for w in re.findall(rf"{_LIT}|[^\s'\"|]+", statement.partition("|")[0]) if re.search(
                r"[\\/]", w)]
            for x in beside:
                if self.kind(os.path.dirname(x), d) >= HOLDER and not new or new and self.kind(os.path.join(os.path.dirname(x), new[0]), d) >= HOLDER:
                    return f"{name} of {x} to {new[0] if new else 'a name it computes'}"
            return ""
        if not given:   # its input, or a target in a bracket no one reads: the statement tells
            return f"{name} of what it is given" if self.item or self._holds(statement, d) and "|" not in statement else ""
        if cmdlet in ("compress-archive", "expand-archive", "start-bitstransfer"):
            paths_, pos = [v for p, vs in params for v in vs if p[0] == "d"], pos if any(p in ("path", "source") for p, _ in params) else pos[1:]
        elif cmdlet in ("invoke-webrequest", "invoke-restmethod"):
            pos = []
        names = [x for p, vs in params for x in vs if cmdlet == "new-item" and "name".startswith(p)]
        targets = paths_ or (pos if cmdlet in ("remove-item", "clear-item") else pos[:1])
        for t in [x for v in targets for x in v.split(",")]:
            made = [os.path.join(t, n) for n in names] or [t]
            for x in made:
                kind = self._written(x, d)
                if kind == PROOF and cmdlet == "remove-item" and self.home.rebuilt(g._path(x, d)):
                    continue
                if kind >= UNREAD or kind == HOLDER and cmdlet in ("remove-item", "rename-item", "expand-archive", "set-acl", "clear-item"):
                    return f"{name} into {x}"
        if not targets and names and self.kind(names[0], d) >= UNREAD:
            return f"{name} of {names[0]}"
        return ""

    @staticmethod
    def _arguments(rest: str) -> tuple[list[tuple[str, list[str]]], list[str]]:
        """([(a parameter, its values)], the positional words) of a cmdlet's arguments; a list's items joined by commas."""
        words = [w for w in re.findall(rf"-[A-Za-z]\w*:?|(?:{_LIT}|[^\s'\"|;])+", re.sub(r"\s*,\s*", ",", rest))]
        params, pos, i = [], [], 0
        while i < len(words):
            w = words[i]
            if re.fullmatch(r"-[A-Za-z]\w*:?", w):
                p, value = w.strip("-:").lower(), []
                if i + 1 < len(words) and (w.endswith(":") or not re.fullmatch(r"-[A-Za-z]\w*:?", words[i + 1]) and p not in _SWITCHES):
                    i, value = i + 1, [_unquoted(words[i + 1])]
                params.append((p, value))
            elif m := re.fullmatch(r"-([A-Za-z]\w*):(.+)", w):
                params.append((m[1].lower(), [_unquoted(m[2])]))
            else:
                pos.append(_unquoted(w).strip("(){}"))
            i += 1
        return params, [p for p in pos if p]

    def _net(self, text: str, bare: str) -> str:
        """A .NET or COM member that writes, moves, removes or runs, given a proof (or, unread, near one):
        [IO.StreamWriter]::new, (Get-Item X).Delete(), CopyTo a proof (what CopyTo is called on is read)."""
        for m in NET_WRITE.finditer(bare):
            name = (m["name"] or m["set"] or m["member"] or "").lower()
            start = self._statement(bare, m.start())
            before, held = text[start:m.start()], bare[start:m.start()]
            self.item = self._holds(before, self.cwd)
            args = [_unquoted(a) for a in g._args(text, m.end() - 1)] if m[0].endswith("(") else [
                text[m.end():m.end() + self._length(bare[m.end():])]]
            if NET_READS.search(held) or name == "new" and not re.search(r"(?i)StreamWriter|FileStream|BinaryWriter",
                                                                        held):
                continue
            if name == "replace" and not re.search(r"(?i)IO\.File\]\s*$|\(\s*(?:Get-Item|gi)\b[^)]*\)\s*$", before):
                continue   # a text's
            if name.startswith("open") and len(args) > 2 and re.search(r"(?i)\bOpen$", args[1]) and re.search(r"(?i)\bRead$", args[2]):
                continue
            if "link" in name:
                aims = args
            elif name != "createfromdirectory" and name.startswith(("writeall", "appendall", "create", "open", "new", "save", "appendtext", "setattributes", "set")) and args:
                aims = args[:1] if "::" in m[0] or name.startswith("save") or not args[0] == "" else [before]
            elif name.startswith(("copy", "download", "extract", "replace", "createfromdirectory")):
                aims = args[1:2] if len(args) > 1 and ("::" in m[0] or name not in ("copyto",)) else args[:1]
                aims = aims or [before]
            elif name.startswith("rename") and len(args) > 1:
                aims = [args[0], os.path.join(os.path.dirname(args[0]), args[1])]
            else:
                aims = [*args, before]
            hit = next((a for a in aims if a and self._aimed(a, name)), "")
            if hit:
                return f".NET's {name or 'New-Object'} on {' '.join(hit.split())[-80:]}"
        return ""

    def _aimed(self, text: str, name: str) -> bool:
        """Whether an argument, or what a member is called on, names a proof; a folder that holds one for what takes it."""
        takes = name.startswith(("delete", "move", "extract", "rename", "run", "start", "exec", "invoke", "addscript", "copyhere"))
        kind = self.kind(text, self._folder(len(self.text))) if not re.search(r"[\s()]", text) else max([OUT, *(
            self.kind(_unquoted(w), self.cwd) for w in re.findall(rf"{_LIT}|\$[\w:]+|[^\s'\"(),;|=\[\]]*[\\/][^\s'\"(),;|=\[\]]*", text))])
        if kind < HOLDER and re.search(r"\s", text) and name.startswith(("run", "start", "exec", "invoke", "addscript", "create")):
            kind = _text_kind(text)
        return kind >= UNREAD or kind == HOLDER and takes


_GNU_VALUES = ("--suffix", "--sparse", "--no-preserve", "--mode", "--owner", "--group", "--strip-program", "--context", "--reflink")


def _gnu(args: list[str]) -> list[str]:
    """The arguments of cp, mv or install with their long options written whole (GNU takes any unique prefix) and the value
    of one that takes the next word dropped with it: the last operand is the destination then."""
    out, i = [], 0
    while i < len(args):
        name, eq, value = args[i].partition("=")
        if len(name) > 3 and "--target-directory".startswith(name):
            i += 0 if eq else 1
            out += ["-t", value if eq else args[i] if i < len(args) else ""]
        elif len(name) > 4 and any(v.startswith(name) for v in _GNU_VALUES):
            i += 0 if eq or name in ("--context", "--reflink") else 1
        elif len(name) > 4 and "--parents".startswith(name):
            out.append("--parents")
        else:
            out.append(args[i])
        i += 1
    return out


def _unquoted(word: str) -> str:
    """A PowerShell word without its quotes (« "$h"'/x' » too)."""
    return re.sub(rf"{_LIT}", lambda m: m[0][1:-1], word.strip())


def _runs_brain(words: list[str]) -> bool:
    """Whether a command runs the engine: its launcher as the program (or what uv run gives), or an interpreter whose first
    mode is -m brain (python -c CODE -m brain runs CODE; touch -m brain X is touch's)."""
    low = [w.lower() for w in words]
    if gestures.RUNNER.match(re.split(r"[\\/]", low[0])[-1]):
        return True
    if not tokenguard.INTERPRETER.match(g._prog(words[0])):
        return False
    i = 1
    while i < len(low) and low[i].startswith("-") and low[i] != "-":
        if m := re.fullmatch(r"-[a-z]*?m(.*)", low[i]):
            return (m[1] or "".join(low[i + 1:i + 2])) in gestures.MODULES
        if re.match(r"-[a-z]*c", low[i]):
            return False
        i += 2 if low[i] in ("-x", "-w") else 1
    return False


def _candidates(word: str) -> list[str]:
    """What in ``word`` may be a path (tokenguard._candidates), an option's value written against it too (-C/x, -o~/x)."""
    if len(word) > 1024 or "\n" in word:
        return []
    if "$(" in word or "`" in word:
        return [word.partition("=")[2] if re.match(r"--?[\w-]+=", word) else word]
    m = re.match(r"^-[A-Za-z]{1,2}(?=[\\/~.$]|[A-Za-z]:)", word)
    return [w for w in tokenguard._candidates(word) if not w.startswith("-") and len(w) <= 1024 and "\n" not in w] + (
        [word[m.end():]] if m else [])


_KNOWN = re.compile(r"\$(?:\{(HOME|BRAIN_HOME)\}|(HOME|BRAIN_HOME)\b|(?i:env:(HOME|USERPROFILE|BRAIN_HOME|LOCALAPPDATA|TEMP|TMP)\b))")


def _known(word: str) -> str:
    """``word`` with the variables that name the home, or a folder over it, read from the environment."""
    def value(m: re.Match) -> str:
        name = (m[1] or m[2] or m[3]).upper()
        return os.environ.get(name) or (os.path.expanduser("~") if name in ("HOME", "USERPROFILE") else m[0])
    word = _DEVICE.sub("", word)
    return _KNOWN.sub(value, word) if "$" in word else word


_QUOTED = r"'(?:[^'\\\n]|\\[\s\S])*'|\"(?:[^\"\\\n]|\\[\s\S])*\""
_TEXTS = {   # each language's strings and comments; « run » is a text whose {...} or ${...} is code: left as it is
    "python": re.compile(rf"(?P<run>\b(?i:f|t|rf|fr|rt|tr)(?:'{{3}}[\s\S]*?'{{3}}|\"{{3}}[\s\S]*?\"{{3}}|{_QUOTED}))|"
                         rf"'{{3}}[\s\S]*?'{{3}}|\"{{3}}[\s\S]*?\"{{3}}|{_QUOTED}|#[^\n]*"),
    "node": re.compile(rf"(?P<run>`(?:[^`\\]|\\[\s\S])*`)|{_QUOTED}|//[^\n]*|/\*[\s\S]*?\*/|"
                       r"(?:(?<=[(,=:\[!&|?{};+\n])|(?<=\breturn))[ \t]*/(?:[^/\\\n\[]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/"),
}


def _strings_out(code: str, lang: str) -> str:
    """``code`` with the text of its strings and comments blanked, place for place: a call spelled in one is no call. An
    f-string or a template literal that runs something stays whole, as does a language this module has no table for."""
    def blank(m: re.Match) -> str:
        runs = m["run"] and ("${" if m[0][0] == "`" else "{") in m[0]
        return m[0] if runs or len(m[0]) < 2 else m[0][0] + "\0" * (len(m[0]) - 2) + m[0][-1]
    return _TEXTS[lang].sub(blank, code) if lang in _TEXTS else code


def _parameter(name: str, code: str) -> bool:
    """Whether ``name`` is a function's parameter in ``code``: what it is given is not followed."""
    return bool(re.search(rf"\b(?:def|function)\b[^\n(]*\([^)]*\b{re.escape(name)}\b|\({re.escape(name)}\)\s*=>|\blambda\b[^:\n]*\b"
                          rf"{re.escape(name)}\b|\b{re.escape(name)}\s*=>", code))


def _spelled(expr: str, code: str, at: int, depth: int = 5, seen: tuple = ()) -> str:
    """``expr`` with each name it holds followed by what ``code`` last gives it before the place ``at`` (an assignment, over
    several lines when its brackets are, a loop's or a with's): f(open(x, 'w'))."""
    out = expr
    bare = re.sub(r"f(['\"])((?:\\.|(?!\1)[^\\])*)\1", lambda m: " ".join(re.findall(r"\{(\w+)\b(?!\.(?:name|stem|suffix)\b)", m[2])), expr)   # f'{d}/a'
    names = re.findall(r"(?<![\w.])([A-Za-z_]\w*)\b(?!\s*\.\s*(?:name|stem|suffix)\b)(?!\s*\()", g.LITERAL.sub("", bare))
    for ident in dict.fromkeys(names) if depth else ():
        if ident in seen:
            continue
        given = _given(ident, code, at)
        if given:
            whole = _spelled(given, code, at, depth - 1, (*seen, ident))
            out = re.sub(rf"\{{{ident}\}}|(?<![\w.]){ident}\b(?!\s*\()", lambda m, w=whole: f"({w})", out, count=1)
    return out


def _given(name: str, code: str, at: int) -> str:
    """The text ``code`` last gives ``name`` before ``at``, else the first after it (a function defined before its data)."""
    rx = re.compile(rf"(?:^|[;\n(,{{]|\b(?:const|let|var)\s)[ \t]*{re.escape(name)}\s*(?::[^=\n]+)?(?::)?=(?!=)\s*|"
                    rf"\bfor\s*\(?\s*(?:const\s+|let\s+|var\s+)?(?:\w+\s*,\s*)*{re.escape(name)}\b[^\n:]*?\b(?:in|of)\s+|"
                    rf"\bas\s+{re.escape(name)}\b")
    found = [m for m in rx.finditer(code) if not m[0].lstrip().startswith("as ")]
    best = next((m for m in reversed(found) if m.end() <= at), found[0] if found else None)
    if best is None:
        return ""
    k, depth_ = best.end(), 0
    while k < len(code) and k - best.end() < 2000:
        c = code[k]
        depth_ += (c in "([{") - (c in ")]}")
        if depth_ < 0 or not depth_ and c in ";\n" or not depth_ and c == ":" and "for" in best[0]:
            break
        k += 1
    return code[best.end():k].strip()

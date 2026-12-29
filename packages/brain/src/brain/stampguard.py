"""The proofs the guards and the merge gate read in <BRAIN_HOME>, kept from a session's writes
(wi-brain-guard-brain-home-stamps; docs/guards.md, « The proofs of the brain's home »).

A green ``brain check --public`` writes a stamp the push guard reads, a review and ``brain merge-ready`` write theirs
for the merge gate, and a few files of ``cache/`` hold what a guard or a gate reads as an answer
(stamppaths.FOLDERS, CACHE). A session that writes one gives itself a green light, so the owner guard (its check
``override``) refuses a tool edit of one, and a shell call that writes, moves, removes or links one.

A shell call is judged in two steps. The gate (:meth:`Call.near`) asks whether it has anything to do with a proof, or
with a folder that holds some (the home itself, its ``cache/`` and ``reviews/``: a « holder »), by any spelling: about four
calls in a thousand do, nearly always to read, or to edit a file whose text names one. In those, one rule: each write, by the programs the
guards' tables know, must have a target the guard reads as elsewhere; a target it cannot read is refused. The paths are in brain.stamppaths,
inline code in brain.stampcode, PowerShell's cmdlets in brain.stamppwsh.

It holds against a mistake and a direct forgery, like the chain roots' file and the app's session files (guards.app_files),
in the forms a session types; docs/guards.md names the rarer ones it leaves. A script file the session writes and runs, and an engine
command run on a home of the session's own, are out of a hook's reach.
"""

from __future__ import annotations

import os
import re

from . import guards as g
from . import lazyre, tokenguard
from .stamppaths import (
    HOLDER,
    NAMED,
    OUT,
    OVER,
    PROOF,
    SEAM,
    UNKNOWN,
    UNREAD,
    Home,
    absolute,
    concerns,
    engine,
    home_rx,
    text_kind,
    top,
)

PROTECTED = "a write into the proofs of the brain's home"   # what an error and the deadline refuse (guards.protected)

# --- what no one could judge -------------------------------------------------------------------------------------------------

_PROGRAMS = {*g.WRITERS, *g.PS_WRITERS, *g.PS_ALIASES, *g.CMD_WRITERS, "sed", "perl", "ruby", "php", "node", "py", "awk", "gawk", "dd",
             "tar", "bsdtar", "unzip", "7z", "7za", "patch", "wget", "find", "xargs", "git", "bash", "sh", "zsh", "pwsh",
             "powershell", "cmd", "gzip", "certutil", "subst", "new-psdrive", "new-object", "set-itemproperty", "start-process"} - {"sort", "curl"}
NAMED_WRITES = (r"(?i)>|(?<![\w.-])(?:python[\d.]*|" + "|".join(map(re.escape, sorted(_PROGRAMS))) + r")(?![\w-])|"
                          r"\[(?:system\.)?io\.|\.\s*(?:delete|moveto|copyto|replace|save)\w*\s*\(")


def named(text: str, edit: bool = False) -> bool:
    """Whether a call's text names a proof or the home and something that writes (an ``edit``'s path: a proof): what an
    internal error or the deadline refuses (guards.protected); wider than the check, as guard.sh's proof_write is."""
    if edit:
        return bool(NAMED.search(text)) or text_kind(text) >= UNREAD
    plain = re.sub(r"\d?>\s*(?:/dev/null|\$null|&\d)", " ", text)
    return (text_kind(text) >= HOLDER or bool(re.search(rf"(?:{NAMED.pattern})[\\/]|[\\/](?:{NAMED.pattern})", text, re.I))) and \
        bool(re.search(NAMED_WRITES, plain))   # compiled here: an error or the deadline only


def protected(text: str, edit: bool = False) -> str:
    """What guards.protected says of a call the check could not judge: PROTECTED when it is named, else ''."""
    return PROTECTED if named(text, edit) else ""


# --- the check ---------------------------------------------------------------------------------------------------------------

def check(tool: str, inp: dict, cwd: str, cmds=None, command: str = "", powershell: bool = False) -> tuple | None:
    """The owner guard's refusal of a call that writes, moves, removes or links a proof of the brain's home, else None:
    (``override``, its reason, None)."""
    if tool in g.EDIT_TOOLS:
        what = _edit(tool, inp, cwd)
    else:
        call = Call(command, "ps" if powershell else "bash", cwd, Home(), cmds)
        try:
            what = call.shown(call.why()) if call.near() else ""
        except RecursionError:   # $v1 = "$v0/a", a hundred times over
            what = "a chain of names too long to follow" if named(command) else ""
    if not what:
        return None
    from . import config
    proofs = "(a green public check, a review, a merge check, a guard's own cache), which only the engine's commands write (brain check " \
             "--public --history, brain review, brain merge-ready)"
    if tool not in g.EDIT_TOOLS and call.unread(what):
        return ("override", f"{what} refused: the guard cannot read where it writes, and the call has to do with what the guards and the "
                            f"merge gate read as a proof {proofs}; give the write a plain path, or a call of its own", None)
    return ("override", f"{what} refused: the guards and the merge gate read it as a proof {proofs}; reading it is free (give a write "
                        f"elsewhere a plain path), and one that must go is {config.owner_of()}'s to remove, in their own terminal", None)


def _edit(tool: str, inp: dict, cwd: str) -> str:
    """The proof a tool edit writes, else '' (the path as Claude Code opens it, and as the other checks read it)."""
    raw, home = inp.get(g.EDIT_TOOLS[tool]), Home()
    for target in dict.fromkeys((g._edit_target(inp, tool, cwd), g.tool_path(raw, cwd), tokenguard._opened(raw, cwd))):
        if target and home.kind(target) == PROOF:
            return f"{tool} of {target}"
    return ""


# --- a command's text, written so that the guards' reader sees it whole --------------------------------------------------------

_VALUE = lazyre.compile(r"\$\{[#!]?(\w+|[@*])(?::?([-=+])((?:[^{}]|\$\{\w+\})*)|(%/\*)|[^\w{}][^{}]*)?\}")
_OPENED = lazyre.compile(r"(?<!<)<<(-?)\s*\\?(['\"]?)([\w.\-]+)\2([^\n]*)\n")   # a heredoc's opening
_HEREDOC = lazyre.compile(r"((?<!<)<<-?\s*\\?(['\"]?)([\w.\-]+)\2[^\n]*\n)(?:[\s\S]*?\n)??([ \t]*\3[ \t]*(?=\r?\n|\r?$))")   # one that ends
_INNER = r"\(((?:[^()]|\((?:[^()]|\([^()]*\))*\))*)\)"   # what a bracket holds, two more brackets deep
_CLOSED = lazyre.compile(rf"\${_INNER}|`[^`]*`")   # a substitution that ends on its line
_CUT = lazyre.compile(r"\$\{|\{[^\s{}]*,[^\s{}]*\}")   # what the guards' reader cuts a word at: ~/{a,b}, ~/${D}
_READ = lazyre.compile(r"(?<![\w.$/-])(?:read|mapfile|readarray)(?:\s+-\w+(?:\s+(?:'[^']*'|\d+))?)*\s+([A-Za-z_][\w \t]*)")
_ARRAY = lazyre.compile(rf"(^|[\s;&|(])(\w+)={_INNER}")
_THEN = lazyre.compile(r"(^|[;&|\n(]\s*|\b(?:then|do|else)\s+)(?:then|do|else|elif|if|while|until|!|time|builtin|command)\s+"
                       r"(?=(?:cd|pushd|then|do|if|!|builtin|command)\s|[A-Za-z_]\w*=)")
_QUOTED = r"'[^']*'|\"(?:[^\"\\]|\\.)*\""
_HIDDEN = lazyre.compile(rf"(?:^|(?<=[\s;]))#[^\n]*|{_QUOTED}", re.M)   # a comment, a quoted text
_TICKS = lazyre.compile(r"(?:^|(?<=[\s;]))#[^\n]*|'[^']*'|\"(?:[^\"\\]|\\.)*\"|(?<!\\)`(?:[^`\\]|\\.)*`", re.M)
_WORD = lazyre.compile(rf"(?:[^\s;&|()<>'\"\\]|\\.|{_QUOTED})+")


def _bare(text: str) -> str:
    """``text`` with what its quotes and its comments hold blanked, each character in its place."""
    return _HIDDEN.sub(lambda m: "\0" * len(m[0]), text)


def _in_environment(name: str) -> str:
    """The value the hook's environment gives a name as bash spells it: Windows' own ignores the case, and $tmp is no $TMP."""
    return os.environ.get(name, "") if os.name != "nt" or name == name.upper() else ""


def _spelled(text: str) -> str:
    """A bash text with ${N:-W} as N's value or W, ${N%/*} as N/.., ${N##*/} as $(basename $N), any other ${N...} as $N, and a
    brace expansion as its words."""
    given = set(re.findall(r"(?<![\w$])(\w+)=", text))

    def value(m: re.Match) -> str:
        if m[2] and (m[2] == "+" or m[1] not in given and not _in_environment(m[1])):
            return m[3]
        if m[0].endswith("##*/}"):
            return f"$(basename ${m[1]})"
        name = UNKNOWN if re.match(r"\$\{\w+(?:#|:\s*-?\d)", m[0]) else f"${m[1]}"   # ${N#out/}, ${N:1}: a part of it
        return name + ("/.." if m[4] else SEAM if re.match(r"\w", m.string[m.end():m.end() + 1]) else "")
    text = _VALUE.sub(value, _VALUE.sub(value, text))
    if "{" in text and "," in text:
        from . import floorpwsh

        def words(m: re.Match) -> str:
            bare = _bare(m[0]) if "{" in m[0] else ""
            return " ".join(reversed(floorpwsh._braces(m[0]))) if "{" in bare and floorpwsh.BRACE_WORD.search(bare) else m[0]
        text = _WORD.sub(words, text)
    return text


def _written_out(command: str) -> str:
    """A bash text _spelled, a continued line whole, `...` as $(...), $(dirname N) as N/.., a cd or an assignment after then,
    do... as a command, and a name no one knows for each variable a read gives a value."""
    text = _spelled(_TICKS.sub(lambda m: m[0] if m[0][0] in "'#" else re.sub(r"(?<!\\)`((?:[^`\\]|\\.)*)`", r"$(\1)", m[0]), command.replace("\\\n", "")))
    text = re.sub(r"\$\(\s*dirname\s+(\"?)([^()\"\n]+)\1\s*\)", r"\2/..", text)
    bare = _bare(text)
    text = _ARRAY.sub(lambda m: m[0] if bare[m.start(2)] == "\0" else f"{m[1]}:", text)   # an array's values: _sources reads the command itself
    text = re.sub(r"\bfor[ \t]+(\w+)[ \t]+do(?=\s)", r"for \1; do", text)
    for _ in range(3):
        text = _THEN.sub(r"\1", text)
    bare = _bare(text)
    for name in {n for m in _READ.finditer(text) if bare[m.start()] != "\0" for n in m[1].split()}:
        text = re.sub(rf"\$(?:{name}\b|\{{{name}\}})", UNKNOWN, text)
    return text


def _ps_text(command: str) -> str:
    from . import stamppwsh  # here: a bash call does not pay for it
    return stamppwsh.written_out(command)


# --- what a call's words are -----------------------------------------------------------------------------------------------------

# What takes, lands or links a whole folder: a folder over the home counts for it (rm -rf ~, cp -r x ~).
WHOLE = frozenset("""cp mv rm rsync install copy move del erase rd rmdir ri remove-item cpi copy-item mi move-item""".split())
_ROOTED = lazyre.compile(r"[\"']?(?:[\\/~]|[A-Za-z]:|\$\{?(?:BRAIN_)?HOME\b|\$__the_cwd\b|\$\(\s*(?:mktemp|pwd|cd|git (?:-C [^\s()]+ )?rev-parse --show-toplevel)\b)")   # a whole path
# what gives a folder that is no user's: a new one, a repository's top
_APART = lazyre.compile(r"(?i)[\"']?(?:\$\(\s*mktemp\b[^;&|()<\r\n]*\)|New-TemporaryFile\b|(?:Join-Path\s+)?\(?\[(?:System\.)?IO\.Path\]::GetTempPath\(\)|"
                    r"(?:\$?\(\s*)?(?P<git>git) (?:-C (?P<repo>\"[^\"]*\"|[^\s\"]+) )?rev-parse --show-toplevel(?:\s*2>\s*(?:/dev/null|\$null))?(?:\s*\|\|\s*pwd)?\s*(?:\)|$))"
                    r"(?!.*\.\.)")

# --- where a call is -----------------------------------------------------------------------------------------------------------

# The guards' reader follows a cd to a plain path. One to a name it cannot tell (cd "$d", cd "$(...)", cd -, git -C "$x") goes to a folder
# of the check's own, __there0/_/_/_..., whose steps count the « .. » that follow: Call._from reads it as the word that was typed.
_ARG = r"((?:\([^()\n]*\)|\"(?:[^\"\\]|\\.)*\"|'[^']*'|\$\((?:[^()]|\([^()]*\))*\)|\$(?!\()|[^\s;&|()'\"$])+)"   # one word: a quoted text or a bracket in it
_GOES = lazyre.compile(rf"(?i)(?:^|[;&|(\n{{]\s*)(?:cd|chdir|pushd|sl|(?:set|push)-location)(?![\w-])(?:[ \t]+(?:(?:--|-[LPe@]|-(?:Literal)?Path)[ \t]+)*{_ARG})?")
_GIT_AT = lazyre.compile(rf"(?<![\w.$/-])git\s+-C\s+{_ARG}")
_STEPS = 9
_THERE = lazyre.compile(r"(.*)[\\/]__there(\d+)((?:[\\/]_(?=[\\/]|$))*)(.*)", re.S)
_CWD, _LAST = "$__the_cwd", "$__the_last"   # the folder a variable was given ($PWD, $(pwd)), the one « cd - » goes back to
_PWD = {"bash": lazyre.compile(r"(?<!\\)(?:\$\(\s*pwd(?:\s+-[LPW])?\s*\)|\$PWD(?![\w.])|\$\{PWD\})"),
        "ps": lazyre.compile(r"(?i)\$?\(\s*(?:\$PWD(?:\.(?:Provider)?Path)?|pwd|Get-Location)\s*\)(?:\.(?:Provider)?Path)?|\$PWD(?:\.(?:Provider)?Path)?(?![\w.])|"
                             r"(?<==)\s*(?:pwd|Get-Location)(?=\s*(?:[;\n]|$))")}
_GIVES = {"bash": lazyre.compile(rf"(?:^|(?<=[\s;&|({{]))\w+(?:\[[^\]]*\])?\+?=(?:{_INNER}|(?:\${_INNER}|`[^`]*`|\"(?:[^\"\\]|\\.)*\"|'[^']*'|[^\s;&|'\"])*)|"
                                 r"\bfor\s+\w+\s+in\s+[^;\n]*", re.M),
          "ps": lazyre.compile(r"(?i)\$(?:\w+:)?\w+(?:\.\w+|\[[^\]]*\])?\s*\+?=(?!=)[^;\n]*|\bforeach\s*\(\s*\$\w+\s+in\s+[^)\n]*")}
_SAME = lazyre.compile(rf"\$\(\s*(?:cygpath(?:\s+-[amuwls]+)+\s+{_ARG}|cd\s+(?:--\s+)?(?!-){_ARG}\s*(?:\d?>\s*/dev/null\s*|2>&1\s*)*&&\s*pwd(?:\s+-[LPW])?)\s*\)")


def _same(m: re.Match) -> str:
    """$(cygpath -m X) and $(cd X && pwd) as X."""
    word = m[1] or m[2]
    word = word[1:-1] if re.fullmatch(r"\"[^\s\"]*\"|\"\$\([^()\"]*\)\"", word) else word
    return word if m[1] or re.match(r"[\"']?(?:[\\/~$]|[A-Za-z]:)", word) else f"$PWD/{word}"


def _here(text: str, shell: str) -> str:
    """A text with the folder it asks for ($PWD, $(pwd), Get-Location) as « . » where a command takes it, and as a name of its own in
    what gives a variable its value, which another folder may use."""
    rx = _PWD.get(shell)
    if rx is None or not rx.search(text) or re.search(r"(?<![\w$])PWD=", text):
        return text
    text = _GIVES[shell].sub(lambda m: rx.sub(lambda _: _CWD, m[0]).replace(f'"{_CWD}"', _CWD), text)
    return re.sub(rf"{_QUOTED}|{rx.pattern.removeprefix('(?i)')}", lambda m: m[0] if m[0][0] == "'" else rx.sub(".", m[0]), text,
                  flags=re.I if shell == "ps" else 0)


_NAME = lazyre.compile(r"\W*basename\b")   # $(basename "$f"): a name, no folder
_FUNCTION = lazyre.compile(r"[\w-]\s*\(\)\s*\{|\bfunction\s+[\w-]+\s*\{")   # one the call defines: its $1 is whatever it is given
_PASSED = lazyre.compile(r"[\"']?\$(?:[\d@*]|\{[\d@*][^{}]*\})[\"']?")   # "$1", ${1:-x}, "$@": what a function, or a script, is given
_PATTERN = lazyre.compile(r"(\b(?:[ef]?grep|rg|ag|ack|sed)\b(?:\s+(?!--(?:files?|reg)|-\w*[efg])-[\w-]+(?:=\S+)?)*)\s+(?:'[^']*'|\"[^\"]*\")")
_SOUGHT = {"bash": lazyre.compile(rf"(\b(?:[ef]?grep|rg|ag|ack|sed)\b[^|;&\n]*?\s-(?:e|-regexp)(?:\s+|=))(?:{_QUOTED})"),
           "ps": lazyre.compile(rf"(?i)(\s-(?:pattern|[ci]?(?:not)?(?:match|like|replace))\s+)(?:{_QUOTED})")}
_BRANCHES = frozenset("checkout switch restore stash merge pull reset clean revert cherry-pick rebase".split())   # their words are git's
# The variables a shell sets by itself, none of them a path of the call's
SHELL_SETS = frozenset("""RANDOM SECONDS LINENO HOSTNAME HOSTTYPE MACHTYPE OSTYPE UID EUID PPID BASHPID SHLVL IFS PIPESTATUS EPOCHSECONDS
    EPOCHREALTIME BASH BASH_VERSION PWD pwd pid null true false psscriptroot lastexitcode env""".split())
_SUBST = lazyre.compile(rf"\${_INNER}|`([^`]*)`|\$(?:env:)?(\w+|[@*])", re.I)


class Call:
    """One command text (a call's, or one it nests): whether it has to do with a proof (near), what it does to one (why).
    ``over``: the call that nests it; ``given``: it gives it a proof's path as an argument ($1)."""

    def __init__(self, command: str, shell: str, cwd: str, home: Home, cmds=None, over: Call | None = None, given: bool = False):
        self.command, self.shell, self.cwd, self.home, self.over, self.given = command, shell, cwd, home, over, given
        self.depth: int = over.depth + 1 if over else 0
        self.went: list[tuple[Call, str]] = over.went if over else []   # the folders of _THERE: who goes there, the word it types
        self.busy: set[int] = over.busy if over else set()   # those being read
        self.plain = _SAME.sub(_same, _HEREDOC.sub(r"\1\4", command)) if shell == "bash" else command   # _fed reads the heredocs a program runs
        text = _ps_text(_here(command, shell)) if shell == "ps" else _here(_written_out(self.plain), shell) if shell == "bash" else \
            re.sub(r"(?i)((?:^|[&|(\"])\s*(?:cd|chdir))\s+/d\b", r"\1", command)   # cmd's cd /d DIR
        self.text = self._placed(text)
        told = self.text == text and _here(command, shell) == command   # else, as typed, the reader stays where it was
        self.cmds = [] if not told else list(cmds) if cmds is not None else g.calls(command, cwd, shell != "bash")
        if self.text != command:
            if told and shell == "bash" and _CUT.search(_bare(command)):   # as typed, « rm -rf ~/{a,b} » reads there as ~/
                self.cmds = g.calls(_spelled(command), cwd)
            self.cmds += g.calls(self.text, cwd, shell != "bash")
        self.acts = [(w, d, s) for w, d, s, _ in g.actions(self.cmds, shell, command=command)]
        self.words: dict[tuple[str, str], int] = {}
        self.asking: set[str] = set()   # the variables whose value is being read
        self.memo: dict[tuple, object] = {}   # what the text says of a name, and whether it names a proof: kept until it changes
        self.fed: list[str] | None = None
        self.deep = self.tries = 0

    # where it is

    def _placed(self, text: str) -> str:
        """``text`` with each folder it goes to by a name the guards' reader does not follow as one of the check's own (_THERE)."""
        if not re.search(r"(?i)[$`(~-]", text) or not (_GOES.search(text) or _GIT_AT.search(text)):
            return text

        been = [self.cwd.replace("\\", "/")]   # where it has been: « cd - » goes back to the last but one, when each cd is sure to have been
        sure = not re.search(r"(?i)\bpop(?:d|-location)\b|\|\||[({]\s*(?:cd|chdir|pushd|sl|(?:set|push)-location)\b", text)

        def there(word: str) -> str:
            self.went.append((self, _spelled(word)))
            return f"__there{len(self.went) - 1}" + "/_" * _STEPS

        def goes(m: re.Match) -> str:
            nonlocal sure
            if bare[m.start()] == "\0":
                return m[0]
            word, head = re.sub(r"[\"']", "", m[1] or ""), m[0][:m.start(1) - m.start()] if m[1] else f"{m[0]} "
            if len(been) > 1 and sure and (re.fullmatch(r"-|\$\{?OLDPWD\}?", word) or not m[1] and self.shell == "bash" and m[0].endswith("pushd")):
                word, sure = been[-2], self.shell == "bash"   # PowerShell's second « cd - » goes further back
                been.append(word)
                return head + (there(word) if re.search(r"[$`]", word) else word if re.fullmatch(r"[\w./:~\\@+-]+", word) else f'"{word}"')
            word = _LAST if re.match(r"-$|~[-\d]", word) else f"${word}" if word[:1] == "(" else word or "~"
            been.append(word if re.match(r"[\\/~$`]|[A-Za-z]:", word) else f"{been[-1]}/{word}")
            return head + there(word) if m[1] and re.search(r"[$`]", word) else m[0]

        def git_at(m: re.Match) -> str:
            word = re.sub(r"[\"']", "", m[1])
            return m[0][:m.start(1) - m.start()] + there(word) if re.search(r"[$`]", word) and bare[m.start()] != "\0" else m[0]
        bare = _bare(text)
        text = _GOES.sub(goes, text)
        bare = _bare(text)
        return _GIT_AT.sub(git_at, text)

    def _from(self, path: str, word: str) -> int:
        """What ``word`` names from a folder of _THERE: what it does from the folder that was typed."""
        before, k, steps, rest = _THERE.fullmatch(path).groups()
        call, folder = self.went[int(k)]
        if int(k) in self.busy:
            return OUT
        self.busy.add(int(k))
        tries, call.tries = call.tries, 0
        try:
            return call._kind(_known("/".join(filter(None, (folder + "/.." * (_STEPS - steps.count("_")) + rest, word)))), before)
        finally:
            call.tries = tries
            self.busy.discard(int(k))

    def _folders(self) -> list[str]:
        """Each folder the call is in: a variable was given one of them ($PWD), which one is not told apart."""
        if "folders" not in self.memo:
            d, out = self.cwd, [self.cwd, *(d for _, d in self.cmds)]
            for m in _GOES.finditer(self.text):
                d = absolute((m[1] or "~").strip("'\""), d)
                out.append(d)
            self.memo["folders"] = list(dict.fromkeys(out))[:40]
        # one whose name comes from another ($S/a, S being $PWD), two deep: past it, those the call writes out
        return [d for d in self.memo["folders"] if not (m := _THERE.fullmatch(d)) or len(self.busy) < 2 and int(m[2]) not in self.busy]

    # the gate

    def near(self) -> bool:
        """Whether the call has to do with a proof or a folder that holds one: its text names the home so, a folder it runs
        in or a word of it is one, whatever the spelling, or it names the engine's writer of a stamp."""
        if self.given or any(map(concerns, {self.command, self.text})) or engine(self.command):
            return True
        if any(self._leads(d, HOLDER) for d in {d for _, d, *_ in [*self.acts, *self.cmds]}):
            return True
        if _CWD in self.text and any(map(self.home.inside, self._folders())):   # T=$PWD/.. run in ~/.brain/handover
            return True
        return any(self._near_words(words, d) for words, d, *_ in [*self.acts, *self.cmds])

    def _leads(self, path: str, floor: int) -> bool:
        """Whether a path is a proof or a holder. One no one can read (cd "$1" in a function) is no sign of the home by itself: only
        in a call that names it, or runs in it, or that a call near it nests."""
        kind = self.path_kind(path)
        return kind >= floor and (kind != UNREAD or self.over is not None or bool(home_rx().search(self.command)) or self.home.inside(self.cwd))

    def _near_words(self, words: list[str], d: str) -> bool:
        prog = g._prog(words[0])
        floor = OVER if prog in WHOLE else HOLDER
        for w in words[1:]:   # a word of prose or code, a URL, a plain name: no path
            if len(w) > 1024 or "\n" in w or "://" in w or not re.search(r"[\\/~:]", w):
                continue
            for path in self._static(w, d):
                if self._leads(path, floor):
                    return True
        return False

    @staticmethod
    def _static(word: str, d: str) -> list[str]:
        """The paths ``word`` may name, each up to the last folder before what the guard cannot read."""
        out = []
        for cand in map(_known, _candidates(word)):
            plain = re.split(r"[$`*?\[]", cand, maxsplit=1)[0]
            if plain != cand:
                plain = plain[:max(plain.rfind("/"), plain.rfind("\\")) + 1]
            if plain:
                out.append(absolute(plain, d))
        return out

    # what a word is

    def kind(self, word: str, d: str) -> int:
        """What ``word`` names from the folder ``d``, the worst of what it may."""
        if (word, d) not in self.words:
            self.tries = 0
            self.words[(word, d)] = max((self._kind(_known(c), d) for c in _candidates(word)), default=OUT)
        return self.words[(word, d)]

    def _kind(self, word: str, d: str) -> int:
        if _CWD in word:
            return max((self._kind(word.replace(_CWD, f, 1), d) for f in (self._folders() if self.deep or self.tries else [d])), default=OUT)
        at = re.search(r"[$`]", word)
        if at and (m := re.search(r"\$(\w+)", word)):
            self.tries += 1
            if self.tries < 300 and (values := self._values(m[1])):   # past it, the folder before the names tells
                return max(self._kind(word.replace(m[0], v, 1), d) for v in values)
            if self.deep < 8 and (one := self._one(m[1])):
                self.deep += 1
                try:
                    return self._kind(word.replace(m[0], one, 1), d)
                finally:
                    self.deep -= 1
            if value := self._env(m[1]):
                return self._kind(word.replace(m[0], value, 1), d)
        if word.startswith(_LAST):
            return min(UNREAD, text_kind(word))
        if "__there" in d and _THERE.fullmatch(d) and not re.match(r"[\\/~]|[A-Za-z]:", word) and not (at and self._rooted(word)):
            return max(self._from(d, word), self._unresolved(word, self.cwd, 0) if at and not at.start() else OUT)   # $x: a whole path, perhaps
        return self._unresolved(word, d, at.start()) if at else self.path_kind(absolute(word, d))

    def _rooted(self, word: str) -> bool:
        """Whether a word is a whole path, wherever the call is: by its own start, or by what gives the variable it opens with."""
        m = re.match(r"\$(\w+)", word)
        starts = self._sources(m[1]) or [_in_environment(m[1])] if m else [word]
        return all(_ROOTED.match(s) for s in starts)

    def path_kind(self, path: str) -> int:
        path = path.replace(SEAM, "")
        if "__there" in path and _THERE.fullmatch(path):
            return self._from(path, "")
        if re.search(r"[*?\[]", path):
            dots = self.shell != "bash" or bool(re.search(r"dotglob|GLOBIGNORE", self.command)) or bool(self.over and self.over.shell == "bash" and "dotglob" in self.over.command)
            return self.home.globbed(path.replace("[^", "[!"), dots)
        return self.home.kind(path)

    def _unresolved(self, word: str, d: str, at: int) -> int:
        """What a word that holds a variable or a substitution may name: outside when the folder before it is, whatever the
        rest; one that opens with it, what the call gives the variable, or what the substitution's text names."""
        folder = self.path_kind(absolute(os.path.dirname(word[:at] + "x") or ".", d))
        if at and ".." in word[at:] and (up := self.path_kind(absolute(_SUBST.sub("x", word), d))) >= HOLDER:
            return min(UNREAD, up)   # ~/.brain/handover/$(date +%F)/../../public-check
        if not at and ".." not in word and (first := _SUBST.match(word)) and (self._new(first[3]) if first[3] else self._apart(first[0], True)):
            return OUT   # cd ~/.brain; cd "$(mktemp -d)": wherever the call is
        if at or folder >= HOLDER:   # /c/Users/$(whoami)/.brain/public-check: over the home, then a proof
            if folder != OVER:
                return folder if folder == PROOF and ".." not in word else OUT if folder == OUT or folder == HOLDER and at and self._beside(word, d, at) else UNREAD
            # ~/$REPO/dist, ~/$NAME.log: no folder over the home, whatever the name is; ~/$D, ~/$X/public-check may be
            word = _spelled(word) if "${" in word and self.shell == "bash" else word   # "$HOME/${APP}/dist", as typed
            over, _, name = os.path.normcase(absolute(word[:at] + "x", d)[:-1]).rpartition(os.sep)
            own = self.home.path.removeprefix(over).lstrip(os.sep).split(os.sep)[0]   # ~/brain-backup-$(date) is not ~/.brain
            may = own.startswith(name) and (self.home.globbed(absolute(self._starred(word), d)) or NAMED.search(word) or any(
                self._told(n) if n else self.holds(a or b, self.cwd) for a, b, n in _SUBST.findall(word)))
            return max(folder, min(UNREAD, text_kind(word))) if may else OUT
        kind, m = min(UNREAD, text_kind(word)), _SUBST.match(word)
        if m is None:
            return kind
        if m[3] and self._sources(m[3]):   # given by the call: $T/.brain/public-check is where T is, when that is known
            return self._var(m[3]) if text_kind(word) < HOLDER or self._elsewhere(m[3]) else max(min(UNREAD, text_kind(word)), self._var(m[3]))
        if not m[3] and ".." not in word and self._apart(m[0]):
            return OUT
        text = m[1] or m[2] or ""
        return max(kind, self._var(m[3])) if m[3] else OUT if _NAME.match(text) else max(kind, UNREAD if self.holds(text, d) else OUT)

    def _starred(self, word: str) -> str:
        """A word as a glob: * for what no one can read, the part of a name the call writes out kept (f=backup-$(date +%F).tgz)."""
        def value(m: re.Match) -> str:
            given = self._sources(m[3], self.text) if m[3] else []
            source = given[0].strip() if len(given) == 1 else ""
            source = source[1:-1] if re.fullmatch(_QUOTED, source) else "" if self.shell == "ps" else source
            shape = _SUBST.sub("*", source)
            return shape if re.fullmatch(r"[\w.@+*-]+", shape) else "*"
        return _SUBST.sub(value, word)

    def _new(self, name: str) -> bool:
        """Whether every value the call gives a variable is a folder of its own: a new one, a repository's top."""
        sources = self._sources(name)
        return bool(sources) and all(self._apart(s, True) for s in sources)

    def _told(self, name: str) -> bool:
        """Whether what the call says of a variable has to do with a proof: what gives it, or, for a name a function, a read or the
        call that nests this one gives, that the call names the home."""
        sources = self._sources(name)
        if not sources and self.over and self.over._sources(name):
            return self.over._told(name)
        n = re.escape(name.removeprefix("__"))
        if self.shell == "ps":   # function F($X), param([Parameter(Mandatory)]$X)
            listed = any(re.search(rf"(?i)\${n}(?!\w)", m[1]) for m in re.finditer(rf"(?i)(?:\bfunction\s+[\w-]+\s*|\bparam\s*){_INNER}", self.command))
        else:   # for X; do: what the function is given
            listed = bool(re.search(rf"\bfor\s+{n}[\s;]+do\b", self.command))
        passed = listed or name.isdigit() or name in "@*" or f"${name}" == UNKNOWN or any(_PASSED.fullmatch(s.strip()) for s in sources)
        return bool(sources) and self._var(name) >= UNREAD or passed and (self.given or self._speaks())

    def _speaks(self) -> bool:
        """Whether the call, or one that nests it, names the home, or runs in it: what a function is given may then be a proof."""
        if "speaks" not in self.memo:
            self.memo["speaks"] = any(map(concerns, (self.command, self.text))) or self.home.inside(self.cwd) or bool(self.over and self.over._speaks())
        return self.memo["speaks"]

    def _beside(self, word: str, d: str, at: int) -> bool:
        """Whether a word whose name is computed from ``at`` stays beside the proofs of the folder it names (Home.beside)."""
        cut = max(word.rfind("/", 0, at), word.rfind("\\", 0, at)) + 1
        rest = re.sub(r"^(?:\$(?:\w+|\{[^{}]*\}|\([^()]*\))|`[^`]*`)", "", word[at:])
        return ".." not in word and self.home.beside(absolute(word[:cut] or ".", d), word[cut:at], rest)

    def _values(self, name: str) -> list[str]:
        """The values of a variable the call gives plain words alone (B=~/.brain, for d in a b); [] when one is computed."""
        if ("values", name) not in self.memo:
            self.memo["values", name] = self._plain(name)
        return self.memo["values", name]

    def _plain(self, name: str) -> list[str]:
        out: list[str] = []
        for source in (_known(s.strip().replace("$$", "1")) for s in self._sources(name, self.text)):
            if not re.fullmatch(r"[\w./:~,@+ '\"\\*?\[\]-]+", source.replace(_CWD, ".")) or name.isdigit():
                return []
            looped = re.search(rf"\bfor {re.escape(name.removeprefix('__'))} in\b", self.text) or self.shell == "ps" and re.fullmatch(rf"(?:{_QUOTED}|\s*,\s*)+", source)
            words = re.findall(r"'[^']*'|\"[^\"]*\"|[^\s,'\"]+" if self.shell == "ps" else r"'[^']*'|\"[^\"]*\"|[^\s'\"]+", source)
            if len(words) != 1 and not looped:
                return []
            out += [w.strip("'\"") for w in words]
        return list(dict.fromkeys(out)) if len(out) <= 24 else []

    def _env(self, name: str) -> str:
        """The value the hook's own environment gives a name the call gives none."""
        return "" if self.shell == "ps" or name in ("PWD", "OLDPWD") or self._sources(name) else _in_environment(name)

    def _one(self, name: str) -> str:
        """The one word that gives a variable its value when it opens with a folder and computes the rest (o=out/$(basename $f)), or
        with another name the call gives (h="$lab/.brain"), so that the path it makes is judged; '' for any other."""
        if ("one", name) not in self.memo:
            self.memo["one", name] = ""   # a=$b/x; b=$a/y
            self.memo["one", name] = self._opening(name)
        return self.memo["one", name]

    def _opening(self, name: str) -> str:
        sources = [] if name.isdigit() else self._sources(name, self.text)
        word = _known(sources[0].strip()) if len(sources) == 1 and len(sources[0]) < 500 else ""
        word = word[1:-1] if re.fullmatch(_QUOTED, word) else word
        first = re.match(r"\$(\w+)[\\/]", word)
        if first and first[0][:-1] != _CWD and not (self._values(first[1]) or self._one(first[1]) or self._env(first[1]) or self._elsewhere(first[1])):
            return ""
        return word if re.fullmatch(rf"(?:\$\w+)?[\w.~:@+-]*[\\/](?:[\w./~:@+\\-]|\$\w+(?!\w)|\${_INNER})*", word) else ""

    def _apart(self, source: str, whole: bool = False) -> bool:
        """Whether a command's text gives a new folder, or the top of a repository that is not the user's folder (``whole``: and
        nothing else, as « $(mktemp -d) ~/.brain » does)."""
        m = _APART.match(source.strip())
        if m and whole and not re.fullmatch(r"[\"')]*(?:[\\/][\w.\\/-]*)?[\"']?", source.strip()[m.end():]):
            return False
        if not m or not m["git"]:
            return bool(m) and not re.search(r"(?i)~|\$\w*home|userprofile|\.brain", m[0])
        repo = (m["repo"] or ".").strip('"')

        def out(f: str) -> bool:   # from a folder no one can tell, any repository over the home may be the one
            at = absolute(repo, f)
            its = top(self.home.path if "__there" in at or re.search(r"[$`]", repo) else at)
            return self.kind(repo, f) == OUT and not (its and self.path_kind(its) != OUT)
        return all(map(out, self._folders()))

    def _elsewhere(self, name: str) -> bool:
        """Whether what the call gives a variable is known to lie out of the home: a temporary folder, a repository's top, a path
        written out. Any other command may give the user's folder: $(cd ~ && pwd), GetFolderPath('UserProfile')."""
        def out(source: str) -> bool:
            word = _known(source.strip()).strip("'\"")
            return self._apart(source) or bool(re.fullmatch(r"[\w./:~,@+\\-]+", word)) and self.path_kind(absolute(word, self.cwd)) == OUT
        sources = self._sources(name)
        return bool(sources) and all(map(out, sources))

    def _var(self, name: str) -> int:
        """What a variable of the call may name: UNREAD when a text that gives it its value names a proof, or when the
        guard knows none (a read, a function's parameter) and the call has to do with one."""
        if name in self.asking:
            return OUT
        if name.isdigit() or name in "@*":   # what the call that nests it, or one of its functions, is given
            return UNREAD if self.given or _FUNCTION.search(self.text) and self._speaks() else OUT
        self.asking.add(name)
        try:
            sources = self._sources(name)
            if sources or _in_environment(name) and self.shell != "ps":   # PowerShell's $path is no $env:Path
                return UNREAD if any(self.holds(s, self.cwd) and not _NAME.match(s) for s in sources) else OUT
            if name in SHELL_SETS or name.lower() in SHELL_SETS:
                return OUT
            if self.over and self.over._sources(name):
                return self.over._var(name)
            if "about" not in self.memo:   # once: a script holds hundreds of names it is given
                self.memo["about"] = False
                self.memo["about"] = self.holds(self.command, self.cwd)
            return UNREAD if self.given or self.memo["about"] else OUT
        finally:
            self.asking.discard(name)

    def _sources(self, name: str, *texts: str) -> list[str]:
        """The texts the call gives the variable ``name`` (or __name: _settle): its assignments, a loop's list, its default."""
        key = ("sources", name, bool(texts))
        if key not in self.memo:
            self.memo[key] = self._given_to(re.escape(name.removeprefix("__")), texts)
        return self.memo[key]

    def _given_to(self, n: str, texts: tuple[str, ...]) -> list[str]:
        if "given" not in self.memo:   # the names the call gives a value: a script asks for hundreds it does not
            self.memo["given"] = {x.lower() for x in re.findall(r"(\w+)(?:\.\w+|\[[^\]]*\])?\s*\+?=|\bfor(?:each\s*\(\s*\$|\s+)(\w+)", f"{self.plain}\n{self.text}") for x in x if x}
        if n.lower() not in self.memo["given"]:
            return []
        if self.shell == "ps":
            rx = rf"(?i)\$(?:\w+:)?{n}(?:\.\w+|\[[^\]]*\])?\s*[+]?=(?!=)\s*|\bforeach\s*\(\s*\${n}\s+in\s+"   # $x.Path = ... too
            return [_statement_from(self.text, m.end()) for m in re.finditer(rx, self.text)]
        rx = rf"(?:^|[\s;&|({{]){n}(?:\[[^\]]*\])?\+?=({_INNER}|(?:\${_INNER}|`[^`]*`|\"(?:[^\"\\]|\\.)*\"|'[^']*'|[^\s;&|'\"])*)|" \
            rf"\bfor\s+{n}\s+in\s+([^;\n]*)"
        out = [next(x for x in m.groups() if x is not None) for t in texts or (self.plain, self.text) for m in re.finditer(rx, t)]
        return list(dict.fromkeys([*out, *re.findall(rf"\$\{{{n}:?[-=]([^{{}}]+)\}}", self.plain if out else "")]))

    def holds(self, text: str, d: str) -> bool:
        """Whether a text (a substitution, a statement, a list) names a proof or a folder that holds one, or runs in one."""
        text = _PATTERN.sub(r"\1 ", text)
        text = _SOUGHT[self.shell].sub(r"\1", text) if self.shell in _SOUGHT else text   # grep -l '~/.brain/public-check' docs: what it looks for, not where
        if text_kind(text) >= HOLDER or self.path_kind(d) >= HOLDER:
            return True
        if any(self.kind(f"${v}", d) >= UNREAD for v in re.findall(r"\$(?!env:)(\w+)", text) if self._sources(v)):
            return True
        words = {w for seg in g.segments(text, self.shell == "ps") for w in seg}
        return any(self.kind(w, d) >= HOLDER for w in words if re.search(r"[\\/~$]", w) and len(w) < 1024)

    def shown(self, what: str) -> str:
        """What a refusal says of a target: a variable as its value, what no one can read as « ... »."""
        def value(m: re.Match) -> str:
            if m[0] in (_CWD, _LAST):
                return "$PWD" if m[0] == _CWD else "$OLDPWD"
            known = self._values(m[1])
            return "..." if m[0] in (UNKNOWN, "$__unread_name") else known[0] if len(known) == 1 else "$_" if m[1] == "PSItem" else f"${m[1].removeprefix('__')}"
        what = re.sub(r"[^\s'\"]*[\\/]__there(\d+)((?:[\\/]_(?=[\\/]|\W|$))*)", lambda m: self.went[int(m[1])][1] + "/.." * (_STEPS - m[2].count("_")), what)
        return re.sub(r"\$(\w+)", value, _known(what)).replace(_CWD, "$PWD").replace(SEAM, "")

    def unread(self, what: str) -> bool:
        """Whether the target a refusal names (« rm of X », « python's code (open of X) ») is one the guard could not read."""
        target = re.search(r" (?:into|of|in|on) (\S.*?)\)?$", what)
        if not target or "..." in what or what.startswith("a chain"):
            return "..." in what or what.startswith("a chain")
        word = target[1].strip("'\"")
        kinds = {self.kind(word, d) for d in dict.fromkeys((self.cwd, *(d for _, d in self.cmds)))}   # from the folder it is written in, one of these
        return PROOF not in kinds and (UNREAD in kinds or HOLDER not in kinds and OVER in kinds and bool(re.search(r"[$`]", _known(word))))

    # what the call does

    def why(self) -> str:
        """What the call does to a proof, or may, for all the guard can read; '' for nothing."""
        from . import floorguard, floorpwsh  # here: a call that is nowhere near the home does not pay for them
        self.fg, self.fp = floorguard, floorpwsh
        if self.shell == "bash":
            self._settle()
        for words, d in self.cmds:
            if words[0].startswith(g.REDIRECT) and words[1:] and words[1].lower() not in g.DISCARD and self.kind(words[1], d) >= UNREAD:
                return f"a redirection into {words[1]}"
        done = set()
        for words, d, sh in [*self.acts, *self._given_by_xargs()]:
            if sh == "ps" and words[1:2] in (["="], ["in"]):   # $x = COMMAND, foreach ($f in COMMAND)
                words = words[2:]
            if not words or words[0] == "<<<":
                continue
            if (key := (tuple(words), d)) not in done:
                done.add(key)
                if what := self._nested(words, d, sh) or self._does(words, d, sh):
                    return what
        if self.shell != "ps":
            return ""
        from . import stamppwsh
        return stamppwsh.writes(self)

    def _settle(self) -> None:
        """Take from the guards' reader, which reads a text straight on, the variables it cannot tell: a loop's, one given more
        than one value (a branch, a function), one the hook's own environment holds too. They become $__NAME, which it leaves as
        it is: _values and _var then read every value the call gives the name."""
        text = self.text
        for m in dict.fromkeys(re.findall(r"(?:(?<=[\s;&|({])|^)([A-Za-z_]\w*)(?==|\+=)|(?<=\bfor )([A-Za-z_]\w*)(?= in\b)", self.plain)):
            name = m[0] or m[1]
            n = re.escape(name)
            if re.search(rf"\bfor {n} in\b", self.plain) or len(re.findall(rf"(?<![\w$]){n}\+?=(?!=)", self.plain)) > 1 or \
                    name in os.environ and re.search(rf"(?<![\w$]){n}=[\"']?[$`(]", self.plain):
                text = re.sub(rf"\$(?:{n}\b|\{{{n}\}})", f"$__{name}", text)
        if text != self.text:
            self.text = text
            more = g.calls(text, self.cwd)
            self.cmds += more
            self.acts += [(w, d, s) for w, d, s, _ in g.actions(more, "bash", command=self.command)]
            self.words.clear()
            self.memo.clear()

    def _statements(self, prog: str):
        """(the text, the folder) of each pipeline that holds the program ``prog``: from the ; or the line before it to the next,
        outside every quote."""
        text = re.sub(r"\|[ \t]*\n", "| ", self.text)
        bare = re.sub(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"", lambda m: "\0" * len(m[0]), text)
        folders = [d for w, d in self.cmds if g._prog(w[0]) == prog]
        for m in re.finditer(rf"(?<![\w.$/-]){re.escape(prog)}(?![\w-])", bare):
            before = [x.end() for x in re.finditer(r";|\n|&&|\|\|", bare[:m.start()])]
            after = re.search(r";|\n|&&|\|\|", bare[m.end():])
            yield text[before[-1] if before else 0:m.end() + after.start() if after else len(text)], max(
                folders, key=self.path_kind, default=self.cwd)

    def _given_by_xargs(self):
        """What xargs runs in a pipeline on a proof, or on a file no one here reads, with a word no one can read for what it is
        given."""
        for text, folder in self._statements("xargs"):
            if self.holds(text, folder) or "|" not in text.partition("xargs")[0] or "<" in text:
                for words, _ in g.calls(text, folder):
                    if g._prog(words[0]) == "xargs" and (ran := g._unwrap(words)):
                        put = re.search(r"\s-(?:I|-replace=?)\s*['\"]?([^\s'\"]+)", text)
                        ran = [w for w in ran if w != "."]
                        yield [w.replace(put[1], UNKNOWN) for w in ran] if put else [*ran, UNKNOWN], folder, "bash"

    def _nested(self, words: list[str], d: str, sh: str) -> str:
        """What a text the command runs does: bash -c, pwsh -Command, cmd /c, eval, ssh, what a shell reads."""
        prog, args = g._prog(words[0]), [w for w in words[1:] if w != "<<<"]
        inner = g._nested(prog, args, d, "bash" if sh == "ssh" else sh)
        texts = [inner] if inner and inner[0] else []
        if text := g._launched_text(prog, args):
            texts.append((text[0], text[1], d))
        if g._reads_stdin(prog, args, sh):
            texts += [(x, "ps" if g.SHELLS.get(prog) == "ps" else "bash", d) for x in self._fed()]
        for text, shell, folder in texts if self.depth < 4 else ():
            if shell == "bash":   # bash -c "rm $HOME/x": the reader put C:\Users\me there, whose \ the next one takes away
                text = re.sub(r"(?<![\w\\])[A-Za-z]:\\[^\s'\"$;|&]*", lambda m: m[0].replace("\\", "/"), text)
            others = " ".join(a for a in args if a != text)
            given = self.given and bool(re.search(r"[@*]|\$\d", others)) or any(self.kind(a, d) >= HOLDER for a in args if a != text)
            key = ("nested", text, shell, folder, given)   # thirty « bash -s <<EOF » are each fed the thirty texts
            if key not in self.memo:
                call = Call(text, shell, folder, self.home, over=self, given=given)
                self.memo[key] = call.why() if call.near() else ""
            if self.memo[key]:
                return f"{prog}: {self.memo[key]}"
        return ""

    def _fed(self) -> list[str]:
        """What the call may feed the input of a program that runs it: a heredoc (not one a cat, a tee, git... takes for itself), a
        here-string, the words echo and printf give a pipe, PowerShell's strings."""
        if self.fed is None:
            self.fed = list(dict.fromkeys(self._inputs()))
        return self.fed

    def _inputs(self):
        at, text = 0, self.command
        while m := _OPENED.search(text, at):   # one after the other: what a body holds opens none
            line = _CLOSED.sub(" ", text[text.rfind("\n", 0, m.start()) + 1:m.start()])   # python3 - "$(git rev-parse HEAD)" <<EOF: python's
            end = re.compile(r"^[ \t]*" + re.escape(m[3]) + r"[ \t]*\r?$", re.M).search(text, m.end())
            at = end.end() if end else m.end()
            if not re.search(r"(?:^|[;&|(]\s*)(?:cat|tee|git|gh|glab|brain|jq|curl)\b[^|;&]*$", line) or "|" in m[4]:
                body = text[m.end():end.start() if end else len(text)]
                yield re.sub(r"(?m)^\t+", "", body) if m[1] else body
        for words, _ in self.cmds:
            if "<<<" in words[:-1]:
                yield words[words.index("<<<") + 1]
            if "|" in self.command and g._prog(words[0]) in g.STDIN_FEEDERS:
                yield " ".join(a for a in words[1:] if not a.startswith("-"))
        if self.shell == "ps" and "|" in self.command:
            yield from re.findall(r"@['\"]\r?\n([\s\S]*?)\n['\"]@", self.command)
            yield from (x.strip("'\"") for x in re.findall(rf"(?:^|[;\n]\s*)({_QUOTED})\s*\|", self.command))

    def _does(self, words: list[str], d: str, sh: str) -> str:
        """What one simple command does to a proof."""
        if "<<<" in words[:-1]:
            k = words.index("<<<")
            words = [*words[:k], *words[k + 2:]]
        prog, args = g._prog(words[0]), words[1:]
        if sh == "ps" and re.search(r"\s", words[0]) and not re.search(r"[\\/]", words[0]):
            return ""   # a string, no program
        if sh == "ps" and (prog in g.PS_WRITERS or prog in g.PS_ALIASES and not words[0].lower().endswith(".exe")):
            return self._links(prog, args, d) or self._writes(prog, words, d, sh)   # what no text says plainly: stamppwsh.writes
        lang = self.fp._lang(prog) or ("python" if prog == "-" or prog[:1] in ("", "$") and {"-c", "-"} & set(args[:-1]) | {*args[-1:]} & {"-"} else "")   # "$PY" -c CODE
        return self._links(prog, args, d) or self._takes(prog, words, d) or self._writes(prog, words, d, sh) or (
            self._code(lang, prog, args, d) if lang else self._git(words, d) if prog == "git" else "")

    def _links(self, prog: str, args: list[str], d: str) -> str:
        """A link or a drive that gives a proof, or a folder that holds one, another name."""
        found = self.fp.link_words(prog, args) or ()
        hit = next((w for w in found if self.kind(w, d) >= HOLDER), "")
        return f"{prog} of {hit}" if hit else ""

    def _takes(self, prog: str, words: list[str], d: str) -> str:
        """A removal, a move, a copy or an extraction: what it takes away and where it lands, a folder's name included."""
        for t in self.fg._removed(prog, words):
            if t.endswith("$") and self.text != self.command:
                continue   # ~/${X}/dist in a text a shell runs, cut at its brace: the text written out has it whole
            kind = self.kind(t, d)
            if kind and not (prog in self.fg.REMOVERS and kind == PROOF and self.home.rebuilt(absolute(t, d))):
                return f"{prog} of {t}"
        if self.shell == "cmd" or prog in ("robocopy", "xcopy"):
            words = [w for w in words if not re.fullmatch(r"/{1,2}[A-Za-z][\w:+-]*", w)]   # /E, /y
        if prog in self.fg.COPIERS | self.fg.MOVERS:
            return self._copied(prog, words, d)
        return self._extracted(prog, words, d)

    def _copied(self, prog: str, words: list[str], d: str) -> str:
        """Where a copy or a move lands: the destination its options name (cp -rt DIR), else its last word (cp "$@")."""
        pos, target = self.fg._positional(words)
        if prog in ("robocopy", "xcopy") and len(pos) > 1:   # SRC DST: what SRC holds lands in DST
            return self.lands(prog, [f"{pos[0]}/"], pos[1], d, True)
        dest, sources = (target, pos) if target else (pos[-1] if pos else "", pos[:-1])
        if self.shell == "bash" and prog in g.WRITERS:   # as the guards' own table of options reads them: -rt DIR, -m 644, --exclude X
            found = [t.what if isinstance(t, g.Unresolved) else str(t) for _, t in g.writes(words, d, "bash")]
            dest = found[-1] if found and len(pos) > 1 else dest
            sources = [w for w in pos if dest not in (w, absolute(w, d))]
            if any(re.match(r"-[A-Za-z]*T|--no-t", w) for w in words[1:]):
                sources = ["."]   # what the source holds, not its name
        return self.lands(prog, sources, dest, d, prog in self.fg.MOVERS or self.fg._recursive(prog, words)) if dest else ""

    def _extracted(self, prog: str, words: list[str], d: str) -> str:
        """Where an archive is extracted: a folder that holds a proof."""
        read = self.fp._extractor(words)
        if self.fp._extract_target(g._prog(read[0]), read) is None:
            return ""
        given = self.fp._extract_target(g._prog(read[0]), read)
        hit = next((w for w in ([given] if given else [*read[1:], "."]) if self.kind(w, d) >= HOLDER), "")   # -CDIR, -xC DIR
        return f"{prog} into {hit}" if hit else ""

    def lands(self, prog: str, sources: list[str], dest: str, d: str, whole: bool) -> str:
        """Where a copy or a move lands: a proof, a path the guard cannot read, or in a folder that holds one, or over the
        home, under a name that makes one."""
        kind = self.kind(dest, d)
        names = [re.split(r"[\\/]", s)[-1] for src in sources for s in self._landing(src)]
        if kind == UNREAD and dest.endswith("/") and names and all(n and self.kind(f"{dest}{n}", d) < HOLDER for n in names):
            return ""   # cp review.md ~/.brain/reviews/$SHA/
        if kind >= UNREAD:
            return f"{prog} into {dest}"
        for name in names if kind else ():
            if (whole and kind == HOLDER) if name in ("", ".", "..") else self.kind(f"{dest.rstrip('/')}/{name}", d) >= HOLDER:
                return f"{prog} of {name or 'what it holds'} into {dest}"
        return ""

    def _landing(self, src: str) -> list[str]:
        """What a source may be called where it lands: a loop's values, and a name no one knows for a substitution."""
        m = re.fullmatch(r"\$(\w+)", src)
        return (self._values(m[1]) if m else []) or [_CLOSED.sub(UNKNOWN, m and self._one(m[1]) or src)]

    def _writes(self, prog: str, words: list[str], d: str, sh: str) -> str:
        """A plain write (guards.writes) into a proof, a target the guard cannot read, or a folder that holds one for what
        lands files in it."""
        if prog in self.fg.COPIERS | self.fg.MOVERS | self.fg.REMOVERS:
            return ""
        plain = sh == "ssh" or prog in ("curl", "wget") and words[0].lower().endswith(".exe")   # not PowerShell's alias
        for what, target in g.writes(words, d, "bash" if plain else sh):
            if re.search(r"\$(?:_|PSItem)(?!\w)", getattr(target, "what", "")) and (prog in g.PS_WRITERS or prog in g.PS_ALIASES):
                continue   # stamppwsh knows what the pipe gives
            made = "/x.d" if prog in ("mkdir", "md") or prog in ("new-item", "ni") and re.search(r"(?i)\sdir", " ".join(words)) else ""   # a folder: what it would hold
            if isinstance(target, g.Unresolved):
                if target.what in ("its input", "a path the code computes", "its encoded command"):
                    continue   # a pipeline's (stamppwsh), inline code's (_code)
                kind, text = self.kind(target.what + made, d), target.what
                if prog == "find" and re.match(r"\$[\d@*]|\{\}", text) and any(self.kind(w, d) >= HOLDER for w in [*words[1:], "."] if w[:1] != "-"):
                    kind = UNREAD   # find ~/.brain/cache -exec sh -c 'rm "$1"' _ {} +
            else:
                kind, text = self.path_kind(str(target) + made), str(target)
            if what == "find -delete" and kind == PROOF and self.home.rebuilt(text):
                continue
            if kind >= UNREAD or kind == HOLDER and prog in ("curl", "wget", "scp", "find"):
                return f"{what} into {text}"
        return ""

    def _code(self, lang: str, prog: str, args: list[str], d: str) -> str:
        """Inline code (python -c, node -e, perl, ruby, php), or what the call feeds an interpreter with no script."""
        from . import stampcode
        code = next((b for a, b in zip(args, args[1:], strict=False) if re.fullmatch(r"-\w+[eE]", a)), None) if lang in (
            "perl", "node") else None   # perl -lpe CODE, node -pe CODE
        code = self.fp._inline_code(lang, args) if code is None else code
        codes = [code] if code is not None else self._fed() if self.fp._reads_input(lang, args) else []
        argv = args[args.index(code) + 1:] if code in args else args[args.index("-") + 1:] if "-" in args else []

        def kind(word: str, folder: str) -> int:
            return self.kind(word, absolute(folder, d) if folder else d)

        def command(text: str) -> str:
            for shell in ("bash", "cmd") if "\\" in text else ("bash",):   # os.system runs cmd on Windows
                call = Call(text, shell, d, self.home, over=self, given=UNKNOWN in text)
                if self.depth < 4 and call.near() and (what := call.why()):
                    return what
            return ""

        if lang == "perl" and any(re.match(r"-[a-z0-9]*i", a) for a in args) and any(self.kind(a, d) >= UNREAD for a in args):
            return "perl -i"   # perl -0pi -e CODE FILE
        used = {v for x in codes for v in re.findall(r"\$\{?(?!env:)(\w+)", x)}   # the shell gives the code its variables
        near = self.path_kind(d) >= HOLDER or any(self._var(v) >= UNREAD for v in used if self._sources(v)) or \
            self.holds(self.command, d) and any("environ" in x or "stdin" in x for x in codes)   # P=... python -c CODE
        for text in codes:
            about = near or stampcode.concerns(text, argv, kind)
            if (about or engine(text)) and (what := stampcode.writes(lang, text, argv, kind, command, only=not about)):
                return f"{prog}'s code ({what})"
        return ""

    def _git(self, words: list[str], d: str) -> str:
        """git writing in a folder that holds a proof: run there, or given one's path."""
        folder, sub, args = g.git_parts(words, d) or (d, "status", [])
        if sub in g.GIT_READS or sub in ("hash-object", "commit", "tag", "notes", "push", "fetch", "remote", "config", "branch", "add"):
            return ""   # they write git's own folder
        if sub in _BRANCHES:   # a commit's name, a message: no path; a file it names by a folder is one
            args = [a for a in args if re.match(r"[~/\\.]|[A-Za-z]:", a) and not re.search(r"\s", a)]
        args = [*args, *g._option_values(words, ("-C", "--work-tree"))]   # one it cannot resolve: git --work-tree="$d"
        hit = folder if self.path_kind(folder) >= HOLDER else next((a for a in args if self.kind(a, folder) >= HOLDER), "")
        return f"git {sub} in {hit}" if hit else ""


def _statement_from(text: str, at: int) -> str:
    """The rest of a PowerShell statement from ``at``: over the lines its brackets, or its here-string, hold."""
    if text[at:at + 2] in ("@'", '@"'):
        end = text.find(f"\n{text[at + 1]}@", at)
        return text[at:end if end > 0 else len(text)]
    depth, quote = 0, ""
    for k in range(at, len(text)):
        c = text[k]
        if quote or c in "'\"":
            quote = "" if c == quote else quote or c
        else:
            depth += (c in "([{") - (c in ")]}")
            if depth < 0 or not depth and c in ";\n":
                return text[at:k]
    return text[at:]


def _candidates(word: str) -> list[str]:
    """What in ``word`` may be a path (tokenguard._candidates), an option's value written against it too (-C/x, -o~/x)."""
    if len(word) > 1024 or "\n" in word:
        return []
    if re.search(r",\s", word):
        return [word]   # prose: no list
    if "$(" in word or "`" in word:
        return [word.partition("=")[2] if re.match(r"--?[\w-]+=", word) else word]
    word = re.sub(r"\$\{(\w+)(?:,,?|\^\^?)\}", r"$\1" + SEAM, word)   # ${X,,}: its comma makes no list
    m = re.match(r"^-[A-Za-z]{1,2}(?=[\\/~.$]|[A-Za-z]:)", word)
    return [w for w in tokenguard._candidates(word) if not w.startswith("-")] + ([word[m.end():]] if m else [])


_KNOWN = lazyre.compile(r"\$(?:\{(HOME|BRAIN_HOME)\}|(HOME|BRAIN_HOME)\b|(?i:env:(HOME|USERPROFILE|BRAIN_HOME|LOCALAPPDATA|TEMP|TMP)\b))")


def _known(word: str) -> str:
    """``word`` with the variables that name the home, or a folder over it, read from the environment."""
    def value(m: re.Match) -> str:
        name = (m[1] or m[2] or m[3]).upper()
        return os.environ.get(name) or (os.path.expanduser("~") if name in ("HOME", "USERPROFILE") else m[0])
    return _KNOWN.sub(value, word) if "$" in word else word

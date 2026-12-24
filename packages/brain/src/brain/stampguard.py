"""The proofs the guards and the merge gate read in <BRAIN_HOME>, kept from a session's writes
(wi-brain-guard-brain-home-stamps; docs/guards.md, « The proofs of the brain's home »).

A green ``brain check --public`` writes a stamp the push guard reads, a review and ``brain merge-ready`` write theirs
for the merge gate, and a few files of ``cache/`` hold what a guard or a gate reads as an answer
(stamppaths.FOLDERS, CACHE). A session that writes one gives itself a green light, so the owner guard (its check
``override``) refuses a tool edit of one, and a shell call that writes, moves, removes or links one.

A shell call is judged in two steps. The gate (:meth:`Call.near`) asks whether it has anything to do with a proof, or
with a folder that holds some (the home itself, its ``cache/`` and ``reviews/``: a « holder »), by any spelling: about one
call in a hundred does, nearly always to read. In those, each command must be one the guard reads as harmless: a program
that only reads, a write whose target is elsewhere, the engine's own commands, a script; what it cannot read is refused.
The paths are in brain.stamppaths, inline code in brain.stampcode, PowerShell's cmdlets in brain.stamppwsh.

It holds against a mistake and a direct forgery, like the chain roots' file and the app's session files
(guards.app_files): a script file the session writes and runs, and an engine command run on a home of the session's own,
are out of a hook's reach.
"""

from __future__ import annotations

import os
import re

from . import gestures, tokenguard
from . import guards as g
from .stamppaths import (
    DEVICE,
    HOLDER,
    NAMED,
    OUT,
    OVER,
    PROOF,
    UNKNOWN,
    UNREAD,
    Home,
    absolute,
    concerns,
    engine,
    text_kind,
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
    raw, home = inp.get(g.EDIT_TOOLS[tool]), Home()
    for target in dict.fromkeys((g._edit_target(inp, tool, cwd), g.tool_path(raw, cwd), tokenguard._opened(raw, cwd))):
        if target and home.kind(target) == PROOF:
            return f"{tool} of {target}"
    return ""


# --- a command's text, written so that the guards' reader sees it whole --------------------------------------------------------

_VALUE = re.compile(r"\$\{(#)?!?(\w+)(?::?([-=+])((?:[^{}]|\$\{\w+\})*)|(%/\*)|[^\w{}][^{}]*)?\}")
_HEREDOC = re.compile(r"(<<-?\s*(['\"]?)([\w.\-]+)\2[^\n]*\n)(?:[\s\S]*?\n)??([ \t]*\3[ \t]*(?=\r?\n|\r?$))")   # one that ends
_CLOSED = re.compile(r"\$\(\((?:[^()]|\([^()]*\))*\)\)")   # $((1 << 4)): no heredoc
_INNER = r"\(((?:[^()]|\((?:[^()]|\([^()]*\))*\))*)\)"   # what a bracket holds, two more brackets deep
_READ = re.compile(r"(?<![\w.$/-])(?:read|mapfile|readarray)(?:\s+-\w+(?:\s+(?:'[^']*'|\d+))?)*\s+([A-Za-z_][\w \t]*)")


def _written_out(command: str) -> str:
    """A bash text with a continued line whole, ${N:-W} as N's value or W, ${N%/*} and $(dirname N) as N/.., any other ${N...}
    as $N, a brace expansion as its words, a cd or an assignment after then, do... as a command, <(...) as a command of its
    own, and a name no one knows for each variable a read gives a value."""
    def value(m: re.Match) -> str:
        if m[1]:
            return "1"   # ${#N}: a length
        given = os.environ.get(m[2]) or re.search(rf"(?<![\w$]){m[2]}=", command)
        return m[4] if m[3] and (m[3] == "+" or not given) else f"${m[2]}" + ("/.." if m[5] else "")
    text = command.replace("\\\n", " ")
    text = re.sub(r"\$\((?:pwd|git rev-parse --show-toplevel)\)", ".", text)
    text = _VALUE.sub(value, _VALUE.sub(value, text))
    text = re.sub(r"\$\(\s*dirname\s+(\"?)([^()\"\n]+)\1\s*\)", r"\2/..", text)
    text = re.sub(r"\$_(?!\w)", UNKNOWN, text)   # the hook's own environment holds one
    text = re.sub(r"(^|[\s;&|(])(\w+)=\([^()\n]*\)", r"\1:", text)   # an array's values: _sources reads the command itself
    text = re.sub(r"(?<![\w$])([A-Za-z_]\w*)\+=(?!\()", r"\1=$\1", text)
    for _ in range(3):
        text = re.sub(r"(^|[;&|\n(]\s*|\b(?:then|do|else)\s+)(?:then|do|else|elif|if|while|until|!|time|builtin|command)\s+"
                      r"(?=(?:cd|pushd|then|do|if|!|builtin|command)\s|[A-Za-z_]\w*=)", r"\1", text)
    for name in (n for m in _READ.finditer(text) for n in m[1].split()):
        text = re.sub(rf"\$(?:{name}\b|\{{{name}\}})", UNKNOWN, text)
    if inner := re.findall(r"[<>]" + _INNER, text):
        text = re.sub(r"[<>]" + _INNER, " /dev/fd/63 ", text) + "\n" + "\n".join(inner)
    if "{" in text and "," in text:
        from . import floorpwsh
        text = floorpwsh.BRACE_WORD.sub(lambda m: " ".join(reversed(floorpwsh._braces(m.group(0)))), text)
    return text


def _ps_text(command: str) -> str:
    from . import stamppwsh  # here: a bash call does not pay for it
    return stamppwsh.written_out(command)


# --- programs ------------------------------------------------------------------------------------------------------------------

# Programs that only read the files they name (a > , sed -i, sort -o... is a write of its own: guards.writes), the shell's
# words that open a loop or a test, and what runs a program of the session's.
READERS = tokenguard.METADATA | tokenguard.SEARCHERS | frozenset("""
    cat tac nl head tail less more bat wc sort cut diff cmp comm fc comp delta jq yq gron jless sed awk gawk mawk find fd tree column
    paste join od hexdump hexyl strings rev pr look shuf md5sum sha1sum sha256sum sha512sum shasum cksum sum zcat zgrep tar bsdtar
    curl wget dd exa eza lsd dust lsof getfacl tr fold fmt expr base64 b2sum openssl seq bc numfmt exit shift
    for case select in read mapfile readarray source . type which where whereis true false : foreach if else elif elseif while until
    then do done fi esac switch return param function let set export unset declare local readonly printenv env wait sleep date cd
    gc gp gpv fhx ipcsv cvpa sls set-location push-location set-variable set-clipboard clip out-host out-string out-null start-sleep
    new-object add-type open explorer start start-process saps invoke-item ii notepad code claude
    pytest tsx ts-node make just npm npx pnpm yarn uv uvx poetry hatch tox nox cargo go
""".split())
PS_READS = re.compile(r"^(?:get|test|select|measure|resolve|split|join|where|foreach|sort|group|format|compare|write|convert\w*|show|read|import)-")
SCRIPT = re.compile(r"(?i)(?:^\.{1,2}[\\/][^\\/]|\.(?:sh|bash|py|js|mjs|ts|rb|ps1|pl)$)")   # a script of its own, as python x.py
_OUTPUT = re.compile(r"-D|--dir|(?i:-o|--?\w*out\w*|-writerand|-fprint\w*|-fls|--trace\S*|--stderr|--libcurl|-redirectstandard\w*|--report-path)")
LANDING = {"curl", "wget", "scp", "patch"}   # they write into a folder they are given, or the one they run in
RENAMERS = {"rename-item", "rni", "ren", "rename"}
# What takes, lands or links a whole folder: a folder over the home counts for it (rm -rf ~, cp -r x ~).
WHOLE = frozenset("""cp mv rm rsync install copy move del erase rd rmdir ri remove-item cpi copy-item mi move-item""".split())
# The variables a shell sets by itself, none of them a path of the call's
_SETS = re.compile(r"(?i)\b(?:eval|iex|source|Set-Variable)\b|\bprintf\s+-v|\bdeclare\s+-n|-OutVariable|\$\w+\s*\+=")   # a value no text shows
_LISTED = re.compile(r"\W*ls\s+(?:-(?!\w*d)\w+\s+)*([^\s*?|;&)-][^\s*?|;&)]*)\s*(?:\|\s*(?:head|tail|sort)\b[^|;&]*)?\)?$")
_NO_PATH = re.compile(r"\|\s*(?:wc|basename|date|sort -u \| wc|grep -c)\b[^|]*$|^\W*\(?\s*(?:wc|basename|date|stat -c %[A-Za-mo-z]|grep -c|cksum)\b[^|]*$")
_PATTERN = re.compile(r"(\b(?:[ef]?grep|rg|ag|ack|sed)\b(?:\s+(?!--(?:files?|reg)|-\w*[efg])-[\w-]+(?:=\S+)?)*)\s+(?:'[^']*'|\"[^\"]*\")")
_BRANCHES = frozenset("checkout switch restore stash merge pull reset clean revert cherry-pick rebase".split())   # their words are git's
SHELL_SETS = frozenset("""RANDOM SECONDS LINENO HOSTNAME HOSTTYPE MACHTYPE OSTYPE UID EUID PPID BASHPID SHLVL IFS PIPESTATUS EPOCHSECONDS
    EPOCHREALTIME BASH BASH_VERSION __other PWD pwd pid null true false psscriptroot lastexitcode env""".split())
_SUBST = re.compile(rf"\${_INNER}|`([^`]*)`|\$(?:env:)?(\w+|[@*])", re.I)


class Call:
    """One command text (a call's, or one it nests): whether it has to do with a proof (near), what it does to one (why).
    ``over``: the call that nests it; ``given``: it gives it a proof's path as an argument ($1)."""

    def __init__(self, command: str, shell: str, cwd: str, home: Home, cmds=None, over: Call | None = None, given: bool = False):
        self.command, self.shell, self.cwd, self.home, self.over, self.given = command, shell, cwd, home, over, given
        self.depth: int = over.depth + 1 if over else 0
        self.plain = _CLOSED.sub("0", command) if shell == "bash" else command   # without its heredocs: _fed reads the ones a program runs
        if shell == "bash":
            self.plain = _HEREDOC.sub(r"\1\4", self.plain)
        self.text = _ps_text(command) if shell == "ps" else _written_out(self.plain) if shell == "bash" else \
            re.sub(r"(?i)((?:^|[&|(\"])\s*(?:cd|chdir))\s+/d\b", r"\1", command)   # cmd's cd /d DIR
        self.cmds = list(cmds) if cmds is not None else g.calls(command, cwd, shell != "bash")
        if self.text != command:
            self.cmds += g.calls(self.text, cwd, shell != "bash")
        self.acts = [(w, d, s) for w, d, s, _ in g.actions(self.cmds, shell, command=command)]
        if re.search(r"\s(?:-C|--chdir|-WorkingDirectory)\b", command):   # env -C DIR
            self.acts += [(w, d, s) for w, d, s, _ in g.actions(self.cmds, shell, command=command, here=True)]
        self.words: dict[tuple[str, str], int] = {}
        self.asking: set[str] = set()   # the variables whose value is being read
        self.lost: bool | None = None

    # the gate

    def near(self) -> bool:
        """Whether the call has to do with a proof or a folder that holds one: its text names the home so, a folder it runs
        in or a word of it is one, whatever the spelling, or it names the engine's writer of a stamp."""
        if self.given or any(map(concerns, {self.command, self.text})) or engine(self.command):
            return True
        if any(self.path_kind(d) >= HOLDER for d in {d for _, d, *_ in [*self.acts, *self.cmds]}):
            return True
        return any(self._near_words(words, d) for words, d, *_ in [*self.acts, *self.cmds])

    def _near_words(self, words: list[str], d: str) -> bool:
        prog = g._prog(words[0])
        floor = OVER if prog in WHOLE else HOLDER
        for w in words[1:]:   # a word of prose or code, a URL, a plain name: no path
            if len(w) > 1024 or "\n" in w or "://" in w or not re.search(r"[\\/~:]", w):
                continue
            for path in self._static(w, d):
                if self.path_kind(path) >= floor or prog in RENAMERS and self.path_kind(os.path.dirname(path)) >= HOLDER:
                    return True   # a rename makes a proof beside what it takes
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
            self.words[(word, d)] = max((self._kind(_known(c), d) for c in _candidates(word)), default=OUT)
        return self.words[(word, d)]

    def _kind(self, word: str, d: str) -> int:
        at = re.search(r"[$`]", word)
        if at and (m := re.search(r"\$(\w+)", word)) and (values := self._values(m[1])):
            return max(self._kind(word.replace(m[0], v, 1), d) for v in values)
        if at:
            return self._unresolved(word, d, at.start())
        if not re.match(r"[\\/~]|[A-Za-z]:", word) and self._lost():
            return UNREAD
        return self.path_kind(absolute(word, d))

    def path_kind(self, path: str) -> int:
        return self.home.globbed(path) if re.search(r"[*?\[]", path) else self.home.kind(path)

    def _unresolved(self, word: str, d: str, at: int) -> int:
        """What a word that holds a variable or a substitution may name: outside when the folder before it is, whatever the
        rest; one that opens with it, what the call gives the variable, or what the substitution's text names."""
        folder = self.path_kind(absolute(os.path.dirname(word[:at] + "x") or ".", d))
        if at or folder >= HOLDER:   # /c/Users/$(whoami)/.brain/public-check: over the home, then a proof
            if folder != OVER:
                return OUT if folder == OUT else UNREAD
            over, _, name = os.path.normcase(absolute(word[:at] + "x", d)[:-1]).rpartition(os.sep)
            own = self.home.path.removeprefix(over).lstrip(os.sep).split(os.sep)[0]   # ~/brain-backup-$(date) is not ~/.brain
            return max(folder, min(UNREAD, text_kind(word))) if own.startswith(name) else OUT
        kind, m = min(UNREAD, text_kind(word)), _SUBST.match(word)
        if m is None:
            return kind
        if m[3] and self._sources(m[3]):   # given by the call: $T/.brain/public-check is where T is
            return self._var(m[3])
        return max(kind, self._var(m[3]) if m[3] else UNREAD if self._leads(m[1] or m[2] or "", d) else OUT)

    def _leads(self, text: str, d: str) -> bool:
        """Whether what a text gives (a substitution, an assignment) may be a proof's path: not a count, a date, a bare name."""
        if _NO_PATH.search(text) and not re.search(r"[;&\n`]|\|\||\$\(", text.strip().removeprefix("$(")):
            return False
        listed = _LISTED.match(text)   # ls of a folder: bare names; of a file: its path
        return not (listed and os.path.isdir(absolute(listed[1], d))) and self.holds(text, d)

    def _values(self, name: str) -> list[str]:
        """The values of a variable the call gives plain words alone (B=~/.brain, for d in a b); [] when one is computed."""
        sources = self._sources(name, self.text) if not _SETS.search(self.text) else []
        out: list[str] = []
        for source in (_known(s.strip().replace("$$", "1")) for s in sources):
            if not re.fullmatch(r"[\w./:~,@+ '\"\\-]+", source) or name.isdigit():
                return []
            looped = re.search(rf"\bfor {re.escape(name.removeprefix('__'))} in\b", self.text)
            words = re.findall(r"'[^']*'|\"[^\"]*\"|[^\s'\"]+", source)
            if len(words) != 1 and not looped:
                return []
            out += [w.strip("'\"") for w in words]
        return list(dict.fromkeys(out)) if len(out) <= 24 else []

    def _var(self, name: str) -> int:
        """What a variable of the call may name: UNREAD when a text that gives it its value names a proof, or when the
        guard knows none (a read, a function's parameter) and the call has to do with one."""
        if name in self.asking:
            return OUT
        if name.isdigit() or name in "@*":
            to = re.search(r"\bset\s+--\s([^;\n]*)", self.text)
            return UNREAD if self.given or to and self.holds(to[1], self.cwd) else OUT
        self.asking.add(name)
        try:
            sources = self._sources(name)
            if sources or name in os.environ and self.shell != "ps":   # PowerShell's $path is no $env:Path
                return UNREAD if any(self._leads(s, self.cwd) for s in sources) else OUT
            if name in SHELL_SETS or name.lower() in SHELL_SETS:
                return OUT
            if self.over and self.over._sources(name):
                return self.over._var(name)
            return UNREAD if self.given or self.holds(self.command, self.cwd) else OUT
        finally:
            self.asking.discard(name)

    def _sources(self, name: str, *texts: str) -> list[str]:
        """The texts the call gives the variable ``name`` (or __name: _settle): its assignments, a loop's list."""
        n = re.escape(name.removeprefix("__"))
        if self.shell == "ps":
            rx = rf"(?i)\$(?:\w+:)?{n}(?:\.\w+|\[[^\]]*\])?\s*[+]?=(?!=)\s*|\bforeach\s*\(\s*\${n}\s+in\s+"   # $x.Path = ... too
            return [_statement_from(t, m.end()) for t in texts or (self.command, self.text) for m in re.finditer(rx, t)]
        rx = rf"(?:^|[\s;&|({{]){n}(?:\[[^\]]*\])?\+?=({_INNER}|(?:\${_INNER}|`[^`]*`|\"(?:[^\"\\]|\\.)*\"|'[^']*'|[^\s;&|'\"])*)|" \
            rf"\bfor\s+{n}\s+in\s+([^;\n]*)"
        return list(dict.fromkeys(next(x for x in m.groups() if x is not None) for t in texts or (self.plain, self.text) for m in re.finditer(rx, t)))

    def _lost(self) -> bool:
        """Whether the call goes into a folder of the home by a name the guards' reader does not follow (cd "$(...)"): what it
        then writes by a relative name is unread."""
        if self.lost is None:
            self.lost = False
            gone = re.findall(r"(?i)(?:^|[;&|(\n{]\s*)(?:cd|chdir|pushd|sl|set-location|push-location)\s+(?:-(?:Literal)?Path\s+)?((?:\([^)\n]*\)|\"(?:[^\"\\]|\\.)*\"|\$\([^)]*\)|[^\s;&|)'\"])+)", self.text)
            either = re.findall(r"(?:cd|pushd)\s+([^\s;&|]+)[^;&|\n]*\|\|\s*(?:cd|pushd)\b", self.text)   # cd A || cd B: one or the other
            self.lost = any(self.kind(w.strip('"'), self.cwd) >= HOLDER for w in [*(w for w in gone if re.search(r"[$`]", _known(w))), *either])
        return self.lost

    def holds(self, text: str, d: str) -> bool:
        """Whether a text (a substitution, a statement, a list) names a proof or a folder that holds one, or runs in one."""
        text = _PATTERN.sub(r"\1 ", text)   # grep -l '~/.brain/public-check' docs: what it looks for, not where
        if text_kind(text) >= HOLDER or self.path_kind(d) >= HOLDER:
            return True
        if any(self.kind(f"${v}", d) >= UNREAD for v in re.findall(r"\$(?!env:)(\w+)", text) if self._sources(v)):
            return True
        words = {w for seg in g.segments(text, self.shell == "ps") for w in seg}
        return any(self.kind(w, d) >= HOLDER for w in words if re.search(r"[\\/~$]", w) and len(w) < 1024)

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
            words = words[1:] if g._prog(words[0]) == "winpty" else words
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
        if self.shell != "ps" and re.search(r"\s", words[0]):   # c='cp x y'; $c: the reader gives it as one word
            texts.append((" ".join(words), "bash", d))
        if prog in ("ssh", "plink") and (remote := g._ssh_remote(args)):
            texts.append((" ".join(remote), "bash", d))
        if g._reads_stdin(prog, args, sh):
            fed = self._fed()
            if not fed and any("|" in s and self.holds(s, at) for s, at in self._statements(prog)):
                return f"{prog} on what it is given"   # find X | sed 's/^/rm /' | sh
            texts += [(x, "ps" if g.SHELLS.get(prog) == "ps" else "bash", d) for x in fed]
        for text, shell, folder in texts if self.depth < 4 else ():
            others = " ".join(a for a in args if a != text)
            given = self.given and bool(re.search(r"[@*]|\$\d", others)) or any(self.kind(a, d) >= HOLDER for a in args if a != text)
            call = Call(text, shell, folder, self.home, over=self, given=given)
            if call.near() and (what := call.why()):
                return f"{prog}: {what}"
        return ""

    def _fed(self) -> list[str]:
        """What the call may feed the input of a program that runs it: a heredoc (not one a cat, a tee, git... takes for itself), a
        here-string, the words echo and printf give a pipe, PowerShell's strings."""
        fed = []
        for m in re.finditer(r"([^\n]*)<<-?\s*(['\"]?)([\w.\-]+)\2([^\n]*)\n", self.command):
            taken = re.search(r"(?:^|[;&|(]\s*)(?:cat|tee|git|gh|glab|brain|jq|curl)\b[^|;&]*$", m[1])
            if not (taken and "|" not in m[4]):
                end = re.compile(r"^[ \t]*" + re.escape(m[3]) + r"[ \t]*\r?$", re.M).search(self.command, m.end())
                fed.append(self.command[m.end():end.start() if end else len(self.command)])
        for words, _ in self.cmds:
            if "<<<" in words[:-1]:
                fed.append(words[words.index("<<<") + 1])
            if "|" in self.command and g._prog(words[0]) in g.STDIN_FEEDERS:
                fed.append(" ".join(a for a in words[1:] if not a.startswith("-")))
        if self.shell == "ps" and "|" in self.command:
            fed += re.findall(r"@['\"]\r?\n([\s\S]*?)\n['\"]@", self.command) + re.findall(r"(?:^|[;\n]\s*)(?:'([^'\n]+)'|\"[^\"\n]+\")\s*\|", self.command)
        return list(dict.fromkeys(fed))

    def _does(self, words: list[str], d: str, sh: str) -> str:
        """What one simple command does to a proof."""
        if "<<<" in words[:-1]:
            k = words.index("<<<")
            words = [*words[:k], *words[k + 2:]]
        prog, args = g._prog(words[0]), words[1:]
        if sh == "ps" and re.search(r"\s", words[0]) and not re.search(r"[\\/]", words[0]):
            return ""   # a string, no program
        if _runs_brain(words):   # the engine's own command names no proof's path (brain review prep --out PATH writes one)
            hit = next((b.partition("=")[2] or b for a, b in zip(["", *args], args, strict=False) if re.match(
                r"--(?:out|to|path|file|dest)", b if "=" in b else a) and self.kind(b, d) >= UNREAD), "")
            return f"brain on {hit}" if hit else ""
        if sh == "ps" and (prog in g.PS_WRITERS or prog in g.PS_ALIASES and not words[0].lower().endswith(".exe")):
            return self._links(prog, args, d) or self._writes(prog, words, d, sh)   # what no text says plainly: stamppwsh.writes
        lang = self.fp._lang(prog) or ("python" if prog == "-" or prog[:1] in ("", "$") and {"-c", "-"} & set(args[:-1]) | {*args[-1:]} & {"-"} else "")   # "$PY" -c CODE
        return self._output(prog, args, d) or self._links(prog, args, d) or self._takes(prog, words, d) or self._writes(prog, words, d, sh) or (
            self._code(lang, prog, args, d) if lang else self._git(words, d) if prog == "git" else self._find(args, d, sh) if prog == "find" else
            self._other(prog, words, d))

    def _output(self, prog: str, args: list[str], d: str) -> str:
        """The file an option of a program that only reads writes (diff --output, find -fprint, curl --trace)."""
        for a, b in zip(args, [*args[1:], ""], strict=False) if prog not in tokenguard.SEARCHERS and prog != "ls" else ():
            name, eq, value = a.partition("=")
            if _OUTPUT.fullmatch(name) and self.kind(value if eq else b, d) >= UNREAD:
                return f"{prog} {name} {value if eq else b}"
        return ""

    def _links(self, prog: str, args: list[str], d: str) -> str:
        """A link or a drive that gives a proof, or a folder that holds one, another name."""
        found = self.fp.link_words(prog, args) or ()
        hit = next((w for w in found if self.kind(w, d) >= HOLDER), "")
        return f"{prog} of {hit}" if hit else ""

    def _takes(self, prog: str, words: list[str], d: str) -> str:
        """A removal, a move, a copy or an extraction: what it takes away and where it lands, a folder's name included."""
        for t in self.fg._removed(prog, words):
            kind = self.kind(t, d)
            if kind and not (prog in self.fg.REMOVERS and kind == PROOF and self.home.rebuilt(absolute(t, d))):
                return f"{prog} of {t}"
        if self.shell == "cmd" or prog in ("robocopy", "xcopy"):
            words = [w for w in words if not re.fullmatch(r"/{1,2}[A-Za-z][\w:+-]*", w)]   # /E, /y
        pos = self.fg._positional(words)[0]
        if prog in RENAMERS and self.shell == "cmd":   # ren PATH NAME
            return self.lands(prog, pos[1:2], os.path.dirname(pos[0]) or ".", d, False) if len(pos) > 1 else ""
        if prog == "rename":   # util-linux's and Perl's: rename FROM TO FILE...
            return next((f"rename of {w}" for w in pos if self.kind(w, d) >= UNREAD), "")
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
        hit = next((w for w in [*read[1:], "."] if self.kind(w, d) >= HOLDER), "")   # -C DIR, -CDIR, -xC DIR
        return f"{prog} into {hit}" if hit else ""

    def lands(self, prog: str, sources: list[str], dest: str, d: str, whole: bool) -> str:
        """Where a copy or a move lands: a proof, a path the guard cannot read, or in a folder that holds one, or over the
        home, under a name that makes one."""
        kind = self.kind(dest, d)
        if kind >= UNREAD:
            return f"{prog} into {dest}"
        for src in sources if kind else ():
            name = re.split(r"[\\/]", src)[-1]
            if (whole and kind == HOLDER) if name in ("", ".", "..") else self.kind(f"{dest.rstrip('/')}/{name}", d) >= HOLDER:
                return f"{prog} of {src} into {dest}"
        return ""

    def _writes(self, prog: str, words: list[str], d: str, sh: str) -> str:
        """A plain write (guards.writes) into a proof, a target the guard cannot read, or a folder that holds one for what
        lands files in it."""
        if prog in self.fg.COPIERS | self.fg.MOVERS | self.fg.REMOVERS:
            return ""
        plain = sh == "ssh" or prog in ("curl", "wget") and words[0].lower().endswith(".exe")   # not PowerShell's alias
        for what, target in g.writes(words, d, "bash" if plain else sh):
            if "$PSItem" in getattr(target, "what", "") and (prog in g.PS_WRITERS or prog in g.PS_ALIASES):
                continue   # stamppwsh knows what the pipe gives
            if isinstance(target, g.Unresolved):
                if target.what in ("its input", "a path the code computes", "its encoded command"):
                    continue   # a pipeline's (stamppwsh), inline code's (_code)
                kind, text = self.kind(target.what, d), target.what
            else:
                kind, text = self.path_kind(str(target)), str(target)
                kind = UNREAD if self._lost() and g._under(text, os.path.abspath(d)) else kind
            if kind >= UNREAD or kind == HOLDER and prog in LANDING:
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

        if lang in ("perl", "ruby") and any(re.match(r"-[a-z0-9]*i", a) for a in args) and (
                hit := next((a for a in args if self.kind(a, d) >= UNREAD), "")):
            return f"{prog} -i on {hit}"
        used = {v for x in codes for v in re.findall(r"\$\{?(?!env:)(\w+)", x)}   # the shell gives the code its variables
        near = self.path_kind(d) >= HOLDER or self._lost() or any(self._var(v) >= UNREAD for v in used if self._sources(v)) or self.holds(self.command, d) and bool(re.search(r"environ|getenv|process\.env|stdin|input\(", " ".join(codes)))
        for text in codes:
            if (near or stampcode.concerns(text, argv, kind)) and (what := stampcode.writes(lang, text, argv, kind, command)):
                return f"{prog}'s code ({what})"
        return ""

    def _git(self, words: list[str], d: str) -> str:
        """git writing in a folder that holds a proof: run there, or given one's path."""
        folder, sub, args = g.git_parts(words, d) or (d, "status", [])
        if made := next((v for v in g._option_values(args, ("--output", "-o", "--file", "-f")) if self.kind(v, folder) >= UNREAD), ""):
            return f"git {sub} into {made}"
        if sub in g.GIT_READS or sub in ("hash-object", "commit", "tag", "notes", "push", "fetch", "remote", "config", "branch", "add"):
            return ""   # they write git's own folder
        if sub in _BRANCHES:   # a commit's name, a message: no path; a file it names by a folder is one
            args = [a for a in args if re.match(r"[~/\\.]|[A-Za-z]:", a) and not re.search(r"\s", a)]
        args = [*args, *g._option_values(words, ("-C", "--work-tree"))]   # one it cannot resolve: git -C "$d"
        hit = folder if self.path_kind(folder) >= HOLDER or self._lost() else next((a for a in args if self.kind(a, folder) >= HOLDER), "")
        return f"git {sub} in {hit}" if hit else ""

    def _find(self, args: list[str], d: str, sh: str) -> str:
        """find's -delete and -exec on a folder that holds a proof: what it runs, {} a file of the folder it starts from."""
        while args and re.fullmatch(r"-[HLP]|-O\d", args[0]):
            args = args[1:]
        k = next((i for i, a in enumerate(args) if a[:1] in "-(!"), len(args))
        near = next((s for s in args[:k] or ["."] if self.kind(s, d) >= HOLDER), "")
        if not near and not any(self.kind(w, d) >= HOLDER for w in args[k:]):
            return ""
        if near and "-delete" in args[k:] and not self.home.rebuilt(absolute(near, d)):
            return f"find -delete in {near}"
        for i in (i for i, a in enumerate(args) if a in ("-exec", "-execdir", "-ok", "-okdir")):
            end = next((j for j in range(i + 1, len(args)) if args[j] in (";", "+")), len(args))
            if what := self._runs(args[i + 1:end], near, d, sh):
                return f"find {args[i]}: {what}"
        return ""

    def _runs(self, ran: list[str], near: str, d: str, sh: str) -> str:
        """What find or fd runs on each file of the folder ``near`` ('' for one that holds no proof)."""
        each = f"{near.rstrip('/')}/{UNKNOWN}" if near else "."
        ran = [w.replace("{}", each) for w in ran] if any("{}" in w for w in ran) else [*ran, each] if ran else []
        return self._nested(ran, d, sh) or self._does(ran, d, sh) if ran else ""

    def _other(self, prog: str, words: list[str], d: str) -> str:
        """A program given a proof, or a folder that holds one, that the guard does not know to only read it."""
        args = words[1:]
        if prog in ("sed", "awk", "gawk", "mawk"):
            return self._program(prog, args, d)
        if bodies := [_braced(self.text, m.end()) for m in re.finditer(rf"(?:^|[\s;])(?:function\s+)?{re.escape(prog)}\s*\(\)\s*\{{", self.text)]:
            if self.depth < 4 and any(self.kind(a, d) >= HOLDER for a in args):   # a function of its own, given one
                return next(filter(None, (Call(x, "bash", d, self.home, over=self, given=True).why() for x in bodies)), "")
            return ""
        if prog == "fd" and (at := next((i for i, a in enumerate(args) if a in ("-x", "-X", "--exec", "--exec-batch")), None)) is not None:
            return self._runs(args[at + 1:], next((a for a in args[:at] if self.kind(a, d) >= HOLDER), ""), d, "bash")   # fd . X -x PROGRAM
        if self._reads(prog, words):
            return ""
        if self.path_kind(d) == PROOF:
            return f"{prog} in {d}"
        if prog in ("zip", "7z"):
            args = [a for a in args if not a.startswith("-") and a != "a"][:1]   # the archive it makes
        elif prog == UNKNOWN:   # what code runs and no one can read: with a proof it names
            args = [a for a in args if UNKNOWN not in a]
        hit = next((a for a in args if self.kind(a, d) >= HOLDER), "")
        return f"{prog} on {hit}" if hit else ""

    def _reads(self, prog: str, words: list[str]) -> bool:
        """Whether a program only reads what it is given, is a script of the session's own, or was judged before (a writer)."""
        args = words[1:]
        if prog in g.SHELLS or SCRIPT.search(words[0]) or prog in {*g.WRITERS, *self.fg.COPIERS, *self.fg.MOVERS, *self.fg.REMOVERS}:
            return True
        if prog == "yq":
            return not any(re.match(r"-\w*i|--in-?place", a) for a in args)
        if prog in ("gzip", "gunzip", "xz", "zstd", "bzip2"):
            return any(re.match(r"-\w*[clt]|--stdout", a) for a in args)
        if prog == "gh":
            return not {"download", "clone", "cp"} & {*args}
        if self.shell == "ps" and not re.match(r"[a-z]", prog):   # a value, a member (stamppwsh.writes), but for « & $git ... »
            return not re.search(rf"&\s*{re.escape(words[0])}\s", self.text)
        own = self.shell == "ps" and re.search(rf"(?i)\bfunction\s+{re.escape(prog)}\b", self.command)
        return prog in READERS or self.shell == "ps" and bool(PS_READS.match(prog)) and not own

    def _program(self, prog: str, args: list[str], d: str) -> str:
        """The file a sed or an awk program writes, or the command it runs, where that is a proof's."""
        if prog == "sed":   # w FILE, wFILE: GNU takes both
            texts = [b for a, b in zip(["", *args], args, strict=False) if re.fullmatch(r"-\w*e|--expression", a)] or [
                a for a in args if not a.startswith("-")][:1]
            made = [m[1] for a in texts for m in re.finditer(r"(?:^|[;\n{}\d$/!])\s*[wW]\s*([^\s;}]+)", a)]
        else:   # each word of a program that writes or runs, and awk -v f=PATH
            given = [a.partition("=")[2] for a in args if re.match(r"(?:-v)?\w+=", a)]
            made = [w for a in args if self.fp.AWK_RUNS.search(a) or self.fp.AWK_WRITES.search(a) for w in
                    [*re.findall(r"[^\s'\"{};|]+", a), *given]]
        here = self.path_kind(d) >= HOLDER   # else a word with no folder is no path
        return f"{prog} (its program writes a file)" if any(self.kind(w, d) >= HOLDER for w in made if here or re.search(r"[\\/]", w)) else ""


def _braced(text: str, at: int) -> str:
    """What a { opened just before ``at`` holds, its quotes aside."""
    bare = re.sub(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"", lambda m: "\0" * len(m[0]), text)
    depth = 0
    for k in range(at, len(bare)):
        depth += (bare[k] == "{") - (bare[k] == "}")
        if depth < 0:
            return text[at:k]
    return text[at:]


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
    if re.search(r",\s", word):
        return [word]   # prose: no list
    if "$(" in word or "`" in word:
        return [word.partition("=")[2] if re.match(r"--?[\w-]+=", word) else word]
    m = re.match(r"^-[A-Za-z]{1,2}(?=[\\/~.$]|[A-Za-z]:)", word)
    return [w for w in tokenguard._candidates(word) if not w.startswith("-")] + ([word[m.end():]] if m else [])


_KNOWN = re.compile(r"\$(?:\{(HOME|BRAIN_HOME)\}|(HOME|BRAIN_HOME)\b|(?i:env:(HOME|USERPROFILE|BRAIN_HOME|LOCALAPPDATA|TEMP|TMP)\b))")


def _known(word: str) -> str:
    """``word`` with the variables that name the home, or a folder over it, read from the environment."""
    def value(m: re.Match) -> str:
        name = (m[1] or m[2] or m[3]).upper()
        return os.environ.get(name) or (os.path.expanduser("~") if name in ("HOME", "USERPROFILE") else m[0])
    word = DEVICE.sub("", word)
    return _KNOWN.sub(value, word) if "$" in word else word

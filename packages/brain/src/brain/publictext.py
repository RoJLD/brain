"""The public text guard (wi-brain-owner-name-in-public, the ``public`` guard's ``message`` check of brain.guards): the
owner's name, and any other private term, never enters a public repo through a commit's message or a pull request's
text.

The ``commit`` check reads the files a commit records; its message was read later, by ``brain check --public
--history`` before the push, when a message can only change by making the branch again (the lesson
les-brain-owner-name-in-public regressed that way), and a pull request's text only at ``brain merge-ready``, once
published. This check reads both in the call that writes them:

- git: ``commit``, ``merge``, ``tag`` and ``notes`` in a checkout whose branch pushes to a repo of config.json's
  ``public.repos``: ``-m``, ``-F`` and ``--trailer``;
- gh: ``pr`` create (new), edit, comment, review, merge, close, reopen and revert, ``issue`` create (new), edit,
  comment, close and reopen, ``release`` create (new) and edit, ``label`` create and edit, ``repo`` edit, on a repo of
  ``public.repos``: the title, the body, the notes, the comment, the description and their files. The repo is the pull
  request's or issue's URL when one is given, else ``-R``, else ``GH_REPO``, else the checkout's.

Where a text comes from is one model (_Call), run over the call's commands in order: the words themselves; a variable
the call set (an assignment, ``read``, ``printf -v``, PowerShell's ``$x = ...``) or the environment holds; what
``$(...)``, backticks, ``<(...)`` or PowerShell's ``(...)`` prints; stdin, from a pipe, a heredoc, a here-string or
``<``, and what xargs makes of it; a file, as the call's earlier commands leave it (a redirection, tee, cp, mv, ln,
Set-Content, Add-Content, Out-File, Copy-Item), else as it is on the disk. It knows what cat, head, tail, echo, printf,
Get-Content and their like print, the paths pwd, dirname, basename, mktemp, Join-Path and ``git rev-parse`` print, and
the replacement of a literal text (``s/A/B/`` of sed and ``perl -p``, ``-replace``, ``.Replace``) and ForEach-Object's
script block; not what another program does.

What it does not know is a mark in the text (_Call.unknown) with what it may be: the texts the call gave the program
that makes or changes it (none: nothing of the call is in it, and wc or sha256sum print none), any file the call wrote
for a file whose name is not known, any heredoc for a variable nobody set. Those are read instead, and the refusal says
so. A folder that is not known is the one the command runs in, as for the other guards. The texts of a call are bounded
(BUDGET): past it they are unknown, so a call that doubles a variable costs no more than another.

Each text passes the line checks of ``brain check --public`` (brain.public.scan_lines: the denied terms, the owner's
name among them from ``identity.owner`` by brain.denylist, e-mail addresses, home folders, secrets, and in a git message
the personal graph's ids: a pull request's text may name them, its ``Contract:`` lines have to), a literal ``\\n``,
``\\t`` or ``\\r`` (PowerShell's `` `n``) read as white space too; the command itself never: a path in it may name a
private repo.

Not read here, and left to the checks above: a message typed in an editor, one ``-C`` or ``--fixup`` takes from another
commit, ``--fill``'s (the commits' own), ``--template`` and ``--recover``; what a program prints or writes from a source
outside the call (another ``sed`` script on a file, a script, inline code, .NET's File class), a command run from a
script or by ssh; a bash array, ``${X:-...}``, a loop's variable, one an earlier branch of an ``if`` set, what a loop,
an ``if`` or a function prints, a function's arguments, the redirections of ``exec``, PowerShell's splatting and
Set-Variable; a repo ``GIT_DIR`` names, a commit in a folder or a worktree the same call makes; names (an author, a
branch, a tag, a new label, a milestone, a release's asset); and gh's other ways to publish: ``gh api``'s fields,
``gist``, ``project``, ``repo create``, ``workflow run``, ``variable``.

Override, the owner's only: ``BRAIN_GUARD_ALLOW=public:message``.
"""

from __future__ import annotations

import functools
import os
import re
import tempfile
from typing import NamedTuple

from . import config, guards, public

CHECK = "message"
SHOWN = 3   # the findings a refusal names; it counts the rest


# --- the options that hold a text ------------------------------------------------------------------------------------

class Options(NamedTuple):
    """How a command takes its texts: the short options with a value, those whose value is only ever attached (git's
    -S and -u), and, among the options, those whose value is a text, those whose value is a file that holds one, and
    the long ones with another value, where a word matters."""
    values: str
    attached: str
    text: frozenset[str]
    file: frozenset[str]
    other: frozenset[str]


def _options(values: str, text: str, file: str = "", attached: str = "", other: str = "") -> Options:
    return Options(values, attached, *(frozenset(names.split()) for names in (text, file, other)))


GIT = {
    "commit": _options("mFCct", "-m --message --trailer", "-F --file", attached="Su"),
    "merge": _options("mFsX", "-m --message", "-F --file", attached="S"),
    "tag": _options("mFu", "-m --message --trailer", "-F --file", attached="n"),
    "notes": _options("mFCc", "-m --message", "-F --file"),
}
_BODY = "-F --body-file"
GH = {
    ("pr", "create"): _options("aBbFHlmprRtT", "-t --title -b --body", _BODY),
    ("pr", "edit"): _options("BbFmRt", "-t --title -b --body", _BODY),
    ("pr", "comment"): _options("bFR", "-b --body", _BODY),
    ("pr", "review"): _options("bFR", "-b --body", _BODY),
    ("pr", "merge"): _options("AbFRt", "-t --subject -b --body", _BODY),
    ("pr", "close"): _options("cR", "-c --comment"),
    ("pr", "reopen"): _options("cR", "-c --comment"),
    ("pr", "revert"): _options("bFRt", "-t --title -b --body", _BODY),   # a later gh's (2.46 has none)
    ("issue", "create"): _options("abFlmpRtT", "-t --title -b --body", _BODY),
    ("issue", "edit"): _options("bFmRt", "-t --title -b --body", _BODY),
    ("issue", "comment"): _options("bFR", "-b --body", _BODY),
    ("issue", "close"): _options("cRr", "-c --comment"),
    ("issue", "reopen"): _options("cR", "-c --comment"),
    ("release", "create"): _options("FnRt", "-t --title -n --notes", "-F --notes-file"),
    ("release", "edit"): _options("FnRt", "-t --title -n --notes", "-F --notes-file"),
    ("label", "create"): _options("cdR", "-d --description"),
    ("label", "edit"): _options("cdnR", "-d --description -n --name"),
    ("repo", "edit"): _options("dh", "-d --description -h --homepage",
                               other="--add-topic --remove-topic --default-branch --visibility"),
}
GH |= {(noun, "new"): GH[noun, "create"] for noun in ("pr", "issue", "release")}   # gh's own aliases
_REPO = re.compile(r"[\w.-]+/[\w.-]+")
_URL = re.compile(r"https?://(?:www\.)?github\.com/([\w.-]+/[\w.-]+)/(?:pull|issues)/\d+")


def texts(args: list[str], how: Options) -> tuple[list[str], list[str], list[str]]:
    """(the texts, the files that hold one, the other words) that ``args`` give: ``-m x``, ``-mx``, ``-am x``,
    ``--message x``, ``--message=x`` and a long option shortened as git takes it (``--mes``); ``--`` ends the
    options."""
    out: tuple[list[str], list[str], list[str]] = ([], [], [])
    i = 0
    while i < len(args) and args[i] != "--":
        name, value = _option(args[i], how)
        if name and value is None:
            i += 1
            value = args[i] if i < len(args) else ""
        if name in how.text:
            out[0].append(value or "")
        elif name in how.file:
            out[1].append(value or "")
        elif not name and not args[i].startswith("-"):
            out[2].append(args[i])
        i += 1
    out[2].extend(args[i + 1:])
    return out


def _option(word: str, how: Options) -> tuple[str, str | None]:
    """(the option ``word`` is, the value it holds; None: the next word); ('', None) when it takes no value here. A
    long option ``how`` does not name is none: its value is then read as a word, and a command whose words name its
    repo by more than a URL (gh repo edit) names them all."""
    if word.startswith("--"):
        name, eq, value = word.partition("=")
        full = next((o for o in sorted(how.text | how.file | how.other) if o.startswith("--") and
                     (o == name or (len(name) > 4 and o.startswith(name)))), "")
        return full, value if eq else None
    if word.startswith("-"):
        for k, letter in enumerate(word[1:], 1):
            if letter in how.values:
                return f"-{letter}", word[k + 1:].removeprefix("=") or None
            if letter in how.attached:   # -Sabc: abc is the key, no cluster of options
                break
    return "", None


# --- a call's quoting ------------------------------------------------------------------------------------------------

# Marks no command text holds (check drops its control characters): around what a substitution runs, an empty string
# (it ends a variable's name too), a text that cannot be known (then the number of what it may be, _Call.unknown), a
# file that is what a command prints, and the first word of a { ...; } group.
SUB, END, NIL, UNKNOWN, PROC, KEEP = "\x02", "\x03", "\x04", "\x05", "\x06", "\x07"
_CONTROL = re.compile(r"[\x00-\x08]")
_FIRST = 0x100000   # the number after UNKNOWN, as a character no text is made of: no edit of the call changes it
_MARK = re.compile("\x05([\U00100000-\U0010FFFF]?)")
DEPTH = 12   # the nesting read, of quotes in substitutions and of shells in shells; deeper is UNKNOWN
# What is quoted keeps nothing the shell's syntax would read: each such character is moved to a private code point, one
# plane further for each substitution around it.
_PLANES = [[c, *(0xE000 + (k << 8) + c for k in range(DEPTH + 2))] for c in range(1, 128)
           if not (chr(c).isalnum() or c == ord("_"))]
_HIDE = {a: b for p in _PLANES for a, b in zip(p, p[1:], strict=False)}
_SHOW = {b: a for a, b in _HIDE.items()}
_HEREDOC = re.compile(r"""<<-?[ \t]*(?:(['"])(.+?)\1|(\\?)([\w.-][^\s"'`$\\;&|<>()]*))""")
_NAME = re.compile(r"\$(\{)?(\w+)(?(1)\})")
_PS_NAME = re.compile(r"\$(\{)?(?:(?:script|global|local|private|using|variable):)?((?:env:)?\w+)(?(1)\})", re.I)
_PLAIN = re.compile(r"""[^\s"'$`\\#(){}<>;&|@]+""")
_SPECIAL = re.compile(r'["$`\\]')   # what a double-quoted text does not hold as it is
_ANSI = re.compile(r"\$'((?:[^'\\]|\\.)*)'?", re.S)
_PS_LITERAL = re.compile(r"'((?:[^']|'')*)'?")
_PS_ESCAPES = {"n": "\n", "r": "\r", "t": "\t"}
# What comes before the script block of a cmdlet a pipe feeds, up to its brace.
_PS_BLOCK = re.compile(r"(?:^|[\s|;(){}])(?:foreach-object|foreach|%|where-object|where|\?)"
                       r"(?:\s+-\w+(?:\s+\d+)?)*\s*$", re.I)


class _Lexer:
    """A shell text with its quoting resolved: what is left bare is the shell's syntax, for guards.segments to split.
    A quoted text is hidden (_HIDE) but for its variables, a substitution is ``SUB code END`` with its code hidden once
    more, and a heredoc a here-string of its body. The heredocs' bodies, and PowerShell's here-strings, join
    ``docs``."""

    def __init__(self, text: str, powershell: bool, docs: list[str], depth: int = 0):
        self.s, self.i, self.ps, self.docs, self.depth = text, 0, powershell, docs, depth
        self.unclosed: set[str] = set()   # the closing tags looked for and not found
        self.block = -1                   # where the last script block of a piped cmdlet ends

    def code(self, close: str = "") -> str:
        """The commands from here to the unquoted ``close``, else to the end."""
        out: list[str] = []
        tags: list[tuple[str, bool, int]] = []
        opened = 0
        while self.i < len(self.s):
            c = self.s[self.i]
            if c == close and not opened:
                self.i += 1
                break
            if not self.ps and self.s.startswith("<<", self.i):
                m = None if self.s.startswith("<<<", self.i) else _HEREDOC.match(self.s, self.i)
                if m:
                    tags.append((m[2] or m[4], bool(m[1] or m[3]), len(out) + 1))
                out += [" <<< ", NIL, " "] if m else [" <<< "]
                self.i = m.end() if m else self.i + 2 + self.s.startswith("<<<", self.i)
                continue
            out.append(self._bare(c))
            if c == "\n" and tags:
                for tag, literal, at in tags:
                    out[at] = self._body(tag, literal, close)
                tags = []
            elif c in ("{}" if self.ps else "()") and out[-1] == c:
                opened = max(opened + (1 if c in "({" else -1), 0)
        return "".join(out)

    def _body(self, tag: str, literal: bool, close: str) -> str:
        """A heredoc's body, read up to its closing tag (``EOF)`` too in a substitution, as bash). Without one, the rest
        of the text as it is, which is read on too (``<<`` may be a shift of bash's arithmetic); once for a text: a
        body in a body would double what there is to read each time."""
        ends = r"[ \t]*\r?(?:$|(?=\)))" if close == ")" else r"[ \t]*\r?$"
        m = None if tag in self.unclosed or len(self.unclosed) > DEPTH else \
            re.compile(r"^[ \t]*" + re.escape(tag) + ends, re.M).search(self.s, self.i)
        if not m:
            body = "" if self.unclosed else self.s[self.i:]
            self.unclosed.add(tag)
            self.docs.append(body)
            return NIL + body.translate(_HIDE)
        body = self.s[self.i:m.start()]
        self.i = m.end() + self.s.startswith("\n", m.end())
        self.docs.append(body)
        return NIL + body.translate(_HIDE) if literal else _Lexer(body, False, self.docs, self.depth).quoted("")

    def _bare(self, c: str) -> str:
        """The piece at the cursor, outside quotes."""
        s, i = self.s, self.i
        begins = i == 0 or s[i - 1] in " \t\r\n;&|()`"
        if c in "'\"$@" and (text := self._string(c)) is not None:
            return text
        if (held := self._held(c, False)) is not None:
            return held
        if c == "#" and begins:
            j = s.find("\n", i)
            self.i = len(s) if j < 0 else j
            return ""
        if self.ps and (c == "(" or s.startswith("@(", i)):
            self.i += 1 + (c == "@")
            return self._nested(")")
        if self.ps and c == "{" and self._piped(i):
            self.i += 1
            block, self.block = self._nested("}"), self.i
            return f" {block} "
        if not self.ps and s.startswith("<(", i):
            self.i += 2
            return PROC + self._nested(")")
        if not self.ps and begins and (c == "}" or c == "{" and s[i + 1:i + 2].isspace()):   # a group, as ( ... )
            self.i += 1
            return ")" if c == "}" else f"({KEEP};"
        m = _PLAIN.match(s, i)
        self.i = m.end() if m else i + 1
        return m[0] if m else c

    def _piped(self, i: int) -> bool:
        """Whether the brace at ``i`` opens a script block of ForEach-Object or Where-Object: its first, or the one
        after another (-Begin { } -Process { })."""
        return bool(_PS_BLOCK.search(self.s[max(i - 120, 0):i]) or
                    (self.block >= 0 and re.fullmatch(r"[ \t]*(?:-\w+\s*)?", self.s[self.block:i])))

    def _string(self, c: str) -> str | None:
        """The quoted string at the cursor, hidden: '...', "...", bash's $'...' and $"...", PowerShell's here-strings;
        None when there is none."""
        s, i = self.s, self.i
        if self.ps and s.startswith(("@'", '@"'), i) and s[i + 2:i + 3] in ("\r", "\n"):
            j = s.find(f"\n{s[i + 1]}@", i + 2)
            body, self.i = s[i + 2:len(s) if j < 0 else j].lstrip("\r\n"), len(s) if j < 0 else j + 3
            self.docs.append(body)
            return NIL + body.translate(_HIDE) if s[i + 1] == "'" else \
                _Lexer(body, True, self.docs, self.depth).quoted("")
        if c == "'":
            j = s.find("'", i + 1)
            m = _PS_LITERAL.match(s, i) if self.ps else None
            text = m[1].replace("''", "'") if m else s[i + 1:len(s) if j < 0 else j]
            self.i = m.end() if m else len(s) if j < 0 else j + 1
            return NIL + text.translate(_HIDE)
        if not self.ps and s.startswith("$'", i):
            m = _ANSI.match(s, i)
            self.i = m.end()
            return NIL + m[1].replace("\\'", "'").translate(_HIDE)
        if c == '"' or (not self.ps and s.startswith('$"', i)):
            self.i += 1 + (c == "$")
            return self.quoted('"')
        return None

    def quoted(self, end: str) -> str:
        """The text of a double-quoted string up to its ``end``, or of a whole heredoc or here-string ('')."""
        out = [NIL]
        while self.i < len(self.s):
            c = self.s[self.i]
            if self.ps and end and self.s.startswith('""', self.i):
                self.i += 2
                out.append('"'.translate(_HIDE))
            elif c == end:
                self.i += 1
                break
            elif (held := self._held(c, True)) is not None:
                out.append(held)
            else:
                m = _SPECIAL.search(self.s, self.i + 1)
                start, self.i = self.i, m.start() if m else len(self.s)
                out.append(self.s[start:self.i].translate(_HIDE))
        return "".join(out)

    def _held(self, c: str, quoted: bool) -> str | None:
        """The escape, the variable or the substitution at the cursor, in quotes or not; None for another piece."""
        s, i = self.s, self.i
        if c == ("`" if self.ps else "\\"):
            return self._escape(c, quoted)
        if c == "`":
            self.i += 1
            return self._nested("`")
        if c != "$":
            return None
        if s.startswith("$(", i):
            j = s.find("))", i) if not self.ps and s.startswith("$((", i) else -1
            self.i = i + 2 if j < 0 else j + 2
            return self._nested(")") if j < 0 else "0"   # an arithmetic value holds no text
        if m := (_PS_NAME if self.ps else _NAME).match(s, i):
            self.i = m.end()
            return f"${m[2]}{NIL}"
        if s.startswith("${", i):
            j = s.find("}", i)
            self.i = len(s) if j < 0 else j + 1
            return UNKNOWN
        self.i += 1
        return c.translate(_HIDE)

    def _escape(self, c: str, quoted: bool) -> str:
        after = self.s[self.i + 1:self.i + 2]
        if not self.ps and quoted and after not in ("$", "`", '"', "\\", "\n"):
            after, self.i = c, self.i - 1   # bash keeps the backslash
        self.i += 3 if self.s.startswith("\r\n", self.i + 1) else 2
        if after in ("\r", "\n"):
            return ""
        return (_PS_ESCAPES.get(after, after) if self.ps else after).translate(_HIDE)

    def _nested(self, close: str) -> str:
        if self.depth >= DEPTH:
            return UNKNOWN
        self.depth += 1
        code = self.code(close)
        self.depth -= 1
        return SUB + code.translate(_HIDE) + END


# --- where a text comes from -----------------------------------------------------------------------------------------

_HELD = re.compile(f"{SUB}([^{SUB}{END}]*){END}|\\$((?:env:)?\\w+)", re.I)
_ASSIGN = re.compile(r"([A-Za-z_]\w*)(\+?)=(.*)", re.S)
_PS_ASSIGN = re.compile(rf"(?:\[[\w.\[\]]+\] ?)?\$(env:)?(\w+){NIL}? ?(\+?)=(?!=) ?", re.I)
_PS_PARAMETER = re.compile(r"-([A-Za-z]+)(?::(.*))?", re.S)
_PS_MEMBER = re.compile(rf"\.(?:(Path|ProviderPath|FullName)|(Count|Length))\b|\.Replace{SUB}([^{SUB}{END}]*){END}",
                        re.I)
_PS_REPLACE = {"-replace", "-ireplace", "-creplace"}
SAYS = guards.STDIN_FEEDERS | {"write"}
SHOWS = {"cat", "head", "tail", "tac", "nl", "sort", "uniq", "fold", "fmt", "less", "more",
         "get-content", "gc", "type", "out-string"}
READS = {"read": "dinNptu", "mapfile": "dnOsuCc", "readarray": "dnOsuCc"}   # with their options that take a value
TEES = {"tee", "tee-object"}
PATHS = {"realpath", "readlink", "cygpath", "resolve-path", "convert-path"}   # they print their last word
EACH = {"foreach-object", "foreach", "%"}   # they run a script block on what a pipe gives them
WHERE = {"where-object", "where", "?"}      # they keep the part of it a script block chooses
COPIES = {"cp", "mv", "ln", "install", "copy-item", "move-item"}
SETS = {"set-content", "add-content", "out-file", "new-item"}   # their text: -Value, -InputObject or the pipe
ERASES = {"rm", "unlink", "shred", "truncate", "remove-item", "clear-content"}
FOLDERS = {"mkdir", "md"}
# What they print holds no text of what they read: a count, a hash, a state, a URL.
COUNTS = {"wc", "cksum", "md5sum", "sha1sum", "sha256sum", "stat", "test", "[", "[[", "cmp", "gh", "measure-object",
          "get-filehash", "test-path"}
_COUNTS_ONLY = re.compile(r"-[A-Za-z]*[cq][A-Za-z]*|--count|--quiet|--silent")   # grep's
# Programs that name a file and leave it as it is: one of them between a file's writing and its use changes nothing.
QUIET = (guards.TEXT_TOOLS - {"sed", "awk"}) | COUNTS | {"ls", "diff", "file", "chmod", "touch", "get-item", "out-null"}
SILENT = COPIES | SETS | ERASES | FOLDERS | {"chmod", "touch", "out-null", "true", "false", ":"}
_SED = re.compile(r"\s*s([/|#,:@!~%])((?:\\.|(?!\1)[^\\\n])*)\1((?:\\.|(?!\1)[^\\\n])*)\1([gIi]*)\s*(?:[;\n]|$)")
BUDGET = 4_000_000   # the characters a call's texts may hold in all, past which they are unknown: a=$a$a doubles
STEP = 2_000         # what a command costs of it
LEX = 20             # what a character of a shell's text run by the call costs of it


class Text(NamedTuple):
    """A text a command of the call writes: the command, its folder, the repo it names ('': the checkout's), and the
    texts, a mark in the place of what cannot be known (_Call.unknown)."""
    what: str
    folder: str
    slug: str
    texts: list[str]


class _Call:
    """A call run on paper, command after command: the folder, the variables and the files as each command finds them,
    and what it prints. ``found``: the texts its git and gh commands write; ``docs``: every heredoc's body."""

    def __init__(self, cwd: str):
        self.cwd, self.ps = cwd, False
        self.env: dict[str, str] = {}      # the variables the call set; "export NAME" too for an exported one
        self.prefix: dict[str, str] = {}   # those set for the command at hand alone (GH_REPO=O/R gh ...)
        self.into: tuple[str, str] | None = None   # PowerShell's variable the pipeline at hand sets, its text before
        self.files: dict[str, str] = {}    # the files the call wrote
        self.since: dict[str, int] = {}    # how many programs of ``ran`` ran before each was last written
        self.made: set[str] = set()        # the folders it made
        self.ran: list[tuple[str, str]] = []   # the programs whose writes are not known, and the texts they were given
        self.unknowns: dict[tuple[str, str], int] = {}   # what cannot be known: (its name, what it may be): its number
        self.folders: list[str] = []       # pushd's
        self.back = ""                     # the folder before the last cd: "cd -", $OLDPWD
        self.found: list[Text] = []
        self.docs: list[str] = []
        self.depth = self.temps = 0
        self.left = BUDGET

    def unknown(self, name: str, given: str = "") -> str:
        """A text that cannot be known, as a mark: ``given`` is what the call gave its source ('': nothing, so that no
        text of the call is in it; UNKNOWN: any heredoc). The mark is the same for the same ``name``, so a file a
        program names is found again by its name."""
        n = self.unknowns.setdefault((name, given), len(self.unknowns))
        return UNKNOWN + chr(_FIRST + n) if n < 0xFFFF else UNKNOWN

    def maybe(self, text: str) -> list[str]:
        """The texts of the call the unknown parts of ``text`` may be."""
        given = [g for _, g in self.unknowns]
        todo, seen, out = [text], set(), []
        while todo:
            for m in _MARK.finditer(todo.pop()):
                if m[1] in seen:
                    continue
                seen.add(m[1])
                k = ord(m[1]) - _FIRST if m[1] else -1
                held = [given[k]] if 0 <= k < len(given) else self.docs
                out += held
                todo += held
        return out

    def _spent(self, text: str) -> str:
        """``text``, or UNKNOWN once the call's texts are past BUDGET."""
        self.left -= len(text)
        return text if self.left > 0 else UNKNOWN

    def run(self, text: str, powershell: bool, stdin: str = "", cwd: str = "") -> str:
        """What the shell text ``text`` prints, run in ``cwd``."""
        if self.depth:   # the call itself is always read
            self.left -= LEX * len(text)
        if self.depth >= DEPTH or self.left <= 0:
            return UNKNOWN
        return self._walk(_Lexer(text, powershell, self.docs).code(), powershell, stdin, cwd)

    def _walk(self, code: str, powershell: bool, stdin: str = "", cwd: str = "") -> str:
        """run() for a text the lexer has read; a shell of its own: its folder and variables end with it."""
        if self.depth >= DEPTH:
            return UNKNOWN
        kept = self.cwd, self.env, self.ps, self.into, self.prefix
        self.cwd, self.env, self.ps, self.into, self.prefix = cwd or self.cwd, dict(self.env), powershell, None, {}
        self.depth += 1
        try:
            return self._commands(code, stdin)
        finally:
            self.depth -= 1
            self.cwd, self.env, self.ps, self.into, self.prefix = kept

    def _commands(self, code: str, stdin: str) -> str:
        links: dict[int, str] = {}
        printed: list[str] = []   # by command; what a pipe takes leaves it
        groups: list[tuple] = []
        closed = False            # the segment before closed a group: a redirection alone is the group's
        for k, words in enumerate(guards.segments(code, self.ps, links)):
            piped = links.get(k) == "|"
            fed = stdin
            if printed and (piped or (closed and words[0].startswith(guards.REDIRECT))):
                fed = printed.pop()
            closed = words[0] == guards.SUBSHELL[1]
            if words[0] == guards.SUBSHELL[0]:
                groups.append((self.cwd, self.env, len(printed), stdin))
                self.env, stdin = dict(self.env), fed
            elif closed and groups:
                cwd, self.env, n, stdin = groups.pop()
                self.cwd = cwd or self.cwd
                printed[n:] = ["".join(printed[n:])]
            elif words == [KEEP] and groups:   # { ...; }: no shell of its own
                _, self.env, *rest = groups.pop()
                groups.append(("", self.env, *rest))
            elif not closed:
                printed.append(self._step(words, fed, piped))
        return "".join(printed)

    def _step(self, words: list[str], stdin: str, piped: bool) -> str:
        """What one simple command prints, past its redirections and its assignments."""
        self.left -= STEP
        if self.left <= 0 and not any(guards._prog(w) in ("git", "gh") for w in words):
            return UNKNOWN
        words, stdin, outs = self._redirects(words, stdin)
        out = "" if words else stdin
        while words and words[0] in guards.RESERVED:
            words = words[1:]
        self.into = self.into if piped else None
        if self.ps and (m := _PS_ASSIGN.match(line := " ".join(words))):
            name = m[2].lower()
            self.into, words = (name, self.env.get(name, "") if m[3] else ""), line[m.end():].split(" ")
            if m[1]:
                self.env[f"export {name}"] = name
        elif not self.ps and words:
            words = self._assigned(words)
        if words and words != [""]:
            out = self._command(words, stdin)
        if self.into:
            self.env[self.into[0]] = self.into[1] + out.rstrip("\n")
        for name, append in outs:
            self._write(name, self.cwd, out, append)
        return "" if outs else out

    def _redirects(self, words: list[str], stdin: str) -> tuple[list[str], str, list[tuple[str, bool]]]:
        """(the words without the redirections, stdin past them, [(the file stdout goes to, appended)])."""
        rest: list[str] = []
        outs: list[tuple[str, bool]] = []
        i = 0
        while i < len(words):
            op = words[i].removeprefix(guards.REDIRECT)
            if op == words[i] and op != "<<<":
                rest.append(op)
                i += 1
                continue
            target = self._value(words[i + 1]) if i + 1 < len(words) else ""
            if op == "<<<":
                stdin = target
            elif op.endswith("<"):
                stdin = self._read(target, self.cwd, stdin)
            elif op[:1] not in "23456789":   # an error's own file holds no text
                outs.append((target, ">>" in op))
            i += 2
        return rest, stdin, outs

    def _assigned(self, words: list[str]) -> list[str]:
        """Bash's NAME=value words before a command, kept as its prefix; alone or after export, as the variables."""
        prog = guards._prog(words[0])
        declared = prog in guards.DECLARE
        exported = prog == "export" or (declared and any(re.match(r"-\w*x", w) for w in words[1:]))
        pairs = []
        for w in words[declared:]:
            m = _ASSIGN.fullmatch(w)
            if m:
                pairs.append((m[1], (self.env.get(m[1], "") if m[2] else "") + self._value(m[3])))
            elif not declared:
                break
        rest = [] if declared else words[len(pairs):]
        self.prefix = dict(pairs) if rest else {}
        if not rest:
            self.env.update(pairs)
        if exported:
            self.env.update({f"export {w.partition('=')[0].rstrip('+')}": w for w in words[1:]})
        return rest

    def _value(self, word: str) -> str:
        """``word`` as the command gets it: its variables and substitutions replaced by their texts."""
        out, at = [], 0
        while m := _HELD.search(word, at):
            out.append(word[at:m.start()].translate(_SHOW).replace(NIL, ""))
            text = self._variable(m[2]) if m[1] is None else self._walk(m[1].translate(_SHOW), self.ps).rstrip("\n")
            text, at = self._member(text, word, m.end()) if self.ps else (text, m.end())
            out.append(self._spent(text))
        return "".join(out) + word[at:].translate(_SHOW).replace(NIL, "")

    def _variable(self, name: str) -> str:
        if name.isdigit():   # $1, or a price in double quotes: empty here
            return ""
        if name.upper() == "PWD":
            return self.cwd
        if name == "OLDPWD" and self.back:
            return self.back
        key, seen = name, name != "_"   # bash sets _ to the program it starts: the hook's own is not the call's
        if self.ps:   # only $env:NAME reads the environment; $HOME is PowerShell's own
            if name.upper() == "HOME":
                return os.path.expanduser("~")
            seen = name.lower().startswith("env:")
            name = name[4:] if seen else name
            key = name.lower()
        value = self.env.get(key, os.environ.get(name) if seen else None)
        return self.unknown(f"${name}", UNKNOWN) if value is None else value

    def _member(self, text: str, word: str, at: int) -> tuple[str, int]:
        """(``text`` past PowerShell's members of it that ``word`` names from ``at``, where they end): .Replace(A, B), a
        path's .Path or .FullName, a count's .Count."""
        while m := _PS_MEMBER.match(word, at + word.startswith(NIL, at)):
            at = m.end()
            if m[3] is not None:
                text = self._replaced(text, [(*self._operands(m[3].translate(_SHOW)), True, False)])
            elif m[2]:
                text = self.unknown(f"{m[2]} {text}")
        return text, at

    def _operands(self, code: str) -> tuple[str, str]:
        """The two values of a PowerShell list 'A','B'; B is '' when there is one."""
        first, _, second = code.partition(",")
        return self._value(first.strip(" ")), self._value(second.partition(",")[0].strip(" "))

    def _expression(self, out: str, rest: list[str]) -> str:
        """What a PowerShell expression prints: its values, one -replace after the other applied to those before it."""
        i = 0
        while i < len(rest):
            j = i + 1
            if rest[i].lower() not in _PS_REPLACE:
                out += " " + self._value(rest[i])
            else:
                j += 1
                while j < len(rest) and (rest[j - 1].endswith(",") or rest[j].startswith(",")):
                    j += 1
                old, new = self._operands("".join(rest[i + 1:j]))
                edit = _literal(old), _literal(new, "$"), True, rest[i].lower() != "-creplace"
                out = self._replaced(out, None if None in edit else [edit])
            i = j
        return out + "\n"

    def _replaced(self, text: str, edits: list[tuple] | None) -> str:
        """``text`` with each edit (the literal text to replace, the new one, every one of a line or its first, in any
        case) done; unknown when they are not known, or grow it too much."""
        for old, new, every, fold in edits or ():
            rx = re.compile(re.escape(old), re.I * fold)
            if old and len(new) * sum(1 for _ in rx.finditer(text)) > BUDGET:
                edits = None
                break
            lines = [text] if every else text.splitlines(keepends=True)
            text = "".join(rx.sub(lambda _, new=new: new, line, 0 if every else 1) for line in lines) if old else text
        return self.unknown("an edit", text) if edits is None else self._spent(text)

    def _command(self, raw: list[str], stdin: str) -> str:
        first = self._value(raw[0])
        prog = guards._prog(first)
        if self.ps and (raw[0][:1] in ("$", NIL, SUB) or raw[0].isdigit()) and prog not in ("git", "gh"):
            return self._expression(first, raw[1:])
        if self.ps and prog in EACH | WHERE and (blocks := [w for w in raw[1:] if w.startswith(SUB)]):
            return self._block(blocks, stdin) if prog in EACH else self.unknown(" ".join(raw), self._spent(stdin))
        words = [first, *map(self._value, raw[1:])]
        args = words[1:]
        if prog in guards.CD or prog in guards.POP:
            self._cd(prog, args)
            return ""
        if not self.ps and prog in READS:   # each name is given it all
            self.env.update(dict.fromkeys(guards._getopt(args, READS[prog])[0] or ["REPLY"], stdin))
            return ""
        if prog == "printf" and args[:1] == ["-v"]:
            self.env["".join(args[1:2])] = " ".join(args[2:])
            return ""
        words = _xargs(words, stdin) if prog == "xargs" else words
        run, folder = words, self.cwd
        for run, folder, *_ in guards.actions([(words, self.cwd)], self._shell(), here=True):
            if inner := self._inner(run, folder, stdin):
                return self.run(*inner)
        self._note(run, folder, stdin, words)
        return self._prints(run, folder, stdin)

    def _block(self, blocks: list[str], stdin: str) -> str:
        """What ForEach-Object prints: its script blocks run once, in the call's own scope, with all the pipe gives as
        $_ (PowerShell runs them for each of its lines)."""
        into, held = self.into, {name: self.env.get(name) for name in ("_", "psitem")}
        self.env.update(dict.fromkeys(held, stdin.rstrip("\n")))
        out = "".join(self._commands(w.strip(SUB + END).translate(_SHOW), "") for w in blocks)
        self.into = into
        for name, value in held.items():
            self.env.pop(name, None)
            self.env.update({} if value is None else {name: value})
        return out

    def _shell(self) -> str:
        return "ps" if self.ps else "bash"

    def _cd(self, prog: str, args: list[str]) -> None:
        if prog in guards.POP:
            self.cwd = self.folders.pop() if self.folders else self.cwd
            return
        if prog in ("pushd", "push-location"):
            self.folders.append(self.cwd)
        named = [a for a in args if not a.startswith("-")]
        before = self.cwd
        if named:
            self.cwd = guards._path(_unresolved(named[0]), self.cwd)
        elif args == ["-"]:
            self.cwd = self.back or self.cwd
        elif prog == "cd" and not args:
            self.cwd = os.path.expanduser("~")
        self.back = before

    def _inner(self, run: list[str], folder: str, stdin: str) -> tuple[str, bool, str, str] | None:
        """run()'s arguments for the text a shell runs: bash -c's, eval's, the one fed to a shell; None for another
        program, and for a shell on another machine."""
        prog, args = guards._prog(run[0]), run[1:]
        if prog in guards.ELSEWHERE:
            return None
        nested = guards._nested(prog, args, folder, self._shell())
        if nested and nested[0]:
            return nested[0], nested[1] != "bash", stdin, nested[2]
        if text := guards._launched_text(prog, args):
            return text[0], text[1] == "ps", stdin, folder
        reader = guards._reads_stdin(prog, args, self._shell()) if stdin else None
        return (stdin, reader == "ps", "", folder) if reader else None

    # --- the files

    def _at(self, name: str, folder: str) -> str:
        """The file ``name`` is, one key for each of its spellings; for a name not known whole, what follows its
        known start."""
        if UNKNOWN in name:
            return os.path.normpath(name[name.index(UNKNOWN):].replace("\\", "/"))
        try:
            return os.path.normcase(os.path.realpath(guards._path(name, folder)))
        except (OSError, ValueError):
            return name

    def _read(self, name: str, folder: str, stdin: str = "") -> str:
        """The text of the file ``name`` as the call's earlier commands leave it. Unknown when a program that may write
        it ran since (it may be the text it had, or what the program was given), or when no file the call wrote has
        this name and the name is not known (it may be any of them)."""
        if name in guards.STDIN_PATHS:
            return stdin
        if name.startswith(PROC):
            return name[1:]
        if not name:
            return ""
        path = self._at(name, folder)
        if UNKNOWN in name and path not in self.files:
            return self.unknown(name, self._spent(UNKNOWN + "\n".join(self.files.values())))
        text, base = self._stored(path), re.split(r"[\\/]", name)[-1]
        ran = [given for named, given in self.ran[self.since.get(path, 0):] if base in named or base in given]
        return self.unknown(path, self._spent("\n".join([text, *ran]))) if base and ran else text

    def _stored(self, path: str) -> str:
        if path in self.files:
            return self._spent(self.files[path])
        try:   # UTF-16, Windows PowerShell's, read so too; a mark is no file's
            return self._spent(_CONTROL.sub("", guards._read_file(path, self.cwd)))
        except ValueError:
            return ""

    def _write(self, name: str, folder: str, text: str, append: bool = False) -> None:
        if name and name.lower() not in guards.DISCARD:
            path = self._at(name, folder)
            self.files[path] = (self._stored(path) if append else "") + text
            if not append:
                self.since[path] = len(self.ran)

    # --- what a program prints and writes

    def _prints(self, run: list[str], folder: str, stdin: str) -> str:
        """What the program ``run`` prints; the files it writes are written."""
        prog, args = guards._prog(run[0]), run[1:]
        name = guards.PS_ALIASES.get(prog, prog) if self.ps else prog
        if prog in SAYS:
            return " ".join(args) + "\n"
        if (path := self._locates(name, run, folder)) is not None:
            return path + "\n"
        if prog in ("sed", "perl") and (text := self._edits(prog, args, folder, stdin)) is not None:
            return text
        given = stdin + "".join(self.files.get(self._at(a, folder), "") for a in args if self.files and len(a) < 1024)
        if name not in QUIET:
            self._saves(name, run, folder, stdin, given)
        if name in TEES:
            return stdin
        if prog in SHOWS:
            return "".join(self._read(a, folder, stdin) for a in args if a == "-" or not a.startswith("-")) or stdin
        if name not in QUIET | SILENT:
            self.ran.append(("\n".join(args), given))
        if name in SILENT:
            return ""
        if name in COUNTS or (prog == "grep" and any(_COUNTS_ONLY.fullmatch(a) for a in args)):
            given = ""
        said = "" if args else prog   # `Name` in double quotes: a name in Markdown's code marks, run by mistake
        return said + self.unknown(" ".join(run), self._spent(given)) + "\n"

    def _locates(self, name: str, run: list[str], folder: str) -> str | None:
        """The path a program prints when that is what it does; None for another program."""
        args = run[1:]
        plain = [a for a in args if not a.startswith("-")]
        if name in ("mktemp", "new-temporaryfile") or name.endswith("::gettempfilename"):
            self.temps += 1
            path = os.path.join(tempfile.gettempdir(), f"tmp.mktemp{self.temps}")
            if any(re.match(r"-[a-z]*d|--directory", a) for a in args):
                self.made.add(self._at(path, folder))
            return path
        if name in ("pwd", "get-location", "gl"):
            return folder
        if name in PATHS:
            return "".join(args[-1:])
        if name == "join-path":
            return "/".join(plain)
        if name in ("dirname", "basename", "split-path"):
            path = "".join(plain[:1]).rstrip("/")
            if name == "basename" or any(a.lower() == "-leaf" for a in args):
                return os.path.basename(path).removesuffix("".join(plain[1:2]))
            return os.path.dirname(path) or (path if UNKNOWN in path else ".")
        if name == "git" and (parts := guards.git_parts([_unresolved(w) for w in run], folder)):
            return _git_path(parts[2], parts[0]) if parts[1] == "rev-parse" else None
        return None

    def _edits(self, prog: str, args: list[str], folder: str, stdin: str) -> str | None:
        """What sed, or perl -p, prints when all its script does is to replace literal texts (s/A/B/g), its files
        edited under -i; None for another script or option."""
        sed = prog == "sed"
        pos, opts = guards._getopt(args, "efl" if sed else "eEIMmrC", ("expression", "file", "line-length"),
                                   optional="i" if sed else "i0lx")
        names = {o for o, _ in opts}
        if names - ({"-e", "--expression", "-i", "--in-place", "-E", "-r", "-s", "-u"} if sed else {"-e", "-p", "-i"}):
            return None
        pos = [a for a in pos if a]   # macOS's sed -i ''
        scripts = [v for o, v in opts if o in ("-e", "--expression")]
        if not scripts and sed:
            scripts, pos = pos[:1], pos[1:]
        edits = _replacements("\n".join(scripts)) if sed or "-p" in names else None
        if edits is None:
            return None
        if names & {"-i", "--in-place"}:
            for a in pos:
                self._write(a, folder, self._replaced(self._read(a, folder), edits))
            return ""
        return self._replaced("".join(self._read(a, folder, stdin) for a in pos) if pos else stdin, edits)

    def _saves(self, name: str, run: list[str], folder: str, stdin: str, given: str) -> None:
        """Write the files ``run`` writes (guards.writes): with their text for tee, a copy and PowerShell's cmdlets,
        without any for what erases them, else unknown: the text they have, or what the program was ``given``."""
        args = run[1:]
        if name in FOLDERS or (name == "new-item" and any(a.lower() == "directory" for a in args)):
            self.made.update(self._at(a, folder) for a in args if not a.startswith("-"))
            return
        if name in COPIES:
            self._copies(name, args, folder)
            return
        append = name == "add-content" or any(a.lower() in ("-a", "--append", "-append") for a in args)
        for _, path in guards.writes(run, folder, self._shell()):
            if isinstance(path, guards.Unresolved):
                continue
            if name in TEES:
                text = stdin
            elif name in SETS:
                text = stdin + _ps_value(args) + "\n"
            else:
                text = "" if name in ERASES else \
                    self.unknown(path, self._spent(f"{self._stored(self._at(path, folder))}\n{given}"))
            self._write(path, folder, text, append)

    def _copies(self, name: str, args: list[str], folder: str) -> None:
        """Write what cp, mv, ln, install, Copy-Item or Move-Item copies, in the folder it names under its own name."""
        into = None
        if name in guards.PS_WRITERS:
            named, sources = _ps_args(args)
            into, path = _ps_named(named, "destination"), _ps_named(named, *guards._PATH)
            sources = [s for w in ([path] if path else []) + sources for s in w.split(",") if s]
        else:
            sources, opts = guards._getopt(args, *guards.WRITERS[name][1:3])
            folders = [v for o, v in opts if o in guards._T]
            into = f"{folders[0]}/" if folders else None
        if into is None:
            into = sources.pop() if len(sources) > 1 else "."
        there = self._at(into, folder)
        inside = len(sources) > 1 or into.endswith(("/", "\\")) or there in self.made or os.path.isdir(there)
        for s in sources:
            name = re.split(r"[\\/]", s)[-1]
            self._write(f"{into}/{name}" if inside else into, folder, self._read(s, folder))

    # --- git and gh

    def _note(self, run: list[str], folder: str, stdin: str, words: list[str]) -> None:
        """Keep the texts a git or gh command writes. ``words``: the command with its wrappers (env GH_REPO=O/R gh)."""
        prog, args = guards._prog(run[0]), run[1:]
        how, what, slug = None, "", ""
        if prog == "git" and (parts := guards.git_parts([_unresolved(w) for w in run], folder)):
            folder, verb, rest = parts
            how, what, args = GIT.get(verb), f"git {verb}", run[len(run) - len(rest):]
        elif prog == "gh":
            verbs = guards._first(args, ("-R", "--repo", "--hostname"))[:2]
            how, what = GH.get(tuple(verbs)), f"gh {' '.join(verbs)}"
        if not how:
            return
        given, files, others = texts(args, how)
        if prog == "gh":
            slug = self._repo(verbs[0], args, others, words[:len(words) - len(run)])
        given += [self._read(f, folder, stdin) for f in files]
        self.found.append(Text(what, folder, slug, given))

    def _repo(self, noun: str, args: list[str], others: list[str], before: list[str]) -> str:
        """The repo a gh command names: its pull request's or issue's URL, gh repo edit's word, -R, GH_REPO (a variable
        gh sees: exported, or already the environment's); '' for the checkout's, and when it cannot be known."""
        url = next((m for w in others if (m := _URL.match(w))), None)
        if url and noun in ("pr", "issue"):
            return url[1]
        named = next((w for w in others if _REPO.fullmatch(w) or public.repo_slug(w)), "") if noun == "repo" else \
            guards._new_value(args, ("-R", "--repo"))
        wrapped = next((w[8:] for w in before if w.startswith("GH_REPO=")), "")
        name, env = "gh_repo" if self.ps else "GH_REPO", os.environ.get("GH_REPO")
        if f"export {name}" in self.env or (env is not None and not self.ps):
            env = self.env.get(name, env)
        slug = (named or wrapped or self.prefix.get("GH_REPO") or env or "").removeprefix("=")
        return "" if UNKNOWN in slug else public.repo_slug(slug) or slug


def _unresolved(word: str) -> str:
    """``word`` as guards reads one it cannot resolve: a path is then the folder it is read in."""
    return _MARK.sub("$(?)", word)


def _git_path(asked: list[str], folder: str) -> str | None:
    """The path ``git rev-parse`` prints for --show-toplevel, --git-dir and --git-path X, read without running it;
    None for another question, or in no checkout."""
    asked = [a for a in asked if not a.startswith("--path-format")]
    top = folder
    while not os.path.exists(git := os.path.join(top, ".git")):
        if os.path.dirname(top) == top:
            return None
        top = os.path.dirname(top)
    if asked == ["--show-toplevel"]:
        return top
    if not os.path.isdir(git):   # a worktree's: a file that names it
        git = os.path.join(top, guards._read_file(git, top).partition("gitdir:")[2].strip())
    return os.path.join(git, *asked[1:2]) if asked[:1] in (["--git-dir"], ["--absolute-git-dir"], ["--git-path"]) \
        else None


def _literal(pattern: str, special: str = ".[]*^$+?(){}|\\&@") -> str | None:
    """The text a pattern stands for when it is a literal one, its escapes read; None when it holds a character of
    ``special``, or an escape that is more than the character it escapes (\\n, and sed's \\| or \\()."""
    out = []
    for m in re.finditer(r"\\(.)|.", pattern, re.S):
        if m[0] in special if m[1] is None else m[1].isalnum() or m[1] in "(){}|+?<>":
            return None
        out.append(m[1] or m[0])
    return "".join(out)


def _replacements(script: str) -> list[tuple] | None:
    """The edits (_Call._replaced) a sed or perl script of s/A/B/ commands makes; None when it holds anything else."""
    out, at = [], 0
    while at < len(script):
        m = _SED.match(script, at)
        old, new = (_literal(m[2]), _literal(m[3], "&$@\\")) if m else (None, None)
        if not old or new is None:
            return None
        out.append((old, new, "g" in m[4], "i" in m[4].lower()))
        at = m.end()
    return out


def _xargs(words: list[str], stdin: str) -> list[str]:
    """xargs' ``words`` with those it adds from its input: in the place of -I's word, else at the end."""
    words = words if guards._unwrap(words) else [*words, "echo"]   # its own default
    k = next((i for i, w in enumerate(words) if w.startswith(("-I", "-i", "--replace"))), None)
    if k is not None:
        what = words[k][2:] or "".join(words[k + 1:k + 2]) if words[k].startswith("-I") else "{}"
        grown = len(stdin) * sum(w.count(what) for w in words)
        return [w.replace(what, stdin.strip()) for w in words] if what and grown < BUDGET // 10 else words
    whole = re.search("['\"]", stdin) or any(w.startswith(("-0", "-d", "--null", "--delimiter")) for w in words)
    return words + ([stdin.strip()] if whole else stdin.split())


def _ps_args(args: list[str]) -> tuple[dict[str, str], list[str]]:
    """(the parameters a cmdlet is given, by the name typed, the other words)."""
    named, others, i = {}, [], 0
    while i < len(args):
        m = _PS_PARAMETER.fullmatch(args[i])
        if not m:
            others.append(args[i])
        else:
            p, value = m[1].lower(), m[2]
            if value is None and any(t.startswith(p) for t in guards.PS_VALUES):
                i += 1
                value = "".join(args[i:i + 1])
            named[p] = value or ""
        i += 1
    return named, others


def _ps_named(named: dict[str, str], *names: str) -> str | None:
    """The value of the parameter ``names`` are, its name shortened or not."""
    return next((v for p, v in named.items() if any(n.startswith(p) for n in names)), None)


def _ps_value(args: list[str]) -> str:
    """The text a cmdlet of SETS is given: -Value's or -InputObject's, else the word after the path."""
    named, others = _ps_args(args)
    value = _ps_named(named, "value", "inputobject")
    if value is not None:
        return value
    return others[-1] if len(others) > 1 or (others and _ps_named(named, *guards._PATH) is not None) else ""


# --- the check -------------------------------------------------------------------------------------------------------

_LITERAL_SPACE = re.compile(r"\\[ntr]|`[ntr]")
# The line checks take a time that grows with the square of a word's length: a longer one is read in parts, each with
# the end of the one before, so that a term is whole in one of them.
_LONG_WORD = re.compile(r"\S{500}(?=\S)")


def _findings(text: str, rules) -> list[str]:
    """The findings of a text, also read with its literal \\n, \\t, \\r (`n, `t, `r) as white space: a term glued to one
    (\\nName) is the term."""
    text = _LONG_WORD.sub(lambda m: f"{m[0]} {m[0][-60:]}", _MARK.sub(" ", text))
    spaced = _LITERAL_SPACE.sub(" ", text)
    return [f.text() for t in dict.fromkeys((text, spaced))
            for f in public.scan_lines("<text>", enumerate(t.splitlines(), 1), rules)]


def _slug(folder: str) -> str:
    try:
        return guards.push_slug(folder)
    except ValueError:   # a folder no system call takes
        return ""


def check(cmds, powershell: bool = False, command: str = "", cfg=None, cwd: str = "") -> str | None:
    """The refusal of a call that writes a private term in a public repo's commit message or pull request text, or
    None. ``cwd``: the folder the call starts in, else its first command's (``cmds``, guards.calls)."""
    cfg = cfg if cfg is not None else config.load()
    if not public.public_repos(cfg):
        return None
    call = _Call(cwd or (cmds[0][1] if cmds else os.getcwd()))
    call.run(_CONTROL.sub("", command.encode("utf-8", "replace").decode("utf-8")), powershell)
    pushed, rules_of = functools.cache(_slug), functools.cache(lambda slug: public.rules(cfg, slug))
    scan = functools.cache(lambda text, slug: _findings(text, rules_of(slug)))
    for what, folder, slug, given in call.found:
        if not any(given):
            continue
        slug = slug or pushed(folder)
        if not public.is_public(slug, cfg):
            continue
        # a pull request's Contract: line names the private ADR it must (brain.contracts): as brain merge-ready, no
        # graph id is read in a text of gh
        ids = slug if what.startswith("git ") else ""
        found, where, also = dict.fromkeys(f for t in given for f in scan(t, ids)), "its text holds", ""
        if not found:
            found = dict.fromkeys(f for t in given for s in call.maybe(t) for f in scan(s, ids))
            where = ("where its text comes from cannot be read, it may be a heredoc of the call or another text the "
                     "call gives a program, and one holds")
            also = ". If a command of this call takes it out, run that command first, in a call of its own"
        if found:
            more = f" and {len(found) - SHOWN} more" if len(found) > SHOWN else ""
            return (f"{what} refused: {where} what {slug}, a public repo (config.json public.repos), must not: "
                    f"{'; '.join(list(found)[:SHOWN])}{more}. Reword it (« the owner », an invented name) before it is "
                    f"written: a commit's message changes only by making the commit again{also}")
    return None

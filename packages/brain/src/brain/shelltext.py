"""The quoting of a shell text, bash's or PowerShell's, resolved (wi-brain-owner-name-in-public, for
brain.calltext): what guards.segments, which splits commands and unquotes as it goes, does not keep.

:class:`Lexer` gives the text back with what is quoted hidden, in private code points, each substitution as a nested
text and each heredoc as a here-string: what is left bare is the shell's syntax, which guards.segments then splits.
"""

from __future__ import annotations

import re

# --- the marks and the code points ------------------------------------------------------------------------------------

# Marks no command text holds (publictext.check drops its control characters): around what a substitution runs, an empty
# string (it ends a variable's name too), a text that cannot be known (then the number of what it may be:
# calltext.Call.unknown), a file that is what a command prints, and the first word of a { ...; } group.
SUB, END, NIL, UNKNOWN, PROC, KEEP = "\x02", "\x03", "\x04", "\x05", "\x06", "\x07"
CONTROL = re.compile(r"[\x00-\x08]")
FIRST = 0x100000   # the number after UNKNOWN, as a character no text is made of: no edit of the call changes it
MARK = re.compile("\x05([\U00100000-\U0010FFFF]?)")
DEPTH = 12   # the nesting read, of quotes in substitutions and of shells in shells; deeper is UNKNOWN
# What is quoted keeps nothing the shell's syntax would read: each such character is moved to a private code point, one
# plane further for each substitution around it.
_PLANES = [[c, *(0xE000 + (k << 8) + c for k in range(DEPTH + 2))] for c in range(1, 128)
           if not (chr(c).isalnum() or c == ord("_"))]
_HIDE = {a: b for p in _PLANES for a, b in zip(p, p[1:], strict=False)}
SHOW = {b: a for a, b in _HIDE.items()}
_HEREDOC = re.compile(r"""<<-?[ \t]*(?:(['"])(.+?)\1|(\\?)([\w.-][^\s"'`$\\;&|<>()]*))""")
_NAME = re.compile(r"\$(\{)?(\w+)(?(1)\})")
_PS_NAME = re.compile(r"\$(\{)?(?:(?:script|global|local|private|using|variable):)?((?:env:)?\w+)(?(1)\})", re.I)
_PLAIN = re.compile(r"""[^\s"'$`\\#(){}<>;&|@]+""")
_SPECIAL = re.compile(r'["$`\\]')   # what a double-quoted text does not hold as it is
_ANSI = re.compile(r"\$'((?:[^'\\]|\\.)*)'?", re.S)
_CODED = re.compile(r"\\(?:(\\)|x([0-9a-fA-F]{1,2})|u([0-9a-fA-F]{1,4})|([0-7]{1,3}))")   # $'\x5a', $'\u005a', $'\132'
# Where a ${...} ends: what counts in it, by what is open: the ${...} itself (bash pairs its apostrophes in double
# quotes and in a heredoc too; dash takes them as characters there, "'"), a double-quoted text, a $(...) or a
# parenthesis in it. Backticks end at the next one.
_ANYWHERE = r"\\.|`(?:[^`\\]|\\.)*`|\$[{(]"
_LITERAL = r"\$'(?:[^'\\]|\\.)*'|'[^']*'"
_COUNTS = {
    "{": re.compile(rf'{_ANYWHERE}|{_LITERAL}|["}}]', re.S),
    '"': re.compile(rf'{_ANYWHERE}|"', re.S),
    "'": re.compile(rf'{_ANYWHERE}|["}}]', re.S),
    "(": re.compile(rf'{_ANYWHERE}|{_LITERAL}|(?<![^\s;&|()])#[^\n]*|<<<?|["()\n]', re.S),
}
_CLOSES = {"{": "}", "'": "}", '"': '"', "(": ")"}
_ARRAY = re.compile(r"(?:^|[\s;&|(])[A-Za-z_]\w*\+?=$")
_PS_LITERAL = re.compile(r"'((?:[^']|'')*)'?")
_PS_ESCAPES = {"n": "\n", "r": "\r", "t": "\t"}
# What comes before the script block of a cmdlet a pipe feeds, up to its brace.
_PS_BLOCK = re.compile(r"(?:^|[\s|;(){}])(?:foreach-object|foreach|%|where-object|where|\?)"
                       r"(?:\s+-\w+(?:\s+\d+)?)*\s*$", re.I)


def _decoded(m: re.Match) -> str:
    """The character an escape of $'...' stands for; a control one is a space (the marks are control characters)."""
    if m[1]:
        return m[0]
    code = int(m[2] or m[3], 16) if m[2] or m[3] else int(m[4], 8)
    return chr(code) if code >= 32 else " "


def _closing(s: str, start: int, lost: set[str], dash: bool = False) -> int:
    """The place of the brace that ends the ``${...}`` at ``start`` of ``s``: past the quotes, the substitutions and the
    other ``${...}`` it holds, a brace alone counting for nothing; -1 when none does. The body of a heredoc in a
    substitution counts for nothing (an apostrophe in it opens no quote); ``lost``: the tags no line closes, kept by the
    caller so that each is looked for once. ``dash``: the ``${...}`` is in double quotes, read as dash does."""
    at, held = start + 2, ["'" if dash else "{"]   # what is open, the last inside the others
    tags: list[str] = []
    while m := _COUNTS[held[-1]].search(s, at):
        at, piece = m.end(), m[0]
        if piece == _CLOSES[held[-1]]:
            held.pop()
            if not held:
                return m.start()
        elif piece == "<<" and (h := _HEREDOC.match(s, m.start())):
            at = h.end()
            tags.append(h[2] or h[4])
        elif piece == "\n":
            for tag in tags if len(lost) <= DEPTH else ():
                end = None if tag in lost else re.compile(
                    r"^[ \t]*" + re.escape(tag) + r"[ \t]*\r?(?:$|(?=\)))", re.M).search(s, at)
                at = end.end() if end else at
                lost.update(() if end or tag in lost else (tag,))
            tags = []
        elif piece in ("${", "$(", "(", '"'):
            held.append("'" if dash and piece == "${" and held[-1] in "'\"" else piece[-1])
    return -1


class Lexer:
    """A shell text with its quoting resolved: what is left bare is the shell's syntax, for guards.segments to split.
    A quoted text is hidden (_HIDE) but for its variables, a substitution is ``SUB code END`` with its code hidden once
    more (``${...}`` too, its code from the ``${``), an array's words what ``echo`` prints of them, and a heredoc a
    here-string of its body. The heredocs' bodies, and PowerShell's here-strings, join
    ``docs``."""

    def __init__(self, text: str, powershell: bool, docs: list[str], depth: int = 0, dash: bool = False):
        self.s, self.i, self.ps, self.docs, self.depth = text, 0, powershell, docs, depth
        self.unclosed: set[str] = set()   # the closing tags looked for and not found
        self.endless = 0                  # the ${...} that never close
        self.lost: set[str] = set()       # the heredocs' tags a ${...} looked for and did not find
        self.dash, self.forked = dash, False   # read as dash reads "${N:-it's}"; whether bash reads one otherwise
        self.block = -1                   # where the last script block of a piped cmdlet ends

    def code(self, close: str = "") -> str:
        """The commands from here to the unquoted ``close``, else to the end."""
        out: list[str] = []
        tags: list[tuple[str, bool, int]] = []
        opened, pair = 0, "{}" if self.ps else "()"
        while self.i < len(self.s):
            c = self.s[self.i]
            if c == close and not opened:
                self.i += 1
                break
            if not self.ps and self.s.startswith("<<", self.i):
                tags += self._fed(out)
                continue
            out.append(self._bare(c))
            if c == "\n" and tags:
                for tag, literal, at in tags:
                    out[at] = self._body(tag, literal, close)
                tags = []
            elif c in pair and out[-1] == c:
                opened = max(opened + (1 if c == pair[0] else -1), 0)
        return "".join(out)

    def _fed(self, out: list[str]) -> list[tuple[str, bool, int]]:
        """The ``<<`` at the cursor, put in ``out`` as a here-string: [(its closing tag, whether its body is literal,
        the place of its body in ``out``)] for a heredoc, [] for a here-string."""
        here = self.s.startswith("<<<", self.i)
        m = None if here else _HEREDOC.match(self.s, self.i)
        self.i = m.end() if m else self.i + 2 + here
        out += [" <<< ", NIL, " "] if m else [" <<< "]
        return [(m[2] or m[4], bool(m[1] or m[3]), len(out) - 2)] if m else []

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
        if literal:
            return NIL + body.translate(_HIDE)
        inner = Lexer(body, False, self.docs, self.depth, self.dash)
        text = inner.quoted("")
        self.forked |= inner.forked
        return text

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
        if (group := self._ps_group(c) if self.ps else self._bash_group(c, begins)) is not None:
            return group
        m = _PLAIN.match(s, i)
        self.i = m.end() if m else i + 1
        return m[0] if m else c

    def _ps_group(self, c: str) -> str | None:
        """PowerShell's ``(...)``, ``@(...)`` or script block of a piped cmdlet at the cursor; None for another."""
        if c == "(" or self.s.startswith("@(", self.i):
            self.i += 1 + (c == "@")
            return self._nested(")")
        if c == "{" and self._piped(self.i):
            self.i += 1
            block, self.block = self._nested("}"), self.i
            return f" {block} "
        return None

    def _bash_group(self, c: str, begins: bool) -> str | None:
        """Bash's ``<(...)``, the words of an array (``a=(...)``), or a brace of a ``{ ...; }`` group (as ``( ... )``) at
        the cursor; None for another."""
        if c == "(" and _ARRAY.search(self.s[max(self.i - 80, 0):self.i]):
            self.i += 1
            return " ".translate(_HIDE) + self._nested(")", "echo ")
        if self.s.startswith("<(", self.i):
            self.i += 2
            return PROC + self._nested(")")
        if begins and (c == "}" or (c == "{" and self.s[self.i + 1:self.i + 2].isspace())):
            self.i += 1
            return ")" if c == "}" else f"({KEEP};"
        if c in "{}":   # in a word it is a character as another: HEAD^{tree}, repos/{owner}
            self.i += 1
            return c.translate(_HIDE)
        return None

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
            return self._here_string()
        if c == "'":
            j = s.find("'", i + 1)
            m = _PS_LITERAL.match(s, i) if self.ps else None
            text = m[1].replace("''", "'") if m else s[i + 1:len(s) if j < 0 else j]
            self.i = m.end() if m else len(s) if j < 0 else j + 1
            return NIL + text.translate(_HIDE)
        if not self.ps and s.startswith("$'", i):
            m = _ANSI.match(s, i)
            self.i = m.end()
            return NIL + _CODED.sub(_decoded, m[1].replace("\\'", "'")).translate(_HIDE)
        if c == '"' or (not self.ps and s.startswith('$"', i)):
            self.i += 1 + (c == "$")
            return self.quoted('"')
        return None

    def _here_string(self) -> str:
        """PowerShell's here-string at the cursor, up to its closing mark on a line of its own."""
        s, i = self.s, self.i
        j = s.find(f"\n{s[i + 1]}@", i + 2)
        body, self.i = s[i + 2:len(s) if j < 0 else j].lstrip("\r\n"), len(s) if j < 0 else j + 3
        self.docs.append(body)
        return NIL + body.translate(_HIDE) if s[i + 1] == "'" else Lexer(body, True, self.docs, self.depth).quoted("")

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
            return self._parameter(quoted)
        self.i += 1
        return c.translate(_HIDE)

    def _parameter(self, quoted: bool) -> str:
        """The ``${...}`` at the cursor, up to its brace: a text for calltext.Call to expand. One that never closes ends
        at the first brace there is, so that the rest of the call is read; past DEPTH of them, so does any other."""
        start, j = self.i, -1
        if not self.ps and self.endless < DEPTH:
            j = _closing(self.s, start, self.lost)
            if quoted and "'" in self.s[start:j if j >= 0 else None]:
                other = _closing(self.s, start, self.lost, True)
                self.forked |= other != j
                j = other if self.dash else j
            self.endless += j < 0
        j = self.s.find("}", start) if j < 0 else j
        self.i = len(self.s) if j < 0 else j + 1
        return UNKNOWN if j < 0 or self.ps else SUB + self.s[start:j].translate(_HIDE) + END

    def _escape(self, c: str, quoted: bool) -> str:
        after = self.s[self.i + 1:self.i + 2]
        if not self.ps and quoted and after not in ("$", "`", '"', "\\", "\n"):
            after, self.i = c, self.i - 1   # bash keeps the backslash
        self.i += 3 if self.s.startswith("\r\n", self.i + 1) else 2
        if after in ("\r", "\n"):
            return ""
        return (_PS_ESCAPES.get(after, after) if self.ps else after).translate(_HIDE)

    def _nested(self, close: str, before: str = "") -> str:
        """The text up to ``close`` as one to run; past ``before``, as the words of one command."""
        if self.depth >= DEPTH:
            return UNKNOWN
        self.depth += 1
        code = self.code(close)
        self.depth -= 1
        code = before + code.replace("\n", " ") if before else code
        return SUB + code.translate(_HIDE) + END

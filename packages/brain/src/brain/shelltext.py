"""What a shell runs in the text of a call, for the door of a merge (brain.mergedoor; docs/merge-driver.md, « Merges are
written plainly »). The door judges a call before anything in it runs, so it must tell a command from a text that only
names one: ``git commit -m 'gh pr merge 7 is refused'`` merges nothing, and the same text between backticks does.

:func:`read` gives, for bash or for PowerShell:

- ``mask``: the text, as long as it is, with what is no bare word of a command blanked. A quoted text, an escaped
  character, a substitution and an arithmetic are ``\\x01``; a comment, a heredoc's body, a line continuation and a
  descriptor copy (2>&1) are spaces;
- ``inner``: the code the shell runs inside what was blanked, for the caller to read in turn: ``$( )`` and backticks,
  bare, in a double-quoted string or in the body of a heredoc whose tag is not quoted; ``<( )``; PowerShell's ``( )``,
  ``$( )`` and ``@( )``, in an expanding string or here-string too. Each with whether it stands in the open: the code
  inside a string is never a command written plainly;
- ``bodies``: the heredocs' bodies, which a shell may be given to run;
- ``sure``: False where the text cannot be followed, or where what follows depends on more than its text: a quote, a
  bracket or a heredoc that never ends, a ``case`` inside a substitution, a heredoc closed by ``EOF)``, bash's
  ``${ cmd; }``, PowerShell's ``--%``, a ``#`` glued to a word before a quote, substitutions nested by the dozen. What
  comes after is then no safe reading: the door refuses such a call when its text names a merge.

Pure text, zero token: nothing is run, no file is read.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

DEEPEST = 12       # substitutions inside one another; deeper, and the text is not read
PROBES = 300       # how many (( are looked at for their )); more, and the text is not read
ARITHMETIC = 4000  # the longest (( )) looked for
SINGLE, DOUBLE = "'\u2018\u2019\u201a\u201b", '"\u201c\u201d\u201e'   # PowerShell's quotes: the curly ones count too
COPY = re.compile(r"[\d*]?[<>]&(?:\d+-?|-)(?![\w.#])")
TICKS = re.compile(r"`([^`\\]*(?:\\.[^`\\]*)*)`", re.S)
ANSI = re.compile(r"\$'[^'\\]*(?:\\.[^'\\]*)*'", re.S)
PATTERN = re.compile(r"\$\{!?(?:\w+|[@*#?!$-])(?:\[[^\]]*\])?[#%/^,]")   # ${x#...}: its quotes are quotes, in a string too
CASE = re.compile(r"(?:^|[\s;|&(){}\x01])case(?:[\s\x01]|\Z)")   # its patterns' ) would close the substitution
TEST = re.compile(r"(?:\A|[;|&\n({)`]|(?:\A|[\s;|&(])(?:if|then|while|until|do|else|elif|!|time(?:\s+-p)?))\s*\Z")   # before a [[
QUOTED = re.compile(r"'[^']*'|\"[^\"]*\"")
JOINS = re.compile(r"\$\\\n[({]|<\\\n<|\$\{[^}\n]{1,80}@P\}")   # an operator cut in two by a line continuation; ${x@P} runs x's text
OPENS, GOES_ON = re.compile(r"[$@]?\("), re.compile(r"`\r?\n")   # PowerShell's brackets and line continuation
HERE = re.compile(rf"@([{SINGLE}{DOUBLE}])[^\S\r\n]*\r?\n")
COMMA = re.compile(r",\s*\Z")
LONE_CR = re.compile(r"\r(?!\n)")   # a line's end for PowerShell, in a comment and before '@ too
GLUED = re.compile(rf"[^\n]*[`@(){{}}$<>{SINGLE}{DOUBLE}]")   # what a # that may open a comment would hide, or not


@dataclass(frozen=True)
class Reading:
    mask: str
    inner: tuple[tuple[str, bool], ...]   # (the code, whether it stands in the open, in no string)
    bodies: tuple[str, ...]               # bash's heredocs, as they are written: what a command reads
    sure: bool


@lru_cache(maxsize=64)
def read(text: str, powershell: bool = False) -> Reading:
    """``text`` as its shell reads it (module docstring). Never raises."""
    r = (_PowerShell if powershell else _Bash)(text)
    if (LONE_CR if powershell else JOINS).search(text):
        r.sure = False
    r.code(0)
    return Reading("".join(r.out), tuple(r.inner), tuple(r.bodies), r.sure)


class _Reader:
    def __init__(self, text: str):
        self.t, self.n, self.out = text, len(text), list(text)
        self.inner: list[tuple[str, bool]] = []
        self.bodies: list[str] = []
        self.sure = True
        self.depth = self.level = self.probes = self.quiet = 0   # quiet: to there, a # hides nothing

    def code(self, i: int, close: str = "") -> int:
        raise NotImplementedError

    def blank(self, a: int, b: int, by: str = " ") -> int:
        b = min(b, self.n)
        self.out[a:b] = by * (b - a)
        return b

    def lost(self) -> int:
        """The text cannot be followed from here: its end."""
        self.sure = False
        return self.n

    def nested(self, i: int, bare: bool) -> int:
        """Read the code of a substitution from ``i``, past its opening bracket, kept in ``inner``: where its ) is."""
        if self.depth >= DEEPEST:
            return self.lost()
        self.depth += 1
        k = self.code(i, ")")
        self.depth -= 1
        if CASE.search("".join(self.out[i:k])):
            self.sure = False
        if not self.depth:   # what is deeper is read with the code that holds it
            self.inner.append((self.t[i:k], bare))
        return k


class _Bash(_Reader):
    def code(self, i: int, close: str = "") -> int:
        """Read commands from ``i`` to the ) that closes them (``close``), or to the end: where that is."""
        t, n, start, brackets = self.t, self.n, True, 0   # start: a word may begin here, so # opens a comment
        tags: list[tuple[str, bool, bool]] = []
        while i < n:
            c = t[i]
            if start and c == "[" and t.startswith("[[", i) and t[i + 2:i + 3] in (" ", "\t", "\n") and \
                    TEST.search("".join(self.out[max(0, i - 40):i])):
                i, start = self.condition(i), False
                continue
            if c == ")" and close and not brackets:
                self.sure = self.sure and not tags
                return i
            if c == "\\":
                line = t.startswith("\n", i + 1)   # a continuation: the word before it goes on
                if t.startswith("\r", i + 1):
                    self.sure = False   # the \r is escaped, not the line's end
                i, start = self.blank(i, i + 2, " " if line and start else "\x01"), start and line
            elif c == "'":
                k = t.find("'", i + 1)
                i, start = self.blank(i, k + 1 if k > 0 else self.lost(), "\x01"), False
            elif c == '"':
                i, start = self.blank(i, self.text(i + 1, '"', '"', n), "\x01"), False
            elif c in "$`":
                k = self.expansion(i, "", n)
                i, start = self.blank(i, k, "\x01") if k > i + 1 else k, False
            elif c == "#" and start:
                self.sure = self.sure and t[i - 1:i] not in ("(", "|")   # (#, |#: a comment, or a pattern's character
                k = t.find("\n", i)
                i = self.blank(i, n if k < 0 else k)
            elif c in "<>" or (start and c.isdigit() and COPY.match(t, i)):
                i, start = self.redirection(i, tags)
            elif t.startswith("&>", i):
                i, start = self.blank(i, i + 1), True
            elif c == "\n":
                for tag in tags:
                    i = self.body(i + 1, *tag)
                i, start, tags = i + 1 if not tags else i, True, []
            elif c == "(" and self.arithmetic(i):
                i, start = self.blank(i, self.text(i + 2, "))", "", n), "\x01"), True
            else:
                if c == "(" and t[i - 1:i] in ("?", "*", "+", "@", "!"):
                    self.sure = False   # a pattern, its # no comment
                brackets += (c == "(") - (c == ")" and brackets > 0)
                i, start = i + 1, c in " \t;|&()"
        if close:
            self.sure = False
        return n

    def condition(self, i: int) -> int:
        """Blank what ``[[`` at ``i`` tests, its quotes and substitutions read, its ( | and # no marks: past its ]]."""
        t, j = self.t, i + 2
        while j < self.n:
            c = t[j]
            if c == "\\":
                j += 2
            elif c == "'":
                k = t.find("'", j + 1)
                j = k + 1 if k > 0 else self.lost()
            elif c == '"':
                j = self.text(j + 1, '"', '"', self.n)
            elif c in "$`":
                j = max(self.expansion(j, "", self.n), j + 1)
            elif t.startswith("]]", j) and t[j - 1] in " \t\n" and t[j + 2:j + 3] in ("", " ", "\t", "\n", ";", "&", "|", ")"):
                self.blank(i + 2, j, "\x01")
                self.blank(i + 2, i + 3)
                self.blank(j - 1, j)
                return j + 2
            else:
                j += 1
        return self.blank(i + 2, self.lost(), "\x01")

    def redirection(self, i: int, tags: list[tuple[str, bool, bool]]) -> tuple[int, bool]:
        t = self.t
        if m := COPY.match(t, i):
            return self.blank(i, m.end()), True
        if t.startswith(("<(", ">("), i):
            return self.blank(i, self.nested(i + 2, True) + 1, "\x01"), False
        if t.startswith("<<<", i):
            return i + 3, True
        if t.startswith("<<", i):
            return self.heredoc(i, tags), True
        if t.startswith((">&", ">|", "<&"), i):
            self.blank(i + 1, i + 2)
            return i + 2, True
        return i + 1, True

    def heredoc(self, i: int, tags: list[tuple[str, bool, bool]]) -> int:
        """Read ``<<TAG`` at ``i``, its tag as bash makes it of quoted and bare pieces, into ``tags``: its end."""
        t, n = self.t, self.n
        dash = t.startswith("-", i + 2)
        j, tag, quoted = i + 2 + dash, "", False
        while t[j:j + 1] in (" ", "\t"):
            j += 1
        while j < n and t[j] not in " \t\n;&|<>()":
            c = t[j]
            if c in "'\"":
                k = t.find(c, j + 1)
                piece, quoted = t[j + 1:k], True
                if k < 0 or (c == '"' and re.search(r"[\\$`]", piece)):
                    return self.lost()
                tag, j = tag + piece, k + 1
            elif c == "\\":
                tag, quoted, j = tag + t[j + 1:j + 2], True, j + 2
            else:
                self.sure = self.sure and c not in "$`"
                tag, j = tag + c, j + 1
        self.sure = self.sure and (quoted or bool(tag)) and "\n" not in tag
        tags.append((tag, dash, quoted))
        return self.blank(i, j)

    def body(self, i: int, tag: str, dash: bool, quoted: bool) -> int:
        """Blank the heredoc's body at ``i`` and its closing line: the end of that line. Bash runs the substitutions of
        a body whose tag is not quoted."""
        t, n, j = self.t, self.n, i
        while True:
            k = t.find("\n", j)
            k = n if k < 0 else k
            line = t[j:k]
            while not quoted and k < n and (len(line) - len(line.rstrip("\\"))) % 2:   # the next line joins it
                e = t.find("\n", k + 1)
                e = n if e < 0 else e
                line, k = (line.lstrip("\t") if dash else line)[:-1][:len(tag) + 1] + t[k + 1:e], e
            line = line.lstrip("\t") if dash else line
            if line == tag:
                break
            if self.depth and line.startswith(tag + ")"):   # bash ends it here, and the substitution with it
                self.sure = False
            if k >= n:   # never closed
                j = k = self.lost()
                break
            j = k + 1
        if not self.depth:
            self.bodies.append(t[i:j])
        if not quoted:
            self.text(i, "", "<<", j)
        return self.blank(i, k)

    def arithmetic(self, i: int) -> bool:
        """Whether the (( at ``i`` opens an arithmetic, as bash decides it: its first unpaired ) is followed by one."""
        if not self.t.startswith("((", i):
            return False
        self.probes += 1
        if self.probes > PROBES:
            self.sure = False
            return False
        depth = 0
        for m in re.compile(r"[()]").finditer(self.t, i + 2, i + 2 + ARITHMETIC):
            if m[0] == "(":
                depth += 1
            elif depth:
                depth -= 1
            else:
                whole = self.t.startswith("))", m.start())
                if whole and (self.t.count("'", i, m.start()) % 2 or any(
                        q[0].count("(") != q[0].count(")") for q in QUOTED.finditer(self.t, i, m.start()))):
                    self.sure = False   # a bracket in a quote is none
                return whole
        self.sure = False
        return False

    def text(self, i: int, close: str, where: str, end: int) -> int:
        """Read a text that is no command from ``i`` to past its ``close``: a string's quote, the } of a ${, the )) of an
        arithmetic, '' for a heredoc's body, to ``end``. ``where``: the string (``"``) or the body (``<<``) it is in."""
        t, brackets, first = self.t, 0, i
        self.level += 1
        if self.level > 3 * DEEPEST:
            self.level -= 1
            return min(self.lost(), end)
        inside = close in ("}", "))", "]")   # where quotes are quotes again
        quotes = not where or (close == "}" and bool(PATTERN.match(t, i - 2)))   # ' too, and $'...'
        while i < end:
            c = t[i]
            if close and not brackets and t.startswith(close, i):
                break
            if c == "\\":
                i += 2
            elif c in "$`":
                i = self.expansion(i, "" if quotes and t.startswith("$'", i) else where, end)
            elif inside and c == '"':
                i = self.text(i + 1, '"', '"', end)
            elif c == "'" and close == "}" and not quotes and "[" in t[first:i]:
                self.sure, i = False, i + 1   # ${x[${#x[@]}-1]%'"'}: a quote here or not, by what is before it
            elif inside and quotes and c == "'":
                k = t.find("'", i + 1, end)
                i = k + 1 if k > 0 else min(self.lost(), end)
            else:
                if close == "))":
                    brackets += (c == "(") - (c == ")" and brackets > 0)
                i += 1
        else:
            self.sure = self.sure and not close
            i = end
            close = ""
        self.level -= 1
        return i + len(close)

    def expansion(self, i: int, where: str, end: int) -> int:
        """Read what the $ or the backtick at ``i`` opens, the code it runs kept in ``inner``: past it."""
        t = self.t
        if t[i] == "`":
            m = TICKS.match(t, i, end)
            if not m:
                return min(self.lost(), end)
            self.sure = self.sure and not (where == "<<" and '\\"' in m[1])
            code = re.sub(r'\\([$`\\"])' if where == '"' else r"\\([$`\\])", r"\1", m[1])
            if not self.depth:
                self.inner.append((code, not where and code == m[1]))
            return m.end()
        if t.startswith("$(", i) and not self.arithmetic(i + 1):
            k = self.nested(i + 2, not where)
            if k >= end:
                self.sure = False
            return min(k + 1, end)
        if t.startswith("${", i) and t[i + 2:i + 3] in (" ", "\t", "\n", "|"):
            self.sure = False   # bash 5.3's ${ cmd; }: code
        for opens, close in (("$((", "))"), ("${", "}"), ("$[", "]")):
            if t.startswith(opens, i):
                return self.text(i + len(opens), close, where, end)
        if t.startswith("$'", i) and not where:
            m = ANSI.match(t, i, end)
            return m.end() if m else self.lost()
        return min(i + 1 + t.startswith("$$", i), end)


class _PowerShell(_Reader):
    def code(self, i: int, close: str = "") -> int:
        """Read commands from ``i`` to the ) that closes them (``close``), or to the end: where that is."""
        t, n, start = self.t, self.n, True   # start: a token may begin here
        while i < n:
            c = t[i]
            if close and c == close:
                return i
            if c == "`":
                m = GOES_ON.match(t, i)
                if start and (m or t[i + 1:i + 2] in (" ", "\t")):
                    i = self.blank(i, m.end() if m else i + 2)
                else:   # glued to a word, it is a newline in that word
                    i, start = self.blank(i, i + 2, "\x01"), False
            elif c == "@" and (m := HERE.match(t, i)) and (start or t[i - 1] in "=,(+[!]:"):
                word = re.split(r"\s", t[max(0, i - 200):i])[-1]   # $x=, [string], Name=, -Body:
                if t[i - 1] in "=]:" and word[:1] not in ("$", "[", "=", "") and not re.fullmatch(r"\w+=|-[\w-]+:", word):
                    self.sure = False   # --body=@'...: the ' opens a plain string there
                i = self.blank(i, self.here(m), "\x01")
            elif c in SINGLE or c in DOUBLE:   # a token that opens with a string ends with it
                i = self.blank(i, self.string(i), "\x01")
            elif t.startswith("<#", i):
                k = t.find("#>", i + 2)
                i, start = self.blank(i, k + 2 if k > 0 else self.lost()), True
            elif c == "#" and start:
                k = t.find("\n", i)
                i = self.blank(i, n if k < 0 else k)
            elif c in "$@(" and (m := OPENS.match(t, i)):
                i, start = self.blank(i, self.nested(m.end(), True) + 1, "\x01"), False
            elif t.startswith("${", i):
                k = t.find("}", i)
                if "`" in t[i:k]:
                    self.sure = False   # an escaped } is in the name
                i, start = self.blank(i, k + 1 if k > 0 else self.lost(), "\x01"), False
            elif (c == ">" or (start and c in "0123456789*")) and (m := COPY.match(t, i)):
                i, start = self.blank(i, m.end()), True
            else:
                if start and t.startswith("--%", i):
                    self.sure = False
                elif c == "#" and self.sure and i >= self.quiet:   # after a value, # opens a comment; inside a word, no
                    k = t.find("\n", i)
                    self.sure, self.quiet = not GLUED.match(t, i), n if k < 0 else k
                if c in "\r\n" and COMMA.search("".join(self.out[max(0, i - 80):i])):
                    self.out[i] = " "   # a list goes on after its comma
                i, start = i + 1, c.isspace() or c in ";|&{},<>"
        if close:
            self.sure = False
        return n

    def string(self, i: int) -> int:
        """Past the string whose quote is at ``i``; a quote doubled stays in it."""
        t, j = self.t, i + 1
        same = SINGLE if t[i] in SINGLE else DOUBLE
        while j < self.n:
            if t[j] in same:
                if t[j + 1:j + 2] and t[j + 1] in same:
                    j += 2
                    continue
                return j + 1
            j = self.expanded(j) if same is DOUBLE else j + 1
        return self.lost()

    def here(self, m: re.Match) -> int:
        """Past the here-string whose opening line is ``m``."""
        t, j = self.t, m.end()
        same = SINGLE if m[1] in SINGLE else DOUBLE
        while j < self.n:
            if t[j] in same and t[j - 1] == "\n" and t.startswith("@", j + 1):
                return j + 2
            if same is DOUBLE and (m := GOES_ON.match(t, j)) and t[m.end():m.end() + 1] in (*DOUBLE, ""):
                self.sure = False   # the line after it closes nothing
            j = self.expanded(j) if same is DOUBLE else j + 1
        return self.lost()

    def expanded(self, j: int) -> int:
        """Past the character at ``j`` of an expanding string, or past the $( ) it opens."""
        t = self.t
        if t[j] == "`":
            return j + 2
        if t.startswith("$(", j):
            return self.nested(j + 2, False) + 1
        if t.startswith("${", j):
            k = t.find("}", j)
            return k + 1 if k > 0 else self.lost()
        return j + 1

"""A shell command line read as the shell cuts it, near enough to say which programs it runs with which arguments: what
brain.sessionwork reads a pull request's title and an item's writes from, and brain.background the programs it shows.
Standard library only; nothing is run or expanded.

:func:`read` walks the line once, from left to right, so that a quote, a comment or a here-document is what it is where it
stands: a stray apostrophe in a comment, an escaped quote or a ``<<`` in a text shift nothing after them. It gives the
simple commands in the order they start, those inside ``$(...)``, backquotes and parentheses included, each as its words
with their quotes taken off. Redirections, comments and here-documents' bodies are left out; a variable stays as it is
written (:func:`ran` follows those the line itself sets, and reads what ``bash -c`` is handed), and :data:`INNER` stands for what a ``$(...)`` would print. It also says whether the line was read to its end: a
quote, a parenthesis or a here-document left open means a word may be missing, and the caller takes its safe side.

Bash and PowerShell differ by their escape (a backslash, a backquote), by a quote doubled inside quotes, by here-strings
(``@'...'@``), by braces, which hold commands in PowerShell, and by a quoted text where a command starts: a value there,
unless ``&`` calls it (an empty word stands for it).
"""

from __future__ import annotations

import re

INNER = "(...)"   # in a word: what an inner command prints, which is not known
DEPTH = 20        # inner commands inside inner commands: past it the line is not read further
HELD_MAX = 400    # a variable's value followed: past it, it is a text
_BASH_RUN = re.compile(r"[^ \t\r\n;|&()<>'\"`\\#]+")
_PS_RUN = re.compile(r"[^ \t\r\n;|&()<>'\"`{}#]+")
_BASH_TEXT = re.compile(r"[^\"\\`$]+")
_PS_TEXT = re.compile(r"[^\"`$]+")
_ANSI = re.compile(r"((?:[^'\\]|\\.)*)'", re.S)   # $'...'
_ASSIGN_RE = re.compile(r"\$?([A-Za-z_][\w:]*)(?:\[[^\]]*\])?\+?=")
_VARIABLE_RE = re.compile(r"\$(?:\{(\w+)\}|(\w+))")
_FUNCTION_RE = re.compile(r"[\w-]+\(\.\.\.\)")   # f() { ...: what follows is a command
_KEYWORDS = frozenset(["do", "then", "else", "elif", "if", "while", "until", "time", "!", "{", "}", "done", "fi", "esac"])
# a program that runs the one after it: its options that take a value, and how many words of its own come before it
_WRAPPERS = {"timeout": (("-k", "--kill-after", "-s", "--signal"), 1), "nice": (("-n", "--adjustment"), 0),
             "env": (("-u", "--unset", "-C", "--chdir"), 0), "sudo": (("-u", "-g"), 0), "nohup": ((), 0), "setsid": ((), 0),
             "stdbuf": (("-i", "-o", "-e"), 0), "ionice": (("-c", "-n"), 0), "command": ((), 0), "exec": (("-a",), 0),
             "xargs": (("-n", "-P", "-I", "-d", "-L", "-a", "-s"), 0)}
# what `uv run` and its like take before the program they run
RUN_VALUED = ("--with", "--with-requirements", "--project", "--directory", "--python", "-p", "--extra", "--group",
              "--package", "--env-file")


def _in_test(words: list[str]) -> bool:
    """Between ``[[`` and ``]]``, where parentheses and bars are a pattern's."""
    return "[[" in words[:3] and words[-1] != "]]"


class _Open(ValueError):
    """A quote, a parenthesis or a here-document that the line does not close."""


class _Reader:
    def __init__(self, text: str, powershell: bool) -> None:
        self.t, self.n, self.ps = text, len(text), powershell
        self.out: list[list[str]] = []
        self.docs: list[tuple[str, bool]] = []   # here-documents whose body starts at the next line

    def _new(self) -> list[str]:
        self.out.append([])
        return self.out[-1]

    def commands(self, i: int, inner: str = "", depth: int = 0) -> int:
        """Read the commands from ``i`` on, to the line's end or past ``inner``, the parenthesis or brace that closes them."""
        if depth > DEPTH:
            raise _Open
        t, run = self.t, _PS_RUN if self.ps else _BASH_RUN
        words, word, target = self._new(), None, False   # target: the next word is a redirection's, not the command's
        cases, pattern = 0, False      # inside case ... esac; before the ) of one of its patterns
        called = quoted = False        # PowerShell's & before a command; its first word is a quoted text
        while True:
            c = t[i] if i < self.n else ""
            if c and (m := run.match(t, i)):
                word = word or []
                word.append(m.group())
                i = m.end()
                continue
            if c and c in "()|&<>" and not self.ps and (pattern and c in "(|" or _in_test(words)):   # [[ $f =~ (a|b) ]]
                word = [*(word or []), c]
                i += 1
                continue
            if c == "(" or (c in "<>" and c and t[i + 1:i + 2] == "(" and not self.ps):
                i, word = self._inner(i + (c != "("), word, depth, bool(words))
                target = False
                continue
            if c in "{}" and c and word and word[-1][-1:] == "$":   # ${env:X}
                end = t.find("}", i)
                if end < 0:
                    raise _Open
                word.append(t[i:end + 1])
                i = end + 1
                continue
            if not c or c in " \t\r\n;|&)<>{}":
                if c == "&" and target and word is None:   # 2>&1
                    word, i = ["&"], i + 1
                    continue
                if word is not None:
                    said = "".join(word)
                    fd = c in "<>" and c and said.isdigit()   # the 2 of 2>
                    if not target and not fd and (words or not _FUNCTION_RE.fullmatch(said)):
                        words.append("" if quoted and not called and not words else said)
                    word, target, quoted = None, False, False
                    if said == "esac" and len(words) == 1 and cases:
                        cases, pattern = cases - 1, False
                    elif said == "in" and words[:1] == ["case"] and len(words) == 3 and not self.ps:
                        words, cases, pattern = self._new(), cases + 1, True
                if not c:
                    if inner or self.docs:
                        raise _Open
                    return i
                if c == ")" and pattern:
                    words.clear()
                    i, pattern = i + 1, False
                    continue
                if c == inner:
                    return i + 1
                if c == "{":   # PowerShell's block: its commands; a table's keys (@{...}) are none
                    before, table = len(self.out), t[i - 1:i] == "@"
                    i = self.commands(i + 1, "}", depth + 1)
                    if table:
                        del self.out[before:]
                    continue
                if c == "<" and self.ps and t.startswith("<#", i):
                    end = t.find("#>", i)
                    if end < 0:
                        raise _Open
                    i = end + 2
                    continue
                if c in "<>":
                    i, target = self._redirected(i)
                    continue
                i += 1
                if c in " \t\r" or c == "&" and t[i:i + 1] == ">":   # &> file
                    continue
                words, target, called = self._new(), False, c == "&" and self.ps
                pattern = bool(cases) and c == ";" and t[i:i + 1] == ";"
                i += pattern
                i = self._bodies(i) if c == "\n" and self.docs else i
                continue
            if c == "#":
                if word is None:   # a comment, to the line's end
                    end = t.find("\n", i)
                    i = end if end >= 0 else self.n
                else:
                    word.append(c)
                    i += 1
                continue
            if c == ("`" if self.ps else "\\") and t[i + 1:i + 2] == "\n":   # a line continued
                i += 2
                continue
            quoted = quoted or self.ps and word is None and c in "'\""
            word = word or []
            i = self._quoted(i, word, depth)

    def _inner(self, i: int, word: list[str] | None, depth: int, args: bool) -> tuple[int, list[str] | None]:
        """What an opening parenthesis at ``i`` holds: inner commands, or an arithmetic or an array, which hold none."""
        last = word[-1][-1:] if word else ""
        if self.t.startswith("((", i) and (last == "$" or word is None and not args) and not self.ps:
            end = self.t.find("))", i)
            if end < 0:
                raise _Open
            return end + 2, [*(word or []), INNER] if word else word
        before = len(self.out)
        i = self.commands(i + 1, ")", depth + 1)
        if last == "=" and not self.ps:   # A=(one two): words, not commands
            del self.out[before:]
        return i, [*word, INNER] if word else word

    def _redirected(self, i: int) -> tuple[int, bool]:
        """Past a redirection's sign: (where its target or the next word starts, whether a target follows)."""
        t = self.t
        if t.startswith("<<<", i) and not self.ps:
            return i + 3, True
        if t.startswith("<<", i) and not self.ps:
            m = re.compile(r"<<(-?)[ \t]*((?:'[^'\n]*'|\"[^\"\n]*\"|\\.|[^\s;|&()<>'\"\\])+)").match(t, i)
            if not m:
                raise _Open
            self.docs.append((re.sub(r"['\"\\]", "", m.group(2)), bool(m.group(1))))
            return m.end(), False
        i += 2 if t[i + 1:i + 2] == t[i] else 1
        return i + (t[i:i + 1] == "|"), True

    def _bodies(self, i: int) -> int:
        """Past the here-documents' bodies that start at ``i``."""
        for name, tabs in self.docs:
            while True:
                if i >= self.n:
                    raise _Open
                end = self.t.find("\n", i)
                end = self.n if end < 0 else end
                line = self.t[i:end]
                i = end + 1
                if (line.lstrip("\t") if tabs else line) == name:
                    break
        self.docs = []
        return min(i - 1, self.n)   # the last line's end ends the command as any other

    def _quoted(self, i: int, word: list[str], depth: int) -> int:
        """Read an escape, a quoted text or a backquoted command at ``i`` into ``word``; where it ends."""
        t, c = self.t, self.t[i]
        if c == ("`" if self.ps else "\\"):
            word.append(t[i + 1:i + 2])
            return i + 2
        if c == "`":
            return self._backquoted(i, word, depth)
        if self.ps and word and word[-1][-1:] == "@" and (m := re.compile(r"[ \t]*\n").match(t, i + 1)):   # @'...'@
            end = t.find(f"\n{c}@", m.end() - 1)
            if end < 0:
                raise _Open
            word.append(t[m.end():end])
            return end + 3
        if c == '"':
            return self._double(i + 1, word, depth)
        if not self.ps and word and word[-1][-1:] == "$":
            if not (m := _ANSI.match(t, i + 1)):
                raise _Open
            word[-1] = word[-1][:-1]
            word.append(re.sub(r"\\(['\"\\])", r"\1", m.group(1)))
            return m.end()
        while True:
            end = t.find("'", i + 1)
            if end < 0:
                raise _Open
            word.append(t[i + 1:end])
            if not (self.ps and t[end + 1:end + 2] == "'"):   # '' is one quote in PowerShell
                return end + 1
            word.append("'")
            i = end + 1

    def _double(self, i: int, word: list[str], depth: int) -> int:
        t, run = self.t, _PS_TEXT if self.ps else _BASH_TEXT
        word.append("")   # an empty text is a word too
        while i < self.n:
            if m := run.match(t, i):
                word.append(m.group())
                i = m.end()
                continue
            c, then = t[i], t[i + 1:i + 2]
            if c == '"' and self.ps and then == '"':
                word.append('"')
                i += 2
            elif c == '"':
                return i + 1
            elif c == "`" and not self.ps:
                i = self._backquoted(i, word, depth)
            elif c == "`" or c == "\\":
                word.append(then if self.ps or then in ("$", "`", '"', "\\") else "" if then == "\n" else c + then)
                i += 2
            elif then == "(":
                i, _ = self._inner(i + 1, ["$"], depth, True)
                word.append("$" + INNER)
            else:
                word.append(c)
                i += 1
        raise _Open

    def _backquoted(self, i: int, word: list[str], depth: int) -> int:
        m = re.compile(r"((?:[^`\\]|\\.)*)`", re.S).match(self.t, i + 1)
        if not m or depth > DEPTH:
            raise _Open
        inner = _Reader(m.group(1), False)
        inner.out = self.out
        inner.commands(0, depth=depth + 1)
        word.append(INNER)
        return m.end()


def read(text: str, powershell: bool = False) -> tuple[list[list[str]], bool]:
    """(the simple commands of a line, each its words without their quotes, in the order they start; whether the line was
    read to its end)."""
    r = _Reader(str(text).replace("\r\n", "\n"), powershell)
    try:
        r.commands(0)
        whole = True
    except _Open:
        whole = False
    return [w for w in r.out if w], whole


def name_of(word: str) -> str:
    """A program's name: without its folder nor ``.exe``, lower case."""
    return re.split(r"[\\/]", word)[-1].lower().removesuffix(".exe")


def without(args: list[str], valued: tuple[str, ...]) -> list[str]:
    """``args`` from the first one that is no option on; an option of ``valued`` takes the next word with it."""
    i = 0
    while i < len(args) and args[i].startswith("-") and args[i] != "-":
        i += 2 if args[i] in valued else 1
    return args[i:]


def runs(words: list[str]) -> list[str]:
    """A simple command from the program it runs on, as written: past the assignments, the shell's keywords and the
    programs that run another one (``timeout 60``, ``env X=1``, ``nice -n 10``); [] when it runs none."""
    words = list(words)
    while words:
        if _ASSIGN_RE.match(words[0]) or words[0] in _KEYWORDS:
            words = words[1:]
        elif words[0][:1] == "$" and words[1:2] == ["="]:   # PowerShell's $x = program
            words = words[2:]
        elif words[0] == "command" and words[1:2] in (["-v"], ["-V"]):   # it looks a program up
            return []
        elif (own := _WRAPPERS.get(name_of(words[0]))) and (rest := without(words[1:], own[0])[own[1]:]):
            words = rest
        else:
            return words
    return []


def _held(commands: list[list[str]], powershell: bool) -> dict[str, str]:
    """The variables the line sets once, to a value it says: two values, or a command's output, say nothing sure.
    PowerShell's names have no case."""
    sets: dict[str, list[str]] = {}
    for words in commands:
        if words[0][:1] == "$" and words[1:2] == ["="]:   # PowerShell's $x = value
            sets.setdefault(words[0][1:], []).append(words[2] if len(words) == 3 else INNER)
            continue
        for w in words:
            if not (m := _ASSIGN_RE.match(w)):
                if w in ("export", "local", "readonly", "declare", *_KEYWORDS):
                    continue
                break
            sets.setdefault(m.group(1), []).append(w[m.end():])
        for w in words[1:2] if words[0] in ("for", "foreach") else words if "read" in words[:3] else []:
            sets.setdefault(w.lstrip("$"), []).append(INNER)   # its other words are no variable's name
    if powershell:
        sets = {k.lower(): [x for n, v in sets.items() if n.lower() == k.lower() for x in v] for k in sets}
    return {k: v[0] for k, v in sets.items() if len(v) == 1 and 0 < len(v[0]) <= HELD_MAX and INNER not in v[0] and "$" not in v[0]}


def programs(commands: list[list[str]], powershell: bool = False) -> list[list[str]]:
    """Each simple command from the program it runs on (:func:`runs`), a word that is only a variable the line sets
    replaced by its value (``B=~/bin/brain; $B sync``): in bash a value of several words is cut when it is options, or a
    program that is no path (``B="uv run brain"``, not ``"/c/Program Files/x"``)."""
    held = _held(commands, powershell)
    out = []
    for words in commands:
        said: list[str] = []
        for w in [] if words[0][:1] == "$" and words[1:2] == ["="] and len(words) == 3 else runs(words):   # $x = "a value"
            m = _VARIABLE_RE.fullmatch(w)
            name = m.group(1) or m.group(2) if m else ""
            value = held.get(name.lower() if powershell else name)
            parts = not powershell and value and (value[0] == "-" or not said and not re.match(r"[/~.\\]|\w:", value))
            said += [w] if value is None else value.split() if parts else [value]
        out.append(runs(said))
    return out


def _handed(words: list[str]) -> tuple[str, bool] | None:
    """(the line a shell is handed by this command, whether it is PowerShell's): ``bash -lc '...'``, ``pwsh -Command ...``."""
    name = name_of(words[0]) if words else ""
    for i, w in enumerate(words[1:-1] if name in ("bash", "sh", "zsh", "dash") else [], 2):
        if re.fullmatch(r"-[a-z]*c", w):
            return words[i], False
        if not w.startswith("-") and not re.fullmatch(r"-[a-zA-Z]*[oO]", words[i - 2]):   # -euo pipefail
            break
    if name in ("powershell", "pwsh"):
        for i, w in enumerate(words[1:-1], 2):
            if w.lower() in ("-command", "-c"):
                return " ".join(words[i:]), True
    return None


def ran(text: str, powershell: bool = False, depth: int = 0) -> tuple[list[list[str]], bool]:
    """(the programs a line runs, each with its arguments; whether it was read to its end): :func:`read`, then
    :func:`programs`, those of a line handed to another shell in its place."""
    lines, whole = read(text, powershell)
    out = []
    for words in programs(lines, powershell):
        inner = _handed(words) if depth < 3 else None
        if inner:
            these, ended = ran(*inner, depth + 1)
            out += these
            whole = whole and ended
        elif words:
            out.append(words)
    return out, whole

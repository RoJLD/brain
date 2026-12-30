"""PowerShell's writes of a proof of the brain's home: the part of brain.stampguard that reads its cmdlets and .NET's files
(wi-brain-guard-brain-home-stamps; docs/guards.md, « The proofs of the brain's home »).

They are read in the text, statement by statement: the guards' reader cuts a bracket out of its command, and a cmdlet often
takes its target from one, or from the pipe before it. A target in brackets, or none, counts as a proof when the
statement names one, or a folder that holds one: PowerShell calls that do are rare enough for the doubt.
"""

from __future__ import annotations

import bisect
import os
import re

from . import guards as g
from .stamppaths import HOLDER, OUT, PROOF, UNKNOWN, UNREAD, absolute

_LIT = r"(?:'[^'\n]*'|\"[^\"\n]*\")"
_ITEM = rf"(?:{_LIT}|[^\s'\"();|,]+)"
_JOIN = rf"Join-Path((?:[ \t]+(?:-(?:Path|ChildPath)\s+)?{_ITEM}){{2,4}})"
_JOINS = re.compile(rf"(?i)\(\s*{_JOIN}\s*\)|(?<==)\s*{_JOIN}(?=\s*(?:[;\n]|$))")   # (Join-Path a b), $x = Join-Path a b
_ALIASES = {**g.PS_ALIASES, "ren": "rename-item"}
_NAMES = {*g.PS_WRITERS, *_ALIASES, *_ALIASES.values()} - {"curl", "wget"}
WRITER = re.compile(r"(?i)(?<![\w.$\\/:%-])(" + "|".join(map(re.escape, sorted(_NAMES, key=len, reverse=True))) + r")(?![\w:.=\\/-])|"
                    r"(?<![-=>&])>>?(?![&=>])")
# .NET: a member of these types that is not known to read, a stream that writes, and what a file deletes or moves itself by
_DOTNET = re.compile(r"(?i)\[(?:System\.)?IO\.(?:File|Directory|Compression\.ZipFile)\]\s*::\s*(?!read|exists|get|enum|open(?:read|text)\b)(\w+)\s*\(|"
                     r"\[(?:System\.)?IO\.(?:StreamWriter|FileStream)\]\s*::\s*(new)\s*\(|\)\s*\.\s*(delete|moveto)\s*\(")
_PATHS = re.compile(r"p(?:a\w*)?|l(?:i\w*|p)?|fi\w*|outf\w*|tar\w*")   # -Path, -LiteralPath, -FilePath, -OutFile, -Target
_SWITCHES = frozenset("force recurse passthru confirm whatif append noclobber nonewline r rec rf fo verbose raw usebasicparsing wait".split())


_COMMENT = re.compile(r"@['\"]\r?\n[\s\S]*?\n['\"]@|'[^']*'|\"(?:[^\"`]|`[\s\S])*\"|(<#[\s\S]*?#>|(?:^|(?<=[\s;]))#[^\n]*)", re.M)


def written_out(command: str) -> str:
    """``command`` without its comments, a Join-Path as the path it makes, and $_ under a name the hook's own environment does
    not hold."""
    command = _COMMENT.sub(lambda m: "" if m[1] else m[0], command)
    text = re.sub(r"(?i)\$\{(env:)?(\w+)\}", r"$\1\2", re.sub(r"`\r?\n", " ", command))
    text = re.sub(r"\\(?=['\"])", "/", re.sub(r"\$_(?!\w)", "$PSItem", text))   # 'C:\x\': no escape, where the guards' reader sees one
    for _ in range(3):
        text = _JOINS.sub(_joined, text)
    return text


def _joined(m: re.Match) -> str:
    items = [x for x in re.findall(_ITEM, m[1] or m[2]) if not re.fullmatch(r"(?i)-(?:Path|ChildPath)", x)]
    return ' "' + "/".join(x.strip("'\"") for x in items) + '" '


def writes(call) -> str:
    """What a PowerShell call (brain.stampguard's Call) writes, moves or removes of a proof, '' for nothing."""
    text = call.text
    bare = re.sub(rf"@['\"]\r?\n[\s\S]*?\n['\"]@|{_LIT}", lambda m: "\0" * len(m[0]), text)
    starts = _starts(bare)
    for m in WRITER.finditer(bare):
        start, stop = _statement(bare, m.start(), starts)
        words = _arguments(text[m.end():stop], bare[m.end():stop])
        if what := Cmdlet(call, (m[1] or ">").lower(), words, text[start:m.start()], _folder(call, m.start())).writes():
            return what
    for m in _DOTNET.finditer(bare):
        if what := _member(call, m, text, text[_statement(bare, m.start(), starts)[0]:m.start()]):
            return what
    return ""


def _starts(bare: str) -> list[int]:
    """Where each statement starts: after a ; or a line's end outside every bracket, but in a pipeline cut over lines."""
    depth, out = 0, [0]
    for m in re.finditer(r"[({]|[)}]|;|(?<!\|)(?<!\|[ \t\r])\n(?!\s*\|)", bare):
        depth = max(0, depth + (m[0] in "({") - (m[0] in ")}"))
        if not depth and m[0] in ";\n":
            out.append(m.end())
    return out


def _statement(bare: str, at: int, starts: list[int]) -> tuple[int, int]:
    """(where the statement that holds the place ``at`` starts, where the arguments of what stands there end): to a pipe, a ;,
    a line's end or the bracket that closes its own."""
    depth = 0
    for m in re.compile(r"[({]|[)}]|[;|\n]").finditer(bare, at):
        depth += (m[0] in "({") - (m[0] in ")}")
        if depth < 0 or not depth and m[0] in ";|\n":
            return starts[bisect.bisect_right(starts, at) - 1], m.start()
    return starts[bisect.bisect_right(starts, at) - 1], len(bare)


def _arguments(text: str, bare: str) -> list[str]:
    """The words of a cmdlet's arguments, a bracket and what follows it one word, a list's items joined by commas."""
    words, depth, now = [], 0, ""
    for c, b in zip(text, bare, strict=True):
        depth += (b in "({") - (b in ")}")
        if b.isspace() and not depth and not now.endswith(","):
            words, now = [*words, now], ""
        elif not (b.isspace() and not depth):
            now += c
    out: list[str] = []
    for w in [*words, now]:
        if w.startswith(",") and out:
            out[-1] += w
        elif w:
            out.append(w)
    return out


def _folder(call, at: int) -> str:
    """The folder the call is in at a place of its text (each cd read once)."""
    if "went" not in call.memo:
        call.memo["went"] = _went(call)
    ends, folders = call.memo["went"]
    return folders[bisect.bisect_right(ends, at)]


def _went(call) -> tuple[list[int], list[str]]:
    """(where each cd of the text ends, the folder before the first and after each)."""
    d, before = call.cwd, []
    ends: list[int] = []
    folders = [d]
    for m in re.finditer(rf"(?i)(?:^|[;\n{{]\s*)(?:(cd|chdir|sl|set-location)|(pushd|push-location)|popd|pop-location)(?![\w-])(?:[ \t]+(?:-\w+[ \t]+)*({_ITEM}))?", call.text):
        if m[1] or m[2]:
            before += [d] if m[2] else []
            d = absolute(m[3].strip("'\""), d) if m[3] else absolute("~", d) if m[1] else d
        else:
            d = before.pop() if before else d
        ends.append(m.end())
        folders.append(d)
    return ends, folders


def _unquoted(word: str) -> str:
    return re.sub(_LIT, lambda m: m[0][1:-1], word)


class Cmdlet:
    """One cmdlet that writes, or a redirection: its words, what stands before it in its statement, its folder."""

    def __init__(self, call, name: str, words: list[str], before: str, d: str):
        self.call, self.name, self.before, self.d = call, name, before, d
        opened: list[int] = []
        for m in re.finditer(r"[{}]", before):
            opened.append(m.start()) if m[0] == "{" else opened and opened.pop()
        self.piped = before[:opened[-1]] if opened else before   # what gives the block, or the cmdlet, its $_
        self.cmdlet = _ALIASES.get(name, name)
        self.named: dict[str, str] = {}   # a parameter: its value
        self.pos: list[str] = []
        for k, w in enumerate(words):
            p = re.fullmatch(r"-([A-Za-z]\w*):?(.*)", w, re.S)
            if p:
                self.named[p[1].lower()] = p[2]
            elif k and (o := re.fullmatch(r"-([A-Za-z]\w*):?", words[k - 1])) and o[1].lower() not in _SWITCHES:
                self.named[o[1].lower()] = w
            else:
                self.pos.append(w)

    def _value(self, name: str, least: int = 1) -> list[str]:
        """What the parameter ``name`` is given, by any prefix of it of ``least`` letters."""
        return [v for p, v in self.named.items() if v and len(p) >= least and name.startswith(p)]

    def writes(self) -> str:
        given = [v for p, v in self.named.items() if v and _PATHS.fullmatch(p)]
        dest, new = self._value("destination") or self._value("destinationpath"), self._value("newname", 3)
        if any(re.fullmatch(r"@\w+", w) and self.call.kind("$" + w[1:], self.d) >= HOLDER for w in self.pos):
            return f"{self.name} of {self.pos[0]}"   # Set-Content @p
        if self.cmdlet in ("copy-item", "move-item"):
            return self._lands(given or self.pos[:1], dest or self.pos[0 if given else 1:][:1])
        if self.cmdlet == "rename-item":
            new, given = new or self.pos[0 if given else 1:][:1], given or self.pos[:1]
            given += [os.path.join(os.path.dirname(_unquoted(x)), _unquoted(new[0])) for x in given if new]
        elif self.cmdlet in ("compress-archive", "expand-archive"):
            given = dest or self.pos[-1:]
        else:
            given = given or (self.pos if self.cmdlet == "remove-item" else self.pos[:1])
            given = [f"{_unquoted(x)}/{_unquoted(n)}" for x in given or ["."] for n in self._value("name")] or given
            if self.cmdlet == "new-item" and any(v.lower().startswith("dir") for v in (*self._value("itemtype", 2), *self._value("type"))):
                given = [f"{_unquoted(x)}/x.d" for x in given]   # a folder: what it would hold
        return self._first(given) if given else self._piped()

    def _piped(self) -> str:
        return f"{self.name} of what it is given" if self.call.holds(self.before, self.d) else ""

    def _first(self, targets: list[str]) -> str:
        """The first target that may be a proof (a folder that holds one, for a removal)."""
        takes = self.cmdlet in ("remove-item", "rename-item", "expand-archive")
        for t in (x for given in targets for x in ([given] if "(" in given else given.split(","))):
            kind = self.reach(t)
            if self.cmdlet == "remove-item" and kind == PROOF and "(" not in t and self.call.home.rebuilt(absolute(_unquoted(t), self.d)):
                continue
            if kind >= UNREAD or kind and takes:
                return f"{self.name} of {_unquoted(t)[:80]}"
        return ""

    def reach(self, word: str) -> int:
        """What a target may be: a word of the shell; an expression, or a pipe's item, what its text, or the pipe, names."""
        if re.match(r"\"?\$PSItem", word):
            return UNREAD if self.call.holds(self.piped, self.d) else OUT
        if re.match(r"[@$]?\(", word):
            return UNREAD if self.call.holds(word, self.d) else OUT
        return self.call.kind(_unquoted(word), self.d)

    def _lands(self, sources: list[str], dest: list[str]) -> str:
        if self.cmdlet == "move-item" and (not sources and self._piped() or any(self.reach(s) for s in sources)):
            return f"{self.name} of {_unquoted((sources or ['what it is given'])[0])}"
        if not dest:
            return ""
        if re.search(r"[(){}]", dest[0]) or dest[0].startswith("$PSItem"):
            return f"{self.name} into {dest[0][:80]}" if self.reach(dest[0]) else ""
        whole = self.cmdlet == "move-item" or any("recurse".startswith(p) for p in self.named)
        names = [UNKNOWN if "(" in x else _unquoted(x) for s in sources or [UNKNOWN] for x in s.split(",")]   # none: what a pipe gives it
        return self.call.lands(self.name, names, _unquoted(dest[0]), self.d, whole)


def _member(call, m: re.Match, text: str, before: str) -> str:
    """A .NET member that writes a proof, or that a file deletes or moves itself by."""
    name, args = (m[1] or m[2] or m[3]).lower(), [a.strip() for a in g._args(text, m.end() - 1)]
    if name == "open" and re.search(r"(?i)\bOpen\b.*\bRead\W*$", " ".join(args[1:3])):   # its mode, then its access (not its share)
        return ""
    aims = [f"{before})", *args] if m[3] else args[1:] if name.startswith(("copy", "extract", "createfrom")) else \
        args if name.startswith(("move", "replace")) else args[:1]
    aim = Cmdlet(call, "remove-item", [], before, _folder(call, m.start()))
    least = HOLDER if name.startswith(("delete", "move", "copy", "extract")) else UNREAD   # they take a folder whole
    hit = next((a for a in aims if a and (aim.reach(a) >= least or re.search(r"\s", a) and call.holds(a, aim.d))), "")
    return f".NET's {name} on {_unquoted(hit)[-80:]}" if hit else ""

"""PowerShell's writes of a proof of the brain's home: the part of brain.stampguard that reads its cmdlets and .NET's members
(wi-brain-guard-brain-home-stamps; docs/guards.md, « The proofs of the brain's home »).

They are read in the text, statement by statement: the guards' reader cuts a bracket out of its command, and a cmdlet often
takes its target from one, or from the pipe before it. A target in brackets, or none, counts as a proof when the
statement names one, or a folder that holds one: PowerShell calls that do are rare enough for the doubt.
"""

from __future__ import annotations

import os
import re

from . import guards as g
from .stamppaths import HOLDER, OUT, PROOF, UNKNOWN, UNREAD, absolute

_LIT = r"(?:'[^'\n]*'|\"[^\"\n]*\")"
_ITEM = rf"(?:{_LIT}|[^\s'\"();|,]+)"
_ALIASES = {**g.PS_ALIASES, "ren": "rename-item", "si": "set-item", "cli": "clear-item", "sp": "set-itemproperty"}
_NAMES = ({*g.PS_WRITERS, *_ALIASES, *_ALIASES.values()} | {"clear-itemproperty", "remove-itemproperty", "set-acl", "start-bitstransfer", "iex",
          "invoke-expression"}) - {"curl", "wget"}
WRITER = re.compile(r"(?i)(?<![\w.$\\/:%-])(" + "|".join(map(re.escape, sorted(_NAMES, key=len, reverse=True))) + r")(?![\w:.=\\/-])|"
                    r"(?<![-=>&])>>?(?![&=>])")
# .NET: a member given a proof writes it, but these, which only read (of a type of these too)
_READS = re.compile(r"(?i)read\w*|open(?:read|text)|get(?!method)\w*|enumerate\w*|exists|combine|join|parse\w*|contains|replace|split|substring|"
                    r"trim\w*|\w+with|to(?:string|lower|upper)\w*|index\w*|format|matches|match|isnullor\w*|equals|compare\w*|add|append(?:line|format|join)?|\w*contains\w*|insert|computehash|round|write(?:line)?|streamreader|fileinfo|"
                    r"directoryinfo|filesystemwatcher")
_READ_TYPES = re.compile(r"(?i)\[(?:System\.)?(?:Console|Math|DateTime|Convert|Text\.\w+|IO\.StreamReader|IO\.Path|Guid|Uri|regex|"
                         r"Collections[\w.]*|Security[\w.]*)\]\s*$")
_ITSELF = re.compile(r"(?i)delete|moveto|encrypt|decrypt|setaccesscontrol|create\w*|openwrite|appendtext")   # on what it is called on: (Get-Item X).Delete()
MEMBER = re.compile(r"(::|\.)\s*([A-Za-z]\w*)\s*\(")
_NEW = re.compile(r"(?i)\bNew-Object\s+(?:-TypeName\s+)?(?:System\.)?IO\.(?:StreamWriter|FileStream|BinaryWriter)\b")
# A parameter whose value is no path the cmdlet writes; any other's counts
_CONTENT = re.compile(r"v(?:al?u?e?)?|inp\w*|inf\w*|enc\w*|item\w*|type|filt\w*|incl\w*|excl\w*|erroraction|ea|warningaction|wa|uri|meth\w*|head\w*|body|"
                      r"deli\w*|depth|width|cred\w*|stream|user\w*")
_SWITCHES = frozenset("force recurse passthru confirm whatif append noclobber nonewline r rec fo verbose raw usebasicparsing wait".split())


def written_out(command: str) -> str:
    """``command`` with Join-Path and [IO.Path]::Combine as the path they make, and $_ under a name the hook's own
    environment does not hold."""
    text = re.sub(r"(?i)\$\{env:(\w+)\}", r"$env:\1", re.sub(r"`\r?\n", " ", command))
    text = re.sub(r"\$_(?!\w)", "$PSItem", re.sub(r"\$\{(\w+)\}", r"$\1", text))
    text = re.sub(r"\\(?=['\"])", "/", text)   # 'C:\x\': no escape, where the guards' reader sees one
    for _ in range(3):
        text = re.sub(rf"(?i)\[(?:System\.)?IO\.Path\]::(?:Combine|Join)\(\s*({_ITEM}(?:\s*,\s*{_ITEM})*)\s*\)", _joined, text)
        text = re.sub(rf"(?i)\(\s*Join-Path((?:\s+(?:-(?:Path|ChildPath)\s+)?{_ITEM}){{2,4}})\s*\)", _joined, text)
    return text


def _joined(m: re.Match) -> str:
    items = [x for x in re.findall(_ITEM, m[1]) if not re.fullmatch(r"(?i)-(?:Path|ChildPath)", x)]
    return ' "' + "/".join(x.strip("'\"") for x in items) + '" '


def writes(call) -> str:
    """What a PowerShell call (brain.stampguard's Call) writes, moves or removes of a proof, '' for nothing."""
    text = call.text
    bare = re.sub(rf"@['\"]\r?\n[\s\S]*?\n['\"]@|{_LIT}", lambda m: "\0" * len(m[0]), text)
    for m in WRITER.finditer(bare):
        start, stop = _statement(bare, m.start())
        words = _arguments(text[m.end():stop], bare[m.end():stop])
        what = Cmdlet(call, (m[1] or ">").lower(), words, text[start:m.start()], _folder(call, m.start())).writes()
        if what:
            return what
    for m in [*MEMBER.finditer(bare), *_NEW.finditer(bare)]:
        start, stop = _statement(bare, m.start())
        if what := _member(call, m, text, start, stop):
            return what
    return ""


def _statement(bare: str, at: int) -> tuple[int, int]:
    """(where the statement that holds the place ``at`` starts, where the arguments of what stands there end): to the ;
    or the line before it outside every bracket, to a pipe, a ;, a line's end or the bracket that closes its own."""
    depth, start, stop = 0, 0, len(bare)
    for k, c in enumerate(bare[:at]):
        depth = max(0, depth + (c in "({") - (c in ")}"))
        if not depth and (c == ";" or c == "\n" and not bare[:k].rstrip().endswith("|") and not bare[k:].lstrip().startswith("|")):
            start = k + 1
    depth = 0
    for k in range(at, len(bare)):
        depth += (bare[k] in "({") - (bare[k] in ")}")
        if depth < 0 or not depth and bare[k] in ";|\n":
            stop = k
            break
    return start, stop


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
    """The folder the call is in at a place of its text."""
    d = call.cwd
    for m in re.finditer(rf"(?i)(?:^|[;\n{{]\s*)(?:cd|chdir|sl|set-location|pushd|push-location)\s+(?:-\w+\s+)*({_ITEM})", call.text):
        d = absolute(m[1].strip("'\""), d) if m.end() <= at else d
    return d


def _unquoted(word: str) -> str:
    return re.sub(_LIT, lambda m: m[0][1:-1], word)


class Cmdlet:
    """One cmdlet that writes, or a redirection: its words, what stands before it in its statement, its folder."""

    def __init__(self, call, name: str, words: list[str], before: str, d: str):
        self.call, self.name, self.before, self.d = call, name, before, d
        opened = [k for k, c in enumerate(before) if c == "{" and before.count("{", k) > before.count("}", k)]
        self.piped = before[:opened[-1]] if opened else before   # what gives the block, or the cmdlet, its $_
        if re.search(r"(?i)\b(?:process|(?:function|filter)\s+[\w:-]+(?:\s*\([^)]*\))?)\s*$", "\n".join(before[:k] for k in opened), re.M):
            self.piped = call.text   # a function's: whatever the call gives it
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
        if self.named.get("whatif", "no") in ("", "$true"):
            return ""   # a dry run
        dest, new = self._value("destination"), self._value("newname", 3)
        given = [v for p, v in self.named.items() if v and v not in (*dest, *new) and p not in _SWITCHES and not _CONTENT.fullmatch(p) and
                 not "name".startswith(p) and (re.match(r"p|li|lp|fi|out(?!v)|tar", p) or self.reach(v))]   # -ErrorVariable e: no path
        if any(re.fullmatch(r"@\w+", w) and self.call.kind("$" + w[1:], self.d) >= HOLDER for w in self.pos):
            return f"{self.name} of {self.pos[0]}"   # Copy-Item @a
        if self.cmdlet in ("copy-item", "move-item"):
            return self._lands(given or self.pos[:1], dest or self.pos[0 if given else 1:][:1])
        if self.cmdlet == "rename-item":
            new, given = new or self.pos[0 if given else 1:][:1], given or self.pos[:1]
            given += [os.path.join(os.path.dirname(_unquoted(x)), _unquoted(new[0])) for x in given if new]
        elif self.cmdlet in ("compress-archive", "expand-archive", "start-bitstransfer"):
            given = dest or self._value("destinationpath") or self.pos[-1:]
        elif self.cmdlet in ("invoke-webrequest", "invoke-restmethod"):
            return self._first(given)   # its output, when it names one
        else:
            given = given or (self.pos if self.cmdlet == "remove-item" else self.pos[:1])
            given = [f"{_unquoted(x)}/{_unquoted(n)}" for x in given or ["."] for n in self._value("name")] or given
        return self._first(given) if given else self._piped()

    def _piped(self) -> str:
        return f"{self.name} of what it is given" if self.call.holds(self.before, self.d) else ""

    def _first(self, targets: list[str]) -> str:
        """The first target that may be a proof (a folder that holds one, for a removal)."""
        takes = self.cmdlet in ("remove-item", "rename-item", "expand-archive", "set-acl", "clear-item")
        for t in (x for given in targets for x in ([given] if "(" in given else given.split(","))):
            kind = self.reach(t)
            if self.cmdlet == "remove-item" and kind == PROOF and "(" not in t and self.call.home.rebuilt(absolute(_unquoted(t), self.d)):
                continue
            if kind >= UNREAD or kind and takes:
                return f"{self.name} of {_unquoted(t)[:80]}"
        return ""

    def reach(self, word: str) -> int:
        """What a target may be: a word of the shell, a list's worst; an expression, or a pipe's item, what its text names."""
        if m := re.match(r"\"?([^\"'$()]*[\\/])\$[(\w]", word):   # "C:\\tmp\\$($_.Name)": the folder tells
            return UNREAD if self.call.kind(m[1], self.d) >= HOLDER else OUT
        if "$PSItem" in word:
            rest = re.sub(r"\$PSItem(?:\.\w+)*", "", word)
            return UNREAD if self.call.holds(self.piped, self.d) or rest and self.call.holds(rest, self.d) else OUT
        if re.search(r"[(){}\s]", re.sub(_LIT, "", word)) or re.search(r"\s", word) and self.cmdlet in ("iex", "invoke-expression"):
            return UNREAD if self.call.holds(word, self.d) else OUT
        return max(self.call.kind(_unquoted(x), self.d) for x in word.split(","))

    def _lands(self, sources: list[str], dest: list[str]) -> str:
        if self.cmdlet == "move-item":
            if not sources and self._piped() or any(self.reach(s) for s in sources):
                return f"{self.name} of {_unquoted((sources or ['what it is given'])[0])}"
        if not dest:
            return ""
        if re.search(r"[(){}]", dest[0]) or dest[0].startswith("$PSItem"):
            return f"{self.name} into {dest[0][:80]}" if self.reach(dest[0]) else ""
        whole = self.cmdlet == "move-item" or any("recurse".startswith(p) for p in self.named)
        names = [UNKNOWN if "(" in x else _unquoted(x) for s in sources or [UNKNOWN] for x in s.split(",")]   # none: what a pipe gives it
        return self.call.lands(self.name, names, _unquoted(dest[0]), self.d, whole)


def _member(call, m: re.Match, text: str, start: int, stop: int) -> str:
    """A .NET member given a proof that is not known to read it, or one that writes what it is called on."""
    name, held = (m[2].lower(), text[start:m.start()]) if m.re is MEMBER else ("new", "")
    file = bool(re.search(r"(?i)IO\.File(?:Info)?\]\s*$|\(\s*(?:Get-Item|gi)\b[^)]*\)\s*$", held))
    if _READ_TYPES.search(held) or _READS.fullmatch(name) and not (file and name == "replace") or name == "new" and m.re is MEMBER and \
            not re.search(r"(?i)(?:StreamWriter|FileStream|BinaryWriter)\]$", held):
        return ""
    args = [a.strip() for a in g._args(text, m.end() - 1)] if m[0].endswith("(") else [text[m.end():stop].strip("( )")]
    if name in ("where", "foreach") and args[0].startswith("{"):
        return ""
    if name == "open" and re.search(r"(?i)\bOpen\b.*\bRead\W*$", " ".join(args[1:3])):   # its mode, then its access (not its share)
        return ""
    aims = args[1:] if m.re is MEMBER and m[1] == "::" and name.startswith(("copy", "createfrom")) else args[:1] if name.startswith(("write", "append")) else args
    aims = [*aims, held] if m.re is MEMBER and m[1] == "." and _ITSELF.fullmatch(name) else aims
    aim = Cmdlet(call, "remove-item", [], held, _folder(call, m.start()))
    least = HOLDER if name.startswith(("delete", "move", "copy", "extract", "rename")) else UNREAD   # they take a folder whole
    hit = next((a for a in aims if a and (aim.reach(a) >= least or re.search(r"\s", a) and call.holds(a, aim.d))), "")
    return f".NET's {name} on {_unquoted(hit)[-80:]}" if hit else ""

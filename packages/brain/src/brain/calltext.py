"""What the texts of a shell call hold (wi-brain-owner-name-in-public, for the public text guard, brain.publictext):
one model (:class:`Call`), run on paper over the call's commands in order. Nothing is run.

A text is the words themselves; a variable the call set (an assignment, ``read``, ``printf -v``, PowerShell's
``$x = ...``) or the environment holds; what ``$(...)``, backticks, ``<(...)`` or PowerShell's ``(...)`` prints; stdin,
from a pipe, a heredoc, a here-string or ``<``, and what xargs makes of it; a file, as the call's earlier commands leave
it (a redirection, tee, cp, mv, ln, Set-Content, Add-Content, Out-File, Copy-Item), else as it is on the disk. The model
knows what cat, head, tail, echo, printf, Get-Content and their like print, the paths pwd, dirname, basename, mktemp,
Join-Path and ``git rev-parse`` print, the replacement of a literal text (``s/A/B/`` of sed and ``perl -p``,
``-replace``, ``.Replace``) and ForEach-Object's script block; not what another program does.

What it does not know is a mark in the text (:meth:`Call.unknown`) with what it may be (:meth:`Call.maybe`): the texts
the call gave the program that makes or changes it (none: nothing of the call is in it, and wc or sha256sum print none),
any file the call wrote for a file whose name is not known, any heredoc for a variable nobody set. A folder that is not
known is the one the command runs in, as for the other guards. The texts of a call are bounded (:data:`BUDGET`): past it
they are unknown, so a call that doubles a variable costs no more than another.
"""

from __future__ import annotations

import os
import re
import tempfile

from . import guards
from .shelltext import CONTROL, DEPTH, END, FIRST, KEEP, MARK, NIL, PROC, SHOW, SUB, UNKNOWN, Lexer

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
# Programs that print a part of the files they are given: what the model does not follow of them is in those files.
FILTERS = {"grep", "egrep", "fgrep", "rg", "select-string", "sls", "findstr", "sed", "awk", "gawk", "mawk", "perl", "cut",
           "jq", "yq", "dd", "tr", "strings", "column", "paste", "iconv", "rev"}
_GREP_PLAIN = re.compile(r"-[iEFhHnoswam0-9]+")   # grep's options that print no line but those its pattern is in
_COUNTS_ONLY = re.compile(r"-[A-Za-z]*[cq][A-Za-z]*|--count|--quiet|--silent")   # grep's
# Programs that name a file and leave it as it is: one of them between a file's writing and its use changes nothing.
QUIET = (guards.TEXT_TOOLS - {"sed", "awk"}) | COUNTS | {"ls", "diff", "file", "chmod", "touch", "get-item", "out-null"}
SILENT = COPIES | SETS | ERASES | FOLDERS | {"chmod", "touch", "out-null", "true", "false", ":"}
_SED = re.compile(r"\s*s([/|#,:@!~%])((?:\\.|(?!\1)[^\\\n])*)\1((?:\\.|(?!\1)[^\\\n])*)\1([gIi]*)\s*(?:[;\n]|$)")
BUDGET = 4_000_000   # the characters a call's texts may hold in all, past which they are unknown: a=$a$a doubles
STEP = 2_000         # what a command costs of it
LEX = 20             # what a character of a shell's text run by the call costs of it


_PARAMETER = re.compile(r"\$\{([#!]?)(\w+|[@*])(\[[^\]]*\])?(.*)", re.S)   # ${N}, ${#N}, ${!N}, ${N[0]}, ${N:-x}


class Call:
    """A call run on paper, command after command: the folder, the variables and the files as each command finds them,
    and what it prints. ``docs``: every heredoc's body."""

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
        self.docs: list[str] = []
        self.depth = self.temps = 0
        self.left = BUDGET

    def unknown(self, name: str, given: str = "") -> str:
        """A text that cannot be known, as a mark: ``given`` is what the call gave its source ('': nothing, so that no
        text of the call is in it; UNKNOWN: any heredoc). The mark is the same for the same ``name``, so a file a
        program names is found again by its name."""
        n = self.unknowns.setdefault((name, given), len(self.unknowns))
        return UNKNOWN + chr(FIRST + n) if n < 0xFFFF else UNKNOWN

    def maybe(self, text: str) -> list[str]:
        """The texts of the call the unknown parts of ``text`` may be."""
        given = [g for _, g in self.unknowns]
        todo, seen, out = [text], set(), []
        while todo:
            for m in MARK.finditer(todo.pop()):
                if m[1] in seen:
                    continue
                seen.add(m[1])
                k = ord(m[1]) - FIRST if m[1] else -1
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
        return self._walk(Lexer(text, powershell, self.docs).code(), powershell, stdin, cwd)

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
        words = self._ps_assigned(words) if self.ps else self._assigned(self._each(words))
        if words and words != [""]:
            out = self._command(words, stdin)
        if self.into:
            self.env[self.into[0]] = self.into[1] + out.rstrip("\n")
        for name, append in outs:
            self._write(name, self.cwd, out, append)
        return "" if outs else out

    def _each(self, words: list[str]) -> list[str]:
        """Bash's ``for NAME in ...`` done, [] left of it, or the ``words`` of another command: the loop's body is read
        once, with the one value there is, else one that may be any."""
        if words[:1] != ["for"] or words[2:3] != ["in"]:
            return words
        values = [self._value(w) for w in words[3:]]
        self.env[words[1]] = values[0] if len(values) == 1 else \
            self.unknown(f"for {words[1]}", self._spent("\n".join(values)))
        return []

    def _ps_assigned(self, words: list[str]) -> list[str]:
        """PowerShell's ``$x = ...`` before a command: its variable takes what the pipeline prints (``into``)."""
        m = _PS_ASSIGN.match(line := " ".join(words))
        if not m:
            return words
        name = m[2].lower()
        self.into = name, self.env.get(name, "") if m[3] else ""
        if m[1]:
            self.env[f"export {name}"] = name
        return line[m.end():].split(" ")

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
        prog = guards._prog(words[0]) if words else ""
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
            out.append(word[at:m.start()].translate(SHOW).replace(NIL, ""))
            code = (m[1] or "").translate(SHOW)
            text = self._variable(m[2]) if m[1] is None else \
                self._expanded(code) if code.startswith("${") else self._walk(code, self.ps).rstrip("\n")
            text, at = self._member(text, word, m.end()) if self.ps else (text, m.end())
            out.append(self._spent(text))
        return "".join(out) + word[at:].translate(SHOW).replace(NIL, "")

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

    def _expanded(self, code: str) -> str:
        """What bash's ``${...}`` gives (``code``: its text up to the closing brace): the default or the other value of
        ``:-``, ``:=`` and ``:+``, a literal text replaced (``/A/B``), an array's words; for any other edit (a part, a
        case, a pattern), a text that cannot be known and may be the variable's."""
        m = _PARAMETER.fullmatch(code)
        if not m or self.depth >= DEPTH:
            return UNKNOWN
        kind, name, item, op = m[1], m[2], m[3] or "", m[4]
        if kind == "#":
            return "0"   # a length holds no text
        if kind:
            return self.unknown(code, self._spent("\n".join(self.env.values())))
        self.depth += 1
        try:
            if (rest := op.removeprefix(":"))[:1] in ("-", "=", "+"):
                return self._default(name, rest[0], self._operand(rest[1:]))
            value = self._variable(name)
            if op.startswith("/"):
                every = op.startswith("//")
                old, _, new = op[1 + every:].partition("/")
                return self._swapped(code, value, self._operand(old), self._operand(new), every)
        finally:
            self.depth -= 1
        return value if not op and item in ("", "[@]", "[*]") else self.unknown(code, self._spent(value))

    def _operand(self, text: str) -> str:
        return self._value(Lexer(text, False, self.docs, self.depth).quoted(""))

    def _default(self, name: str, op: str, other: str) -> str:
        """``${NAME:-other}``, ``${NAME:=other}`` or ``${NAME:+other}``."""
        known = self.env.get(name, os.environ.get(name))
        if op == "+":
            return other if known else self.unknown(f"${name}+", self._spent(other))
        if op == "=" and not known:
            self.env[name] = other
        return known or other

    def _swapped(self, code: str, value: str, old: str, new: str, every: bool) -> str:
        """``${NAME/old/new}``: done for a literal ``old``, else unknown."""
        if not old or set(old) & set("*?[]\\#%\"'" + UNKNOWN) or len(new) * value.count(old) > BUDGET:
            return self.unknown(code, self._spent(f"{value}\n{new}"))
        return value.replace(old, new, -1 if every else 1)

    def _member(self, text: str, word: str, at: int) -> tuple[str, int]:
        """(``text`` past PowerShell's members of it that ``word`` names from ``at``, where they end): .Replace(A, B), a
        path's .Path or .FullName, a count's .Count."""
        while m := _PS_MEMBER.match(word, at + word.startswith(NIL, at)):
            at = m.end()
            if m[3] is not None:
                text = self._replaced(text, [(*self._operands(m[3].translate(SHOW)), True, False)])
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
        if self.ps and (said := self._ps_said(first, prog, raw, stdin)) is not None:
            return said
        words = [first, *map(self._value, raw[1:])]
        if self._builtin(prog, words[1:], stdin):
            return ""
        words = _xargs(words, stdin) if prog == "xargs" else words
        run, folder = words, self.cwd
        for run, folder, *_ in guards.actions([(words, self.cwd)], self._shell(), here=True):
            if inner := self._inner(run, folder, stdin):
                return self.run(*inner)
        self._note(run, folder, stdin, words)
        return self._prints(run, folder, stdin)

    def _note(self, run: list[str], folder: str, stdin: str, words: list[str]) -> None:
        """A command of the call, ``words``, and what it runs in ``folder`` past its wrappers: for a subclass that
        reads what some commands write."""

    def _ps_said(self, first: str, prog: str, raw: list[str], stdin: str) -> str | None:
        """What a PowerShell expression, or a script block on a pipe's text, prints; None for another command."""
        if (raw[0][:1] in ("$", NIL, SUB) or raw[0].isdigit()) and prog not in ("git", "gh"):
            return self._expression(first, raw[1:])
        blocks = [w for w in raw[1:] if w.startswith(SUB)] if prog in EACH | WHERE else []
        if not blocks:
            return None
        return self._block(blocks, stdin) if prog in EACH else self.unknown(" ".join(raw), self._spent(stdin))

    def _builtin(self, prog: str, args: list[str], stdin: str) -> bool:
        """Whether the command changes the shell alone, its folder or its variables; then it is done."""
        if prog in guards.CD or prog in guards.POP:
            self._cd(prog, args)
        elif not self.ps and prog in READS:   # each name is given it all
            self.env.update(dict.fromkeys(guards._getopt(args, READS[prog])[0] or ["REPLY"], stdin))
        elif prog == "printf" and args[:1] == ["-v"]:
            self.env["".join(args[1:2])] = " ".join(args[2:])
        else:
            return False
        return True

    def _block(self, blocks: list[str], stdin: str) -> str:
        """What ForEach-Object prints: its script blocks run once, in the call's own scope, with all the pipe gives as
        $_ (PowerShell runs them for each of its lines)."""
        into, held = self.into, {name: self.env.get(name) for name in ("_", "psitem")}
        self.env.update(dict.fromkeys(held, stdin.rstrip("\n")))
        out = "".join(self._commands(w.strip(SUB + END).translate(SHOW), "") for w in blocks)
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
            self.cwd = guards._path(unresolved(named[0]), self.cwd)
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
        if self.left <= 0:   # the texts read past the budget are unknown: no file is opened for them
            return UNKNOWN
        try:   # UTF-16, Windows PowerShell's, read so too; a mark is no file's
            return self._spent(CONTROL.sub("", guards._read_file(path, self.cwd)))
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
        given = self._given(name, args, folder, stdin)
        if name not in QUIET:
            self._saves(name, run, folder, stdin, given)
        if name in TEES:
            return stdin
        if prog in SHOWS:
            return "".join(self._read(a, folder, stdin) for a in args if a == "-" or not a.startswith("-")) or stdin
        return self._unfollowed(name, run, given)

    def _given(self, name: str, args: list[str], folder: str, stdin: str) -> str:
        """What the call gives a program: its stdin and the files the call wrote that it names; for one of FILTERS those
        of the disk too, and of all that, for a grep of a literal text, the lines that hold it."""
        if name not in FILTERS:
            return stdin + self._named(args, folder)
        named = [a.removeprefix("if=") for a in args if not a.startswith("-") and len(a) < 1024]
        given = stdin + "\n".join(self._stored(self._at(a, folder)) for a in named)
        options = [a for a in args if a.startswith("-")]
        plain = _literal(named[0].strip("^$")) if named and name in ("grep", "egrep", "fgrep") else None
        if not plain or not all(map(_GREP_PLAIN.fullmatch, options)):
            return given
        return "\n".join(line for line in given.splitlines() if plain.lower() in line.lower())

    def _named(self, args: list[str], folder: str) -> str:
        """The texts of the files the call wrote that ``args`` name."""
        return "".join(self.files.get(self._at(a, folder), "") for a in args if len(a) < 1024) if self.files else ""

    def _unfollowed(self, name: str, run: list[str], given: str) -> str:
        """What a program the model does not follow prints: unknown, ``given`` being what the call gave it."""
        if name in SILENT:
            return ""
        args = run[1:]
        if name not in QUIET:
            self.ran.append(("\n".join(args), given))
        if name in COUNTS or (name == "grep" and any(_COUNTS_ONLY.fullmatch(a) for a in args)):
            given = ""
        said = "" if args else name   # `Name` in double quotes: a name in Markdown's code marks, run by mistake
        return said + self.unknown(" ".join(run), self._spent(given)) + "\n"

    def _locates(self, name: str, run: list[str], folder: str) -> str | None:
        """The path a program prints when that is what it does; None for another program."""
        args = run[1:]
        plain = [a for a in args if not a.startswith("-")]
        if name in ("mktemp", "new-temporaryfile") or name.endswith("::gettempfilename"):
            return self._temporary(args, folder)
        if name in ("pwd", "get-location", "gl"):
            return folder
        if name in PATHS:
            return "".join(args[-1:])
        if name == "join-path":
            return "/".join(plain)
        if name in ("dirname", "basename", "split-path"):
            return _part_of(plain, name == "basename" or any(a.lower() == "-leaf" for a in args))
        if name == "git" and (parts := guards.git_parts([unresolved(w) for w in run], folder)):
            return _git_path(parts[2], parts[0]) if parts[1] == "rev-parse" else None
        return None

    def _temporary(self, args: list[str], folder: str) -> str:
        """The new file, or folder, mktemp and its like make."""
        self.temps += 1
        path = os.path.join(tempfile.gettempdir(), f"tmp.mktemp{self.temps}")
        if any(re.match(r"-[a-z]*d|--directory", a) for a in args):
            self.made.add(self._at(path, folder))
        return path

    def _edits(self, prog: str, args: list[str], folder: str, stdin: str) -> str | None:
        """What sed, or perl -p, prints when all its script does is to replace literal texts (s/A/B/g), its files
        edited under -i; None for another script or option."""
        files, inplace, edits = _script(prog, args)
        if edits is None:
            return None
        if inplace:
            for a in files:
                self._write(a, folder, self._replaced(self._read(a, folder), edits))
            return ""
        return self._replaced("".join(self._read(a, folder, stdin) for a in files) if files else stdin, edits)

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
        sources, into = _copied(name, args)
        there = self._at(into, folder)
        inside = len(sources) > 1 or into.endswith(("/", "\\")) or there in self.made or os.path.isdir(there)
        for s in sources:
            base = re.split(r"[\\/]", s)[-1]
            self._write(f"{into}/{base}" if inside else into, folder, self._read(s, folder))


def unresolved(word: str) -> str:
    """``word`` as guards reads one it cannot resolve: a path is then the folder it is read in."""
    return MARK.sub("$(?)", word)


def _part_of(plain: list[str], leaf: bool) -> str:
    """What dirname, or basename for the ``leaf``, prints of the words ``plain``: a path, then basename's suffix."""
    path = "".join(plain[:1]).rstrip("/")
    if leaf:
        return os.path.basename(path).removesuffix("".join(plain[1:2]))
    return os.path.dirname(path) or (path if UNKNOWN in path else ".")


def _copied(name: str, args: list[str]) -> tuple[list[str], str]:
    """(the files a copy reads, the file or the folder it writes)."""
    if name in guards.PS_WRITERS:
        named, words = _ps_args(args)
        into, path = _ps_named(named, "destination"), _ps_named(named, *guards._PATH)
        sources = [s for w in ([path] if path else []) + words for s in w.split(",") if s]
    else:
        sources, opts = guards._getopt(args, *guards.WRITERS[name][1:3])
        folders = [v for o, v in opts if o in guards._T]
        into = f"{folders[0]}/" if folders else None
    if into is None:
        into = sources.pop() if len(sources) > 1 else "."
    return sources, into


def _script(prog: str, args: list[str]) -> tuple[list[str], bool, list[tuple] | None]:
    """(the files, whether they are edited in place, the edits) of a sed or perl command; no edits (None) when its
    script or one of its options does more than to replace literal texts."""
    sed = prog == "sed"
    pos, opts = guards._getopt(args, "efl" if sed else "eEIMmrC", ("expression", "file", "line-length"),
                               optional="i" if sed else "i0lx")
    names = {o for o, _ in opts}
    pos = [a for a in pos if a]   # macOS's sed -i ''
    scripts = [v for o, v in opts if o in ("-e", "--expression")]
    if sed and not scripts:
        scripts, pos = pos[:1], pos[1:]
    known = {"-e", "--expression", "-i", "--in-place", "-E", "-r", "-s", "-u"} if sed else {"-e", "-p", "-i"}
    done = names <= known and (sed or "-p" in names)
    return pos, bool(names & {"-i", "--in-place"}), _replacements("\n".join(scripts)) if done else None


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

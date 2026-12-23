"""What a Bash call holds that no shell runs (wi-brain-guard-floor-misreads-edits; brain.floorguard calls it): the floor
searches a call's text for an assignment, a function or an alias, and that text also holds what the call only writes
down (a file's body), looks for (grep's pattern) or gives to an interpreter (Python code, where ``x() if y`` defines no
shell function). In December 2026, 240 of the 275 calls refused for « a shell function » held none.

brain.floorguard judges the whole text first, as before; only a call it refuses is read again without these parts, so
that this module can let a call through and never refuse one. A positive rule, in three steps; at the first doubt
nothing is taken out and the refusal stands:

1. :func:`scan` reads the call as bash does, or gives up (None): a construct it does not follow to the letter (a
   backtick, ``$'...'``, ``case``, arithmetic, a heredoc whose end is not plain) hides nothing from the floor.
2. Every program the call runs is one it knows (:data:`READERS`, :data:`TOOLS`, an interpreter): a shell, a launcher,
   a program named by a variable or run by its path may run the text, so nothing is taken out.
3. A part is then

   - **data**: the body of ``cat > FILE`` in a call that runs nothing but readers (a document's may also go to git, gh
     or the engine), FILE a plain name that is no shell profile, settings file or dot file; a message git, gh or the
     engine is given (``git commit -F -``, ``-m "$(cat <<'EOF' ...)"``); a pattern of grep or rg. What the floor lets
     the Write tool write, it lets a heredoc write: the target is judged apart, as before;
   - **code**: an interpreter's ``-c`` text or input, or a file the call writes and may run. It is read as before, but
     for a function or an alias (:func:`holds`): there, only what a shell would read as one counts (:func:`shaped`,
     :data:`ALIASED`), since the code may give it to a shell.

Standard library only: the guard hook reads it.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

from . import floor
from . import guards as g


class Unsure(Exception):
    """The reader does not follow this call: nothing is taken out of it."""


@dataclass
class Word:
    text: str = ""
    literal: bool = True       # no expansion in it: text is the word itself
    start: int = 0
    end: int = 0
    quotes: list = field(default_factory=list)   # (start, end) of each quoted part, its quotes included


@dataclass
class Simple:
    """A simple command: its words, its redirections (operator, word), its heredocs' bodies (start, end, whether bash
    expands them), whether its output goes into a pipe, the command whose word it makes and the word before that one
    when it is all a ``$( )`` holds."""
    words: list = field(default_factory=list)
    redirs: list = field(default_factory=list)
    bodies: list = field(default_factory=list)
    piped: bool = False
    host: "Simple | None" = None
    option: str = ""


RESERVED = {"if", "then", "else", "elif", "while", "until", "do", "!", "time", "{"}   # a command may follow
CLOSERS = {"fi", "done", "}"}
UNREAD_WORDS = {"case", "select", "function", "coproc", "[["}
_NAMED = re.compile(r"\$(?:\w+|[@*#?$!-])")
_BRACED = re.compile(r"\$\{[A-Za-z_]\w*(?:(?::?[-+=?]|[#%/^,])[^}{'\"`\\$\n]*)?\}")   # not ${x:y}: arithmetic
_TAG = re.compile(r"<<(-?)[ \t]*(?:'([\w.-]+)'|\"([\w.-]+)\"|([\w.-]+))(?=[ \t\n;&|<>)]|$)")
_REDIR = re.compile(r"&>>?|>>|>\||>&|>|<>|<&|<")


class _Scan:
    """:func:`scan`'s state: one pass over the text, a word and a command at a time."""

    def __init__(self, text: str, at: int = 0, nested: int = 0) -> None:
        self.t, self.n, self.i, self.nested, self.depth = text, len(text), at, nested, 0
        if nested > 8:
            raise Unsure
        self.out: list[Simple] = []
        self.cmd, self.word = Simple(), None
        self.op = ""              # a redirection that waits for its word
        self.tags: list = []      # (tag, strip tabs, expanded, its command) of the heredocs the line opened

    def _w(self) -> Word:
        if self.word is None:
            self.word = Word(start=self.i)
        return self.word

    def end_word(self) -> None:
        w, self.word = self.word, None
        if w is None:
            return
        w.end = self.i
        if self.op:
            self.cmd.redirs.append((self.op, w))
            self.op = ""
        else:
            self.cmd.words.append(w)

    def end_command(self, piped: bool = False) -> None:
        self.end_word()
        if self.op:
            raise Unsure
        c, self.cmd = self.cmd, Simple()
        while c.words and c.words[0].literal and not c.words[0].quotes and c.words[0].text in RESERVED:
            c.words.pop(0)
        first = c.words[0].text if c.words else ""
        if first in UNREAD_WORDS:
            raise Unsure
        if first == "for" or first in CLOSERS:   # for NAME in WORDS runs nothing; done < f, } > f are not followed
            texts = [w.text for w in c.words]
            if c.redirs or first == "for" and (texts[2:3] != ["in"] or {"do", "{"} & set(texts)
                                               or _SETS.search(texts[1])):
                raise Unsure
            c.words = []
        if piped and not c.words:                # { ...; } | sh, done | sh: what the pipe carries is not followed
            raise Unsure
        c.piped = piped
        if c.words or c.redirs:
            self.out.append(c)

    def run(self) -> list[Simple]:
        steps = {"'": self._single, '"': self._double, "$": self._dollar, "\\": self._escape, "\n": self._newline,
                 "<": self._less, ">": self._redirect, "&": self._amp, "|": self._pipe, "#": self._comment}
        while self.i < self.n:
            c = self.t[self.i]
            if c in " \t":
                self.end_word()
                self.i += 1
            elif c in steps:
                steps[c]()
            elif c == "`" or not c.isprintable():   # a form feed, a no-break space: a character of a word for bash
                raise Unsure
            elif c == ")" and self.nested and not self.depth:
                break
            elif c in ";()":
                self._separator(c)
            else:
                w = self._w()
                w.text += c
                w.literal = w.literal and c not in "*?[{"
                self.i += 1
        if self.tags or self.nested and self.i >= self.n:
            raise Unsure
        self.end_command()
        return self.out

    def _separator(self, c: str) -> None:
        if self.t.startswith(("((", ";;"), self.i):
            raise Unsure
        self.end_command()
        self.i += 1
        self.depth += {"(": 1, ")": -1}.get(c, 0)
        if self.depth < 0:
            raise Unsure
        if c == ")" and re.match(r"[ \t]*[|<>]", self.t[self.i:self.i + 80]):   # ( ... ) | sh
            raise Unsure

    def _comment(self) -> None:
        if self.word is not None:
            self.word.text += "#"
            self.i += 1
            return
        end = self.t.find("\n", self.i)
        self.i = self.n if end < 0 else end

    def _escape(self) -> None:
        nxt = self.t[self.i + 1:self.i + 2]
        if not nxt:
            raise Unsure
        if nxt != "\n":
            self._w().text += nxt
        self.i += 2

    def _single(self) -> None:
        w, end = self._w(), self.t.find("'", self.i + 1)
        if end < 0:
            raise Unsure
        w.text += self.t[self.i + 1:end]
        w.quotes.append((self.i, end + 1))
        self.i = end + 1

    def _double(self) -> None:
        w, start = self._w(), self.i
        self.i += 1
        while True:
            c = self.t[self.i:self.i + 1]
            if c in ("", "`"):
                raise Unsure
            if c == '"':
                break
            if c == "\\":
                nxt = self.t[self.i + 1:self.i + 2]
                w.text += "" if nxt == "\n" else nxt if nxt in '$`"\\' else c + nxt
                self.i += 2
            elif c == "$":
                self._dollar(quoted=True)
            else:
                w.text += c
                self.i += 1
        self.i += 1
        w.quotes.append((start, self.i))

    def _dollar(self, quoted: bool = False) -> None:
        """$NAME, ${NAME...} and a $( ), whose commands are the call's too; a lone $ is itself."""
        w = self._w()
        nxt = self.t[self.i + 1:self.i + 2]
        m = (_BRACED if nxt == "{" else _NAMED).match(self.t, self.i)
        if nxt == "(" and not self.t.startswith("$((", self.i):
            inner = _Scan(self.t, self.i + 2, self.nested + 1)
            cmds = inner.run()
            if len(cmds) == 1 and not self.op:
                cmds[0].host, cmds[0].option = self.cmd, self.cmd.words[-1].text if self.cmd.words else ""
            self.out += cmds
            w.text, w.literal, self.i = w.text + self.t[self.i:inner.i + 1], False, inner.i + 1
        elif m:
            w.text, w.literal, self.i = w.text + m.group(0), False, m.end()
        elif nxt in ("{", "(", "[") or nxt in ("'", '"') and not quoted:
            raise Unsure
        else:
            w.text += "$"
            self.i += 1

    def _less(self) -> None:
        if self.t.startswith("<(", self.i):
            raise Unsure
        if self.t.startswith("<<<", self.i):
            self.end_word()
            if self.op:
                raise Unsure
            self.op, self.i = "<<<", self.i + 3
        elif self.t.startswith("<<", self.i):
            m = _TAG.match(self.t, self.i)
            if not m or self.word is not None or self.op:
                raise Unsure
            self.tags.append((m.group(2) or m.group(3) or m.group(4), bool(m.group(1)), m.group(4) is not None,
                              self.cmd))
            self.i = m.end()
        else:
            self._redirect()

    def _redirect(self) -> None:
        if self.word is not None and self.word.text.isdigit() and not self.word.quotes:
            self.word = None      # a descriptor
        self.end_word()
        m = _REDIR.match(self.t, self.i)
        if not m or self.op or self.t.startswith("(", m.end()):
            raise Unsure
        self.op, self.i = m.group(0), m.end()

    def _amp(self) -> None:
        if self.t.startswith("&>", self.i):
            self._redirect()
            return
        self.end_command()
        self.i += 2 if self.t.startswith("&&", self.i) else 1

    def _pipe(self) -> None:
        either = self.t.startswith("||", self.i)
        self.end_command(piped=not either)
        self.i += 2 if either or self.t.startswith("|&", self.i) else 1

    def _newline(self) -> None:
        self.end_command()
        self.i += 1
        for tag, tabs, expanded, cmd in self.tags:
            start = self.i
            while True:
                end = self.t.find("\n", self.i)
                end = self.n if end < 0 else end
                line = self.t[self.i:end]
                if (line.lstrip("\t") if tabs else line) == tag:
                    break
                if line.strip().startswith(tag) or end >= self.n:   # « EOF) » ends it in a $( ); no end at all
                    raise Unsure
                self.i = end + 1
            if expanded and re.search(r"`|\$[({\[]", self.t[start:self.i]):
                raise Unsure
            cmd.bodies.append((start, self.i, expanded))
            self.i = min(end + 1, self.n)
        self.tags = []


def scan(command: str) -> list[Simple] | None:
    """The simple commands of a Bash call, in the order they are written; None when the reader is not sure of one."""
    try:
        return _Scan(command).run()
    except Unsure:
        return None


# --- the programs ----------------------------------------------------------------------------------------------------

# Not among them: test, [ and printf, whose -v and %d evaluate arithmetic, where a[$(...)] runs what a string holds.
# What reads, prints, copies or removes; the options and operands of theirs that write a file, or run a program, are
# held to a plain name or refused: _plain_writes.
READERS = {"cat", "echo", "ls", "wc", "head", "tail", "grep", "egrep", "fgrep", "rg", "sort", "uniq", "cut",
           "tr", "diff", "cmp", "cd", "pwd", "mkdir", "true", "false", ":", "date", "sleep", "stat",
           "sha256sum", "md5sum", "basename", "dirname", "jq", "exit", "seq", "nl", "od", "rm",
           "touch", "mktemp", "cygpath", "cp", "sed"}
# What a document or a message may go to, by the subcommands and the options that open no editor and run no program:
# git rebase --exec, git grep -O, gh alias set, brain timed -- and an option not listed here may run the file.
SENDERS = {"git", "gh", "brain"}
_SENDS = {"git": ({"add", "commit", "status", "diff", "log", "show", "rev-parse", "tag", "notes"},
                  re.compile(r"-[qmFasnA]|-am|-\d+|--(?:message|file|quiet|all|stat|cached|staged|name-only|"
                             r"name-status|oneline|short|porcelain|check|abbrev-ref|show-toplevel)(?:=.*)?|--format=.*|--")),
          "gh": ({"pr", "issue"},
                 re.compile(r"-[tbFRBHq]|--(?:title|body|body-file|repo|base|head|draft|json|jq|label)(?:=.*)?")),
          "brain": ({"item", "journal", "decision", "adr", "msg"}, re.compile(r"--?[a-z][a-z-]*(?:=.*)?"))}
# A variable that says to a program what to run or where its configuration is, set by an assignment of its own (an
# exported one keeps its export) or a loop.
_SETS = re.compile(r"(?i)edit|visual|pager|less|man|brows|askpass|shell|config|path|cmd|comm|exec|git|gh_|ssh|env|opt|"
                   r"rc$|home|ifs|preload|prompt|hook|random|^ps\d")
_PREFIX_OK = {"PYTHONIOENCODING", "PYTHONUTF8", "PYTHONDONTWRITEBYTECODE", "PYTHONPATH", "MSYS_NO_PATHCONV", "LC_ALL",
              "LANG", "TZ", "NO_COLOR"}
_TELLS = re.compile(r"-[mbt]|--(?:message|body|title|notes?|reason|evidence|text|summary|description)")   # a message
_STRICT = {"rg", "sort", "uniq", "sed", "cp", *SENDERS}   # an option of theirs writes or runs a program
TOOLS = SENDERS | {"pytest", "ruff"}   # and what runs or reads the Python files the call writes
SEARCHERS = {"grep", "egrep", "fgrep", "rg"}
DOCS = {".md", ".txt", ".json", ".jsonl", ".yaml", ".yml", ".csv", ".tsv", ".html", ".css", ".svg", ".xml", ".log",
        ".diff", ".patch", ".sql", ".rst", ".tex"}
CODE = {".py": "python", ".js": "node", ".mjs": "node", ".cjs": "node", ".rb": "ruby", ".pl": "perl", ".php": "php"}
_NAME = re.compile(r"[A-Za-z0-9_][\w.+-]*")
_SENSITIVE = re.compile(r"(?i)^(?:settings(?:\.local)?\.json|managed-settings\.json|config\.json|personal\.json|"
                        r".*profile\.ps1|(?:site|user)customize\.py|.*\.pth|.*\.gitconfig|skill\.md)$")
_KEPT_FOLDER = re.compile(r"(?i)\.(?:git|claude|config|ssh)(?:[\\/]|$)|hooks")


def lang_of(prog: str) -> str:
    from . import floorpwsh
    return floorpwsh._lang(prog)


def _assigned(command: str, cmds: list[Simple]) -> dict[str, str]:
    """{name: value} of the variables the call gives one literal word, in a command of its own, and names nowhere else
    but to expand them (no second assignment, read, for, ${NAME:=...})."""
    out = {}
    for w in (c.words[0] for c in cmds if len(c.words) == 1):
        m = re.fullmatch(r"([A-Za-z_]\w*)=([^\s*?\[$]+)", w.text)
        if m and w.literal and len(re.findall(rf"(?<![\w$]){m.group(1)}\b",
                                              command.replace("${" + m.group(1) + "}", ""))) == 1:
            out[m.group(1)] = m.group(2)
    return out


def _run_word(w: Word, given: dict[str, str]) -> str:
    """The program a command's first word names: its text when nothing in it is expanded; the interpreter that a
    variable of ``given`` names, whole; the last part of a path whose folder alone is expanded, inside quotes (no word
    split); '' for any other."""
    if w.literal:
        return w.text
    m = re.fullmatch(r"\$(?:\{(\w+)\}|(\w+))", w.text)
    if m:
        value = given.get(m.group(1) or m.group(2), "")
        return value if lang_of(g._prog(value)) else ""
    last = re.split(r"[\\/]", w.text)[-1]
    return last if w.quotes == [(w.start, w.end)] and "$" not in last and lang_of(g._prog(last)) else ""


def _program(c: Simple, given: dict[str, str] | None = None) -> tuple[str, list[Word]] | None:
    """(the program's name, its arguments), past its assignments and timeout; ('', []) for assignments alone; None for
    one the reader does not know (:func:`_run_word`), or run by its path (but an interpreter's)."""
    words, names = list(c.words), []
    while words and (m := re.match(r"([A-Za-z_]\w*)(?:\[|\+?=)", words[0].text)):
        names.append(m.group(1))
        words.pop(0)
    if any(n not in _PREFIX_OK if words else _SETS.search(n) or n in os.environ for n in names):
        return None
    if words and words[0].text == "timeout":
        words.pop(0)
        while words and (words[0].text.startswith("-") or re.fullmatch(r"[\d.]+[smhd]?", words[0].text)):
            words.pop(0)
        if not words:
            return None
    if not words:
        return "", []
    named = _run_word(words[0], given or {})
    prog = g._prog(named) if named else ""
    if prog and (lang_of(prog) or prog == words[0].text and prog in READERS | TOOLS):
        return prog, words[1:]
    return None


def _file_kind(target: Word, cwd: str) -> str:
    """What the file a call writes holds: ``docs``, a language of :data:`CODE`, ``script`` (anything else); '' when its
    name is not plain, or is one a shell, git, Python or Claude Code reads on its own."""
    name = re.split(r"[\\/]", target.text)[-1]
    if not _NAME.fullmatch(name) or _SENSITIVE.match(name) or re.search(r"[*?\[{}\n]", target.text):
        return ""
    if _KEPT_FOLDER.search(re.sub(r"\.claude[\\/]worktrees[\\/]", "", target.text[:-len(name)])):
        return ""
    full = g._path(target.text, cwd) if target.literal else ""
    if g._override_file(full) or floor.CUSTOMIZATION.search(full):
        return ""
    ext = os.path.splitext(name)[1].lower()
    if ext in ("", ".exe", ".com", ".dll", ".so"):   # ~/bin/ssh: git may start it by its name
        return ""
    return "docs" if ext in DOCS else CODE.get(ext, "script")


def _held(command: str, w: Word) -> bool:
    """Whether a word holds, as plain text, what a shell would run were it read again: a $( ) or a backtick in single
    quotes or escaped."""
    return bool(re.search(r"\\[$`]", command[w.start:w.end])) or any(
        command[a] == "'" and re.search(r"\$\(|`", command[a:b]) for a, b in w.quotes)


def _plain_writes(c: Simple, known: tuple[str, list[Word]], cwd: str) -> bool:
    """Whether a command writes only into files of a plain name (:func:`_file_kind`), and gives no option that runs a
    program or names another file to write (rg --pre, sort -o, uniq IN OUT)."""
    prog, args = known
    for op, w in c.redirs:
        if op in ("<", "<<<", "<&") or w.text == "/dev/null" or op == ">&" and re.fullmatch(r"\d+-?|-", w.text):
            continue
        if not _file_kind(w, cwd):
            return False
    if prog == "sort" and not all(_SORT.fullmatch(a.text) for a in args if a.text.startswith("-")):
        return False   # -o FILE, --compress-program=PROG in any prefix GNU takes (--co)
    if prog == "uniq" and any(not re.fullmatch(r"-.*|\d+", a.text) for a in args):
        return False
    if prog in ("cp", "sed") and not _edits(prog, args, cwd):
        return False
    if prog in _STRICT and any(not a.literal and (a.quotes != [(a.start, a.end)] or a.text[:1] in "$-" and not (
            prog in SENDERS and _TELLS.fullmatch(before.text))) for before, a in zip([Word(), *args], args)):
        return False   # rg $X, rg {--pre,sh}: an option the reader cannot read; git commit -m "$X": one value
    if prog in SENDERS and not _sends(prog, [a.text for a in args]):
        return False
    return not (prog == "rg" and any(re.match(r"--(?:pre|hostname-bin)", a.text) for a in args))


def _sends(prog: str, args: list[str]) -> bool:
    """Whether a git, gh or brain command is one :data:`_SENDS` knows, down to its options (their values skipped)."""
    subs, options = _SENDS[prog]
    if prog == "git" and args[:1] == ["-C"]:
        args = args[2:]
    return bool(args) and args[0] in subs and all(
        options.fullmatch(a) or not a.startswith("-") or a == "-" for a in args[1:])


def _written(c: Simple, prog: str, args: list[Word]) -> list[str]:
    """The names of the files a command may write: its redirections', cp's and sed's operands."""
    words = [w for op, w in c.redirs if op not in ("<", "<<<", "<&")] + (args if prog in ("cp", "sed") else [])
    return [re.split(r"[\\/]", w.text)[-1] for w in words]


def _edits(prog: str, args: list[Word], cwd: str) -> bool:
    """Whether every file cp copies or writes, and sed -i edits, has a plain name; sed's script runs no command,
    writes no file (w) and reads none in (r)."""
    from . import floorpwsh
    texts = [a.text for a in args]
    if any(t.startswith("--") or re.match(r"-[A-Za-z]*[tTlsf]", t) for t in texts):
        return False   # cp -t, --target-directory, links; sed -f, -s, --in-place and their like
    files = [a for a in args if not a.text.startswith("-")]
    if prog == "sed":
        script = floorpwsh._sed_text(texts)
        if not all(_SED.fullmatch(part.strip()) for part in re.split(r"[;\n]", script)):
            return False
        if not any(re.match(r"-[A-Za-z]*i", t) for t in texts):
            return True
        files = [a for a in files if a.text not in script.split("\n") and a.text != script]
    return bool(files) and all(_file_kind(a, cwd) for a in files)


# The only commands of a sed script the reader knows, each with a line's number, $, a pattern or none before it: p, d,
# q and a substitution with the flags g, p or a number. Any other may run a command (e), write a file (w) or read one
# in (r), glued to its argument or behind a flag (1esh x, /a/Ie, w/path).
_SED = re.compile(r"(?:(?:\d+|\$|/[^/\\\n]*/)(?:,(?:\+?\d+|\$|/[^/\\\n]*/))?)?"
                  r"(?:[pdq]|s([/|#,])(?:\\[^\n]|(?!\1)[^\\\n])*\1(?:\\[^\n]|(?!\1)[^\\\n])*\1[gp\d]*)")
_SORT = re.compile(r"-(?:[bdfghinMrRuVzcCms]+|k[\d.,bdfginrMhVR]+|t.)")


# --- the parts -------------------------------------------------------------------------------------------------------

@dataclass
class Part:
    """A piece of the call no shell runs: ``data``, or ``code`` of ``lang``."""
    start: int
    end: int
    kind: str
    text: str = ""       # as the program gets it (the shell's own escapes read)
    lang: str = ""


def parts(command: str, cwd: str = ".") -> list[Part]:
    """The parts of a Bash call no shell runs, in order (the module's docstring); [] at any doubt."""
    if "<<" not in command and "'" not in command and '"' not in command:
        return []
    cmds = scan(command)
    given = _assigned(command, cmds or [])
    known = [_program(c, given) for c in cmds or ()]
    if not cmds or any(k is None for k in known) or \
            not all(_plain_writes(c, k, cwd) for c, k in zip(cmds, known, strict=True)):
        return []
    if any(_held(command, w) for c, k in zip(cmds, known, strict=True) if k[0] not in SEARCHERS and not lang_of(k[0])
           for w in [*c.words, *(w for _, w in c.redirs)]):
        return []
    runs = {k[0] for k in known if k[0]}
    if runs & {os.path.splitext(n)[0].lower() for c, k in zip(cmds, known, strict=True) for n in _written(c, *k)}:
        return []   # a file named as a program of the call (~/bin/wc) may be the one it runs
    out: list[Part] = []
    for c, (prog, args) in zip(cmds, known, strict=True):
        out += _bodies(command, c, prog, args, runs, cwd) + _quoted(command, c, prog, args)
    return sorted(out, key=lambda p: p.start)


def _bodies(command: str, c: Simple, prog: str, args: list[Word], runs: set[str], cwd: str) -> list[Part]:
    """The heredoc bodies of one command that no shell runs, in a call that runs ``runs``."""
    bodies = [(a, b, command[a:b]) for a, b, expanded in c.bodies
              if not expanded or not re.search(r"[$`\\]", command[a:b])]
    lang = lang_of(prog)
    if lang:
        return [Part(a, b, "code", t, lang) for a, b, t in bodies]
    if prog in ("git", "gh") and _message(prog, args):
        return [Part(a, b, "data", t) for a, b, t in bodies]
    outs = [w for op, w in c.redirs if op in (">", ">>", ">|")]
    if prog == "cat" and c.host is not None and not c.redirs and not args and _told(c):
        return [Part(a, b, "data", t) for a, b, t in bodies]
    if prog != "cat" or c.piped or len(outs) != 1 or len(c.bodies) != 1 or any(w.text != "-" for w in args):
        return []
    kind = _file_kind(outs[0], cwd)
    if runs <= READERS or kind == "docs" and runs <= READERS | SENDERS:
        return [Part(a, b, "data", t) for a, b, t in bodies]
    return [Part(a, b, "code", t, "" if kind == "docs" else kind) for a, b, t in bodies] if kind != "script" else []


def _word(c: Simple, given: dict[str, str]) -> str:
    """The word that names the interpreter a command runs, as the call spells it: a variable's value."""
    w = next(w for w in c.words if lang_of(g._prog(_run_word(w, given))))
    return given.get(w.text.strip("${}"), w.text) if w.text.startswith("$") else w.text


def _told(c: Simple) -> bool:
    """Whether a $(cat <<EOF) is all of a message given to git, gh or the engine (-m, --body...)."""
    known = _program(c.host)
    return known is not None and known[0] in SENDERS and bool(_TELLS.fullmatch(c.option))


def _message(prog: str, args: list[Word]) -> bool:
    """Whether git or gh reads a message from its input: git commit, tag or notes -F -, gh's --body-file -."""
    texts = [a.text for a in args]
    if prog == "git" and next((t for t in texts if not t.startswith("-")), "") not in ("commit", "tag", "notes"):
        return False
    return any(re.fullmatch(r"-F|--(?:file|body-file|notes-file)", a) and b == "-"
               for a, b in zip(texts, texts[1:], strict=False)) or \
        any(t in ("--file=-", "--body-file=-", "--notes-file=-") for t in texts)


def _quoted(command: str, c: Simple, prog: str, args: list[Word]) -> list[Part]:
    """grep's quoted words that hold nothing bash expands, and an interpreter's inline code given as one quoted word."""
    if prog in SEARCHERS:
        return [Part(w.start, w.end, "data", command[w.start:w.end]) for w in args if w.quotes == [(w.start, w.end)]
                and (command[w.start] == "'" or "$" not in command[w.start:w.end])]
    lang = lang_of(prog)
    if not lang:
        return []
    from . import floorpwsh
    code = floorpwsh._inline_code(lang, [a.text for a in args])
    return [Part(w.start, w.end, "code", code, lang) for w in args
            if code and w.literal and w.text == code and w.quotes == [(w.start, w.end)]]


# --- code ------------------------------------------------------------------------------------------------------------

# A shell function as a shell reads it, wherever a string holds it: a compound command after its name. Looser than
# brain.floorguard.FUNCTION in what may stand between them (an escaped newline), stricter in what must follow: Python's
# « x() if y » and a sentence's « function name » are none.
_GAP = r"(?:\s|\\+[nrt]|\\\n|#[^\n]*\n)*"
_BODY = r"(?P<body>\{|\(|\[\[|(?:if|for|while|until|select|case)\b)"
_HEAD = re.compile(rf"(?:\bfunction\s+[\w.:-]+{_GAP}(?:\(\s*\))?|(?<![\w.:-])[\w.:-]+\s*\(\s*\)){_GAP}{_BODY}")
_LOOP = re.compile(r"\bdo\b|\{")
_CLOSED = {"if": re.compile(r"\bthen\b"), "case": re.compile(r"\bin\b"), "for": _LOOP, "while": _LOOP, "until": _LOOP,
           "select": _LOOP}   # the word a compound command goes on with, wherever it comes after


def shaped(code: str) -> bool:
    """Whether code holds a shell function in a shell's own shape: its head (:data:`_HEAD`), then a group, or a
    keyword whose next word (:data:`_CLOSED`) comes somewhere after. In one pass: each word's last place is looked up
    once."""
    last: dict[str, int] = {}
    for m in _HEAD.finditer(code):
        word = m.group("body")
        if word not in _CLOSED:
            return True
        if word not in last:
            last[word] = max((x.start() for x in _CLOSED[word].finditer(code)), default=-1)
        if last[word] >= m.end():
            return True
    return False


ALIASED = re.compile(r"\balias\s+[^\s=;&|]+=|\bexpand_aliases\b|\bBASH_ALIASES\s*\[|"
                     r"\bset\s+(?:-\w+\s+)*-o\s+posix\b|(?i:\b(?:set-alias|new-alias)\b|\b(?:alias|function):)")


def _without(command: str, found: list[Part], keep) -> str:
    out, at = [], 0
    for p in found:
        out += [command[at:p.start], keep(p)]
        at = p.end
    return "".join(out) + command[at:]


def _hole(p: Part) -> str:
    return ' ""\n' if p.text.endswith("\n") else ' "" '


def read(command: str, found: list[Part]) -> str:
    """``command`` without its data."""
    return _without(command, found, lambda p: command[p.start:p.end] if p.kind == "code" else _hole(p))


# What may give a text to a shell, in any language, said broadly: there, « function NAME » counts whatever follows it
# (the rest of it may come from another string: "function f" + " { ...").
_RUNS = re.compile(r"(?i)subprocess|system|popen|spawn|exec|eval|getattr|__\w|\bpty\b|importlib|call|\brun|shell|"
                   r"\w*sh\b|child|open3|passthru|proc_|qx|`")
_FUNCTION_WORD = re.compile(r"\bfunction\s+[\w.-]")


def holds(command: str, found: list[Part], pattern: re.Pattern, shape) -> bool:
    """Whether ``pattern`` is in ``command`` without its data and its code, or in a piece of its code that holds one as
    a shell reads it (``shape``: :func:`shaped`, or :data:`ALIASED`'s search; the word alone where :data:`_RUNS`)."""
    if pattern.search(_without(command, found, _hole)):
        return True
    code = [p for p in found if p.kind == "code" and pattern.search(command[p.start:p.end])]
    runs = any(_RUNS.search(p.text) for p in found if p.kind == "code")
    return any(shape(p.text) or runs and shape is shaped and _FUNCTION_WORD.search(p.text) for p in code)


# What lets Python code name the interpreter's own files, or the home's, without a path in the call's words.
_OWN_FILES = re.compile(r"(?i)\bsys\.(?!(?:stdin|stdout|stderr|argv|exit|version\w*|platform|maxsize)\b)|\benviron|"
                        r"getenv|\.brain|\.claude|venv|expand|\bhome\b|\bsite\b|sysconfig|getattr|"
                        r"__(?!(?:name|init|main|doc|future|post_init)__)\w|\bimport\s+sys\s+as\b|\bfrom\s+sys\b|"
                        r"\beval\b|\bexec\b|~")


# The modules an edit script imports that move no file by a method called replace and find none of the interpreter's.
_EDITS = {"json", "re", "sys", "pathlib", "collections", "datetime", "time", "csv", "io", "math", "statistics",
          "itertools", "functools", "textwrap", "hashlib", "string", "ast", "difflib", "yaml", "typing", "dataclasses",
          "unicodedata", "html", "__future__"}


_REACHES = re.compile(r"\bsys\b(?!\.(?:stdin|stdout|stderr|argv|exit)\b|[ \t]*(?:[,;\n]|$))|\bmatch\b|\bvars\b|"
                      r"\bPath\s*\.")


def _only_texts(code: str) -> bool:
    """Whether every .NET-like method of Python code is a text's own ``.replace("a", ...)``: a first argument that is
    one whole string and a second one (os.replace and Path.replace take a path), in code that imports only
    :data:`_EDITS`, uses sys for its streams and arguments alone and names none of its own files."""
    from . import floorpwsh
    if _OWN_FILES.search(code) or _REACHES.search(code):
        return False
    for m in re.finditer(r"\bimport\s+([^\n;#]+)|\bfrom\s+([\w.]+)\s+import\b", re.sub(r"\\\n", " ", code)):
        names = [m.group(2)] if m.group(2) else m.group(1).split(",")
        if any(n.split()[:1] != [n.strip()] or n.strip().split(".")[0] not in _EDITS for n in names):
            return False   # « import x as y » too
    return all(re.match(r"\.replace\(\s*(?:'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\")\s*,", code[m.start():])
               for m in floorpwsh.NET_WRITERS.finditer(code))


def interpreters(command: str, found: list[Part]) -> list[str] | None:
    """The paths of the Python interpreters the call runs, one for each run, when a .NET method
    (brain.floorpwsh.NET_WRITERS: ``.replace(``) is named by that code alone, none of which reaches the
    interpreter's own files (:data:`_OWN_FILES`); None else."""
    from . import floorpwsh
    code = [p for p in found if p.kind == "code"]
    if floorpwsh.NET_WRITERS.search(_without(command, found, _hole)) or \
            any(p.lang != "python" or not _only_texts(p.text) for p in code if floorpwsh.NET_WRITERS.search(p.text)):
        return None
    cmds = scan(command) or []
    given = _assigned(command, cmds)
    return [_word(c, given) for c in cmds if (k := _program(c, given)) and lang_of(k[0]) == "python"]

"""What a call's text merges with gh, for the door of a merge (brain.mergedoor; docs/merge-driver.md, « Merges are written
plainly »): each statement of the call that merges a pull request, or may, with its words when they are written plainly
and None when they are not.

The text is read by brain.shelltext, which gives what is a command and what is quoted text, the code inside a string
read in turn. A statement counts when it runs gh (its name bare, in quotes or escaped, behind a wrapper) on a merge:
``gh pr merge``, ``gh api`` with ``PUT`` on a pull's ``/merge``, a merging mutation of graphql. It counts too when the
guard cannot tell: gh's own subcommand held by a variable, a program held by one before ``pr merge``, a text that names
a merge fed to a shell, a call whose quotes cannot be followed. Whatever counts and is not plain is refused by the
door, so a doubt here is never a merge let through. What only prints or searches the words of a merge does not count.

Pure text, zero token: nothing is run.
"""

from __future__ import annotations

import re
from functools import lru_cache

from . import shelltext
from .shelltext import DOUBLE, SINGLE

MOST = 200   # gh statements read in one call; more, and it is not read as plain
DEEPEST = 16   # commands inside one another; deeper, and they are not read
EXPANDS = re.compile(r"[$`%*?\[{(@]")   # what a shell may still change in a word
MUTATION = re.compile(r"(?i)\b(mergePullRequest|enablePullRequestAutoMerge|enqueuePullRequest)\b")
NAMES = re.compile(r"(?i)merge|enqueuePullRequest")   # no merge in a text that holds neither and computes nothing
PULL_MERGE = re.compile(r"(?i)/pulls/[^/]+/merge/?(?:[?#].*)?$")   # whatever names the repo: /repositories/<id> too
PR_MERGE = re.compile(r"(?i)\bpr\b[^;|&\n]{1,80}?\bmerge\b")   # 'pr', 'merge'; pr -R acme/engine merge
MERGE_WORD = re.compile(r"(?<!\w)merge(?![\w-])", re.I)
GIT = re.compile(r"(?i)\bgit\b[^;|&\n]*")
GH = re.compile(r"(?i)(?:[^\s\x01$]*[/\\])?gh(?:\.exe)?")
DROPPED = re.compile(rf"[\\`]\r?\n|[`\\^{SINGLE}{DOUBLE}]")
CUTS = {False: re.compile(r"[;|&\n()]|(?<!\S)[{}](?!\S)"), True: re.compile(r"[;|&\r\n(){}]")}   # by PowerShell or not
TOKEN = re.compile(r"(?P<to>(?:(?<!\S)[\d*])?[<>]+[ \t]*)?(?P<word>[^\s<>]+)")   # to: the file of a redirection
ASSIGNED = re.compile(r"[A-Za-z_]\w*\+?=")
PS_ASSIGNED = re.compile(r"\$[\w:]+=")
LEADS = {"then", "do", "else", "elif", "if", "while", "until", "!", "time"}   # before a command, in bash
PRINTERS = {"echo", "printf", "grep", "egrep", "fgrep", "rg", "findstr", "select-string", "sls", "write-output",
            "write-host"}
WRAPPERS = {"env", "nohup", "nice", "command", "exec", "builtin", "sudo", "timeout", "stdbuf", "gsudo", "doas", "pkexec",
            "setsid", "unbuffer", "ionice", "wsl", "ssh", "plink", "cmd", "start", "caffeinate", "watch", "strace"}
ADDERS = re.compile(r"(?i)\b(?:xargs|parallel)\b|-exec(?:dir)?\b|-ok\b")
# The programs that run a text they are given, by the shell that reads it
RUNNERS = {**dict.fromkeys(("bash", "sh", "zsh", "dash", "ksh", "ash", "source", ".", "eval", "ssh", "plink", "su",
                            "wsl", "cmd"), False),
           **dict.fromkeys(("pwsh", "powershell", "iex", "invoke-expression"), True)}
BUILTINS = {"source", ".", "eval"}   # at the start of a command only: elsewhere an argument (brain --root .)
LEADING = {"su", "cmd", "iex", "invoke-expression"}   # after a wrapper too
STARTS = {"start-process", "saps", "start"}   # a program, its arguments in a list or a string
MAKES_CODE = re.compile(r"(?i)scriptblock\]::create|\.invokescript\b")   # PowerShell's, from a string

# A plain word: bare characters no shell changes, or quoted text with nothing to expand in it
WORD = r"""(?:[\w./:=+,~^-][\w./:#=@+,~^-]*|'[^']*'|"[^"$`\\]*")(?:[\w./:#=@+,~^-]|'[^']*'|"[^"$`\\]*")*"""
# PowerShell's: a token that opens with a quote ends with it; -x.y is cut in two; an empty argument is dropped, and a "
# inside one, or a \ before its closing quote, joins those after it (Windows PowerShell 5.1)
_SQ, _DQ = rf"'(?:[^{SINGLE}\"\\]|''|\\(?!'))*'", rf'"[^{DOUBLE}$`\\]*"(?![{DOUBLE}])'
_HERE = rf"@'[ \t]*\r?\n(?:(?!\r?\n[{SINGLE}]@)[^\"])*(?<!\\)\r?\n'@"
PS_WORD = (rf"(?:(?!-[^-\s][^\s'\"]*\.)(?:[\w./:=+~^-](?:[\w./:#=@+~^-]|{_SQ}|{_DQ})*|[\w./:=+~^\\-][\w./:#=@+~^\\-]*)"
           rf"|(?!''|\"\")(?:{_SQ}|{_DQ}|{_HERE}))(?=[\s;|&)}}]|\Z)")
_NEXT, _PS_NEXT = r"(?:\\\n)*[ \t](?:[ \t]|\\\n)*", r"[ \t](?:[ \t]|(?<=[ \t\n])`\r?\n)*"   # between two words
# The next word of a plain command, or what is none of its words: a redirection, a heredoc for its input
PLAIN = {False: re.compile(rf"{_NEXT}(?:\d?>&\d(?![\w.])|(?:\d?>{{1,2}}|&>{{1,2}}|<)[ \t]*{WORD}"
                           rf"|<<-?[ \t]*(?:'[^'\n]+'|\"[^\"\n$`\\]+\"|[\w.-]+)(?=[\s;|&)]|\Z)|(?P<word>{WORD}))"),
         True: re.compile(rf"{_PS_NEXT}(?:[\d*]?>&\d(?![\w.])|[\d*]?>{{1,2}}[ \t]*(?:\$null\b|{PS_WORD})"
                          rf"|(?P<word>{PS_WORD}))", re.I)}
ENDS = {False: re.compile(r"(?:\\\n|[ \t])*(?:\Z|[;|&)\n]|(?<=[ \t\n])#)"),
        True: re.compile(r"[ \t]*(?:\Z|[;|&)}]|\r?\n|(?<=[ \t])#)")}

# gh's options that take a value, by their long name and their letter
MERGE_VALUES = {"author-email": "A", "body": "b", "body-file": "F", "match-head-commit": "", "subject": "t",
                "repo": "R"}
API_VALUES = {"method": "X", "raw-field": "f", "field": "F", "header": "H", "input": "", "jq": "q", "template": "t",
              "preview": "p", "cache": "", "hostname": "", "repo": "R"}


# --- a gh command's words ---

def options(args: list[str], values: dict[str, str]) -> tuple[list[str], dict[str, list[str]]]:
    """(the positionals, {long name, or letter: values}) of a gh command's arguments, as its parser reads them:
    ``--x v``, ``--x=v``, ``-X v``, ``-Xv``, ``-X=v``, letters joined (``-sR v``), ``--`` ending the options."""
    letters = {short: name for name, short in values.items() if short}
    pos, opts = [], {}
    i = 0
    while i < len(args):
        a = args[i]
        i += 1
        if a == "--":
            return pos + args[i:], opts
        if a.startswith("--"):
            name, eq, value = a[2:].partition("=")
            if not eq and name in values:
                value, i = (args[i] if i < len(args) else ""), i + 1
            opts.setdefault(name, []).append(value if eq or name in values else "true")
        elif a.startswith("-") and len(a) > 1:
            for k, letter in enumerate(a[1:], 2):
                if letter not in letters:
                    opts.setdefault(letter, []).append("true")
                    continue
                value = a[k:].removeprefix("=")
                if not a[k:]:
                    value, i = (args[i] if i < len(args) else ""), i + 1
                opts.setdefault(letters[letter], []).append(value)
                break
        else:
            pos.append(a)
    return pos, opts


def on(opts: dict[str, list[str]], *names: str) -> bool:
    """Whether a boolean option is on: its last value (``--auto=false`` turns it off)."""
    return any(opts[n][-1].lower() not in ("false", "0", "f") for n in names if opts.get(n))


def merges(args: list[str], call: str = "") -> str:
    """What merges a pull request, now or later, in a gh command's arguments, '' when nothing does: ``gh pr merge``, a
    ``gh api`` PUT on a pull's ``/merge``, a graphql mutation. What may be one counts as one: a method or a path held
    by a variable, a query read from a file or a variable while ``call``, the whole call's text, holds the mutation."""
    pos, opts = options(args, MERGE_VALUES)
    if pos[:2] == ["pr", "merge"]:
        return "" if on(opts, "help", "h") else "gh pr merge"
    pos, opts = options(args, API_VALUES)
    if pos[:1] != ["api"] or on(opts, "help", "h"):
        return ""
    path = pos[1] if len(pos) > 1 else ""
    if re.search(r"(?i)(?:^|/)graphql/?(?:[?#].*)?$", path) or EXPANDS.search(path.split("/")[-1]):
        elsewhere = opts.get("input") or any(re.search(r"=@|[$`%(]", a) for a in args)
        said = next((m[1] for a in [*args, *([call] if elsewhere else [])] for m in [MUTATION.search(a)] if m), "")
        if said:
            return f"gh api graphql {said}"
    method = (opts.get("method") or [""])[-1].strip()
    put = method.upper() == "PUT" or EXPANDS.search(method) or any(
        re.search(r"(?i)method-override", h) for h in opts.get("header", []))
    return "gh api PUT .../pulls/N/merge" if put and any(_pulls_merge(p, call) for p in pos[1:]) else ""


def _pulls_merge(path: str, call: str) -> bool:
    """Whether ``path`` is a pull's /merge, or may be: what the shell expands in it, told by what is written around."""
    if PULL_MERGE.search(path):
        return True
    if not EXPANDS.search(path):
        return False
    end = re.split(r"[$`%*?\[{(@)\]}][\w:]*", path)[-1]   # what is written after the last thing expanded
    if re.fullmatch(r"(?i)\w*/?merge/?(?:[?#].*)?", end):
        return True
    return not end and ("/" not in path or bool(re.search(r"/pulls/[^/]+/[^/]*$", path)) or _says_merge(call))


def _says_merge(text: str) -> bool:
    """Whether a text holds the word merge, git's own commands left out."""
    return bool(MERGE_WORD.search(GIT.sub("", text)))


# --- the call's text ---

def bare(command: str) -> str:
    """``command`` without its quotes and escapes: g\\h and "g"h are gh."""
    return DROPPED.sub("", command)


def may_merge(command: str) -> bool:
    """The cheap test first: False for a call whose text cannot merge by gh, which is almost every call."""
    text = bare(command)
    return bool(NAMES.search(text) or "$'" in command or (re.search(r"(?i)gh", text) and EXPANDS.search(command)))


def _escaped(m: re.Match) -> str:
    """The character of one escape of bash's $'...'."""
    code = m[1]
    if code[0] in "xuU" and len(code) > 1:
        return chr(min(int(code[1:], 16), 0x10FFFF))
    return chr(int(code, 8) % 256) if code[0] in "01234567" else {"n": "\n", "t": "\t", "r": "\r"}.get(code, code)


ENCODED = re.compile(r"\$'[^']*\\[xuU0-7]")   # letters written by their numbers
ESCAPE = re.compile(r"\\(x[0-9a-fA-F]{1,2}|[0-7]{1,3}|u[0-9a-fA-F]{1,4}|U[0-9a-fA-F]{1,8}|.)", re.S)
PIECE = re.compile(r"""\$'(?P<ansi>[^'\\]*(?:\\.[^'\\]*)*)'|'(?P<single>[^']*)'|\$?"(?P<double>[^"\\]*(?:\\.[^"\\]*)*)\""""
                   r"""|\\(?P<char>.?)""", re.S)
PS_PIECE = re.compile(rf"@[{SINGLE}{DOUBLE}][^\S\r\n]*\r?\n(?P<here>.*?)\r?\n[{SINGLE}{DOUBLE}]@"
                      rf"|[{SINGLE}](?P<single>[^{SINGLE}]*(?:[{SINGLE}]{{2}}[^{SINGLE}]*)*)[{SINGLE}]"
                      rf"|[{DOUBLE}](?P<double>[^{DOUBLE}`]*(?:(?:`.|[{DOUBLE}]{{2}})[^{DOUBLE}`]*)*)[{DOUBLE}]"
                      r"|`(?P<char>.?)", re.S)


def value(raw: str, powershell: bool) -> str:
    """The word the shell makes of ``raw``; what it would expand stays as it is written."""
    def piece(m: re.Match) -> str:
        if m["char"] is not None:
            return m["char"].strip("\n")
        if m["single"] is not None:
            return re.sub(rf"([{SINGLE}])[{SINGLE}]", r"\1", m["single"]) if powershell else m["single"]
        if powershell:
            return m["here"] if m["here"] is not None else \
                re.sub(rf"`(.)|([{DOUBLE}])[{DOUBLE}]", lambda q: q[1] or q[2], m["double"], flags=re.S)
        return ESCAPE.sub(_escaped, m["ansi"]) if m["ansi"] is not None else \
            re.sub(r"\\([$`\"\\\n])", lambda q: q[1].strip("\n"), m["double"])
    return (PS_PIECE if powershell else PIECE).sub(piece, raw)


def _program(word: str) -> str:
    return re.sub(r"\.(?:exe|cmd|bat|com|ps1)$", "", re.split(r"[\\/]", word)[-1].lower())


def _computed(args: list[str], added: bool) -> bool:
    """Whether gh's own subcommand is not written in clear: a variable, a substitution, a splat, or words another
    program gives it (xargs)."""
    pos, _ = options(args, MERGE_VALUES)
    at = 1 if pos[:1] == ["pr"] else 0
    return bool(EXPANDS.search(pos[at])) if len(pos) > at else added


def _plain(command: str, i: int, powershell: bool) -> tuple[str, ...] | None:
    """The words of the gh command whose name ends at ``i``, None when one of them is not plain."""
    words = []
    while m := PLAIN[powershell].match(command, i):
        if m["word"] is not None:
            words.append(value(m["word"], powershell))
        i = m.end()
    return tuple(words) if ENDS[powershell].match(command, i) else None


def _runs_merge(words: list[str], raw: list[str], command: str, powershell: bool, depth: int) -> bool:
    """Whether a program that runs a text is given one that merges: an argument of it, its arguments joined, or, when it
    reads its input, any text of the call (a pipe, a <( ), a heredoc, a here-string)."""
    from .guards import _reads_stdin
    program, args = _program(words[0]), words[1:]
    reader = RUNNERS[program]
    texts = {*args, " ".join(args)}
    if _reads_stdin(program, args, "ps" if reader else "bash") or any(r.startswith("<(") for r in raw[1:]):
        if _names(bare(command)):
            return True
        texts |= _texts(command, powershell, depth)
    return any(statements(a, reader, depth + 1) for a in texts)


def _texts(command: str, powershell: bool, depth: int) -> set[str]:
    """Every text a call holds: its words, each statement's together, its heredocs, and those of the code in it."""
    text = shelltext.read(command, powershell)
    out = set(text.bodies)
    for span in _spans(text.mask, powershell):
        words = [value(command[slice(*m.span("word"))], powershell) for m in TOKEN.finditer(text.mask, *span)]
        out |= {*words, " ".join(words), " ".join(words[1:])}
    for code, _ in text.inner if depth < DEEPEST else ():
        out |= _texts(code, powershell, depth + 1)
    return out


def _names(call: str) -> bool:
    """Whether a text names a merge, in whatever quotes."""
    return bool(PR_MERGE.search(call) or MUTATION.search(call) or re.search(r"(?i)/pulls/\S+/merge\b", call))


def _statement(command: str, mask: str, span: tuple[int, int], powershell: bool, call: str, depth: int):
    """(its text, its words or None) of the statement at ``span`` when it merges a pull request, or may; else None."""
    a, b = span
    spots = [m.span("word") for m in TOKEN.finditer(mask, a, b) if not m["to"]]
    raw = [command[s:e] for s, e in spots]
    words = [value(r, powershell) if "\x01" in mask[s:e] else r for r, (s, e) in zip(raw, spots, strict=True)]
    first = next((k for k, w in enumerate(words) if w.lower() not in LEADS and not ASSIGNED.match(w)), None)
    if first is None or _program(words[first]) in PRINTERS:
        return None
    if powershell and MAKES_CODE.search(command, a, b) and _names(call):
        return command[a:b], None
    if _program(words[first]) in STARTS and any(_program(w) == "gh" for w in words) and (
            _names(call) or EXPANDS.search(" ".join(words))):
        return command[a:b], None
    wrapped = _program(words[first]) in WRAPPERS or bool(ADDERS.search(command, a, b))
    ran = seen = 0
    for j, word in enumerate(words):
        s, e = spots[j]
        leads = j == first or wrapped   # a command may begin here
        if powershell and (m := PS_ASSIGNED.match(word)):
            word, s, leads = word[m.end():], s + m.end(), True
        leads = leads or (powershell and words[j - 1:j] == ["="])
        name = _program(word)
        builtin = j == first or words[j - 1] in ("builtin", "command")
        runs = builtin if name in BUILTINS else leads or name not in LEADING
        if powershell and raw[j][:1] in (*SINGLE, *DOUBLE) and command[a - 1:a] != "&":
            runs = False   # a string, not a command: $bash = 'C:/Git/bin/bash.exe'
        if name in RUNNERS and runs and not ran:   # the first one: the others are in what it is given
            ran = 1
            if _runs_merge(words[j:], raw[j:], command, powershell, depth):
                return command[a:b], None
        if name == "gh":
            seen += 1
            if seen > MOST:
                return command[a:b], None
            added = bool(ADDERS.search(command, a, s))
            computed = leads and _computed(words[j + 1:], added)
            if computed or merges(words[j + 1:], call):
                clear = GH.fullmatch(mask, s, e) and not added and not computed
                said = _plain(command, e, powershell) if clear else None
                return command[s:b], said if said and merges(list(said)) else None   # said by these words alone
        elif leads and not powershell and EXPANDS.search(word) and _names(bare(word)):
            return command[a:b], None   # {gh,pr,merge,7}
        elif EXPANDS.search(word) and {"pr", "api"} & set(words[j + 1:j + 9]) and merges(words[j + 1:j + 60], call):
            return command[a:b], None   # its program may be gh
    if not seen and "gh" in call.lower() and any(
            (x.lower(), y.lower()) == ("pr", "merge") for x, y in zip(words, words[1:], strict=False)):
        return command[a:b], None   # by another name: an alias, a function
    return None


def _spans(mask: str, powershell: bool) -> list[tuple[int, int]]:
    """Where each statement of the masked text is: between the marks that end one."""
    at = [0, *(x for m in CUTS[powershell].finditer(mask) for x in m.span()), len(mask)]
    return [(a, b) for a, b in zip(at[::2], at[1::2], strict=True) if mask[a:b].strip()]


@lru_cache(maxsize=64)
def statements(command: str, powershell: bool, depth: int = 0) -> tuple[tuple[str, tuple[str, ...] | None], ...]:
    """(its text, its words after ``gh``) of each statement of the call that merges a pull request, or may (module
    docstring). The words are None unless it is written plainly: gh by its name, bare or quoted words, nothing the
    shell would change (a variable, a substitution, an argument in brackets), no argument added by another program
    (xargs, find -exec), and not in a string."""
    if not may_merge(command):
        return ()
    call, text = bare(command), shelltext.read(command, powershell)
    if depth > DEEPEST or not text.sure:   # no safe reading: what may name a merge by gh is refused
        return ((command, None),) if _names(call) or ENCODED.search(command) or (
            re.search(r"(?i)\bgh\b", call) and (_says_merge(call) or EXPANDS.search(command))) else ()
    out = []
    for span in _spans(text.mask, powershell):
        found = _statement(command, text.mask, span, powershell, call, depth)
        if found:
            out.append(found)
            if len(out) > MOST:
                return ((command, None),)
    for code, clear in text.inner:
        out += [(said, words if clear else None) for said, words in statements(code, powershell, depth + 1)]
    return tuple(out)

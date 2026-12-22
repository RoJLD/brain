"""What a call's text merges with gh, for the door of a merge (brain.mergedoor; docs/merge-driver.md, « The door of a
merge »): each statement of the call that runs gh on a merge, or may, with its words when they are written plainly and
None when they are not; and whether the rest of the call names a merge in a text.

The text is read by brain.shelltext, which gives what is a command and what is quoted text, the code inside a string
read in turn. Two questions are asked of it:

1. **Does a statement run gh on a merge?** ``gh pr merge``, ``gh api`` with ``PUT`` on a pull's ``/merge``, a merging
   mutation of graphql; or may it: gh's own subcommand held by a variable, a program held by one before ``pr merge``,
   gh after a program that may run the command it is given (``ssh box gh $sub``). The words of a merge written plainly
   are no text of the call; gh's own help of a merge (``gh pr merge --help``) is one (a trap may make it the merge).
2. **Does the call name a merge elsewhere?** (:func:`named`: in whatever quotes, a message, a heredoc, a comment, a
   variable's value, another language's code; the statements written plainly of question 1 left out). The door
   refuses such a call, whatever may run that text (the owner's choice of 2026-12-22, « Fusions par brain ship seul »):
   which program runs a text is no longer read, a question with no end (eval, trap, a hook git runs, awk's system(), a
   nameref, PowerShell's escapes), each answer a new spelling to read.

Whatever counts and is not plain is refused by the door, so a doubt here is never a merge let through. Pure text, zero
token: nothing is run.
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import NamedTuple

from . import shelltext
from .shelltext import DOUBLE, SINGLE

MOST = 200   # statements kept of one call; more, and it is not read as plain
DEEPEST = 16   # commands inside one another; deeper, and they are not read
EXPANDS = re.compile(r"[$`%*?\[{(@]")   # what a shell may still change in a word
MUTATION = re.compile(r"(?i)\b(mergePullRequest|enablePullRequestAutoMerge|enqueuePullRequest)\b")
NAMES = re.compile(r"(?i)merge|enqueuePullRequest")   # no merge in a text that holds neither and computes nothing
PULL_MERGE = re.compile(r"(?i)/pulls/[^/]+/merge/?(?:[?#].*)?$")   # whatever names the repo: /repositories/<id> too
PR = re.compile(r"(?<![\w.-])pr(?![\w-])")   # gh reads its subcommands in lower case: the PR merges, in prose, is none
AFTER_PR = re.compile(r"([^\w;|&$%-]+)(-{1,2}[\w-]+(?:=[^\s;|&]*)?|[$%][^\s;|&]*|[\w./:#-]+)")   # what is between, the next word
BETWEEN = re.compile(r"[\s\\]*|,|[^.;!?]*['\"][^.;!?]*")   # two words of one command: blanks, {pr,merge}, 'pr', 'merge'
PULLS_MERGE = re.compile(r"(?i)/pulls/[^\s/]+/merge\b")
PUT_MERGE = [re.compile(p) for p in (r"/merge(?![\w.-])", r"\bPUT\b", r"(?<!\w)api\b")]   # gh api -X PUT $p/merge: its path in pieces
GH_WORD = re.compile(r"(?i)(?<![a-z0-9])gh(?![a-z0-9])")
# gh's own subcommand computed (gh $x, gh @a, gh -R a/b pr "$1", f"gh pr {action} 7") in a call that says merge; or put
# together (gh pr ('mer'+'ge')); or gh's name (${G}h pr merge, ('g'+'h') pr merge)
GH_COMPUTED = re.compile(r"(?i)(?<!\w)gh(?:\.exe)?(?:\s+-{1,2}[\w-]+[= ]\S+){0,3}(?:\s+pr(?:\s+-{1,2}[\w-]+[= ]\S+){0,3})?\s+[\w-]*[${%@]")
# gh's verb by a name in a list of words: ["gh", "pr", sub, ...], ['gh', 'pr', *args], Perl's ("gh", "pr", $s); or after
# it: base = ["gh", "-R", r, "pr"], then base + ["merge", ...]
LISTED = re.compile(r"""(?<!\w)gh['"]\s*,\s*(?:['"][^'"\n]*['"]\s*,\s*)*?['"]pr['"]\s*(?:,\s*[*@$]?[A-Za-z_]|[\])])""")
# gh's verb joined to its text: 'gh pr ' + $v (PowerShell, Python), "gh pr " . $s (Perl)
JOINED = re.compile(r"""(?i)(?<!\w)gh(?:\.exe)?(?:\s+-{1,2}[\w-]+[= ]\S+){0,3}\s+pr[ \t]*['"][ \t]*(?:\+|\.(?![\w.]))""")
COMPUTED_GH = re.compile(r"(?i)[$)}]\w*[ \t]+pr[ \t]+merge\b|(?<!\w)gh(?:\.exe)?[ \t]+(?:pr[ \t]+(?:\([^()\s]*\+|\$\()|\$\()")
GH_HELD = re.compile(r"(?i)(?<!\w)gh(?:\.exe)?[ \t][^;|&\n]*[$@]")
MERGE_WORD = re.compile(r"(?<!\w)(?<!--)merge(?![\w-])")   # ${2:-merge} and auto-merge, not --merge
GIT = re.compile(r"(?i)\bgit\b(?:[ \t]+-[^\s;|&]+(?:[ \t]+[^\s;|&-][^\s;|&]*)?){0,4}[ \t]+merge(?![\w-])")   # git's own merge
GH = re.compile(r"(?i)(?:[^\s\x01$]*[/\\])?gh(?:\.exe)?")
DROPPED = re.compile(rf"[\\`]\r?\n|[`\\^{SINGLE}{DOUBLE}]")
CUTS = {False: re.compile(r"[;|&\n()]|(?<![^\s;|&()])[{}](?!\S)"), True: re.compile(r"[;|&\r\n(){}]")}   # by PowerShell or not
TOKEN = re.compile(r"(?P<to>(?:(?<!\S)[\d*])?[<>]+[ \t]*)?(?P<word>[^\s<>]+)")   # to: the file of a redirection
ASSIGNED = re.compile(r"([A-Za-z_]\w*)(?:\[[^\]]*\])?\+?=")

# Programs that run the text they are given: the words of a merge in any order are enough (a verb put in by -f, or added
# to a list), where the call does not name one (named refuses that call first).
RUNS_TEXT = frozenset("eval iex invoke-expression cmd powershell pwsh start-process saps start".split())
GH_KNOWN = frozenset("""api attestation auth browse cache co codespace completion gist gpg-key help issue label org pr project
release repo ruleset run search secret ssh-key status variable version workflow""".split())
PR_KNOWN = frozenset("""checkout checks close comment create diff edit list lock merge ready reopen review revert status
unlock update-branch view""".split())

LEADS = {"then", "do", "else", "elif", "if", "while", "until", "!", "time"}   # before a command, in bash
NAMED_ALONE = frozenset("[ [[ % ?".split())   # a program's whole name, though a shell expands these signs elsewhere
ALIASES = frozenset("alias set-alias sal new-alias nal".split())   # what makes a name another command
# An alias made anywhere in the call, git's too (alias.X, by -c, --config-env or GIT_CONFIG_KEY_n): beside gh's name
# and the word merge, it may make a merge of words that are none
ALIAS_TEXT = re.compile(r"(?i)\balias\b|BASH_ALIASES|--config-env|GIT_CONFIG_(?:KEY|PARAMETERS)|\b(?:set|new)-alias\b|\b(?:sal|nal)\s")


def aliases(command: str) -> bool:
    """Whether the call makes an alias while its text holds gh's name and the word merge, anywhere, git's own merge
    included (``alias git='gh pr'; git merge 7``)."""
    if "\\" in command and NUMBERED.search(command):   # letters written by their numbers: $'\x61lias'
        command = re.sub(r"\$(?=')", "", NUMBERED.sub(_escaped, command))
    text = bare(command)
    return bool((ALIAS_TEXT.search(text) or ALIAS_TEXT.search(command)) and GH_WORD.search(text) and (
        MERGE_WORD.search(text) or MUTATION.search(text)))


def _blanked(command: str) -> str:
    """``command`` with what bash expands as blanks: ${...} and $(...) and backticks, the innermost first, then $name,
    $9, $@ and their kin (gh${IFS}pr, gh$IFS$9pr)."""
    for _ in range(20):
        inner = re.sub(r"\$\{[^{}]*\}|\$\([^()]*\)|`[^`]*`", " ", command)
        if inner == command:
            break
        command = inner
    return re.sub(r"\$(?:[A-Za-z_]\w*|[0-9]|[@*#?$!_-])", " ", command)
# PowerShell: what stands before a command or an expression: a keyword, an assignment's left side, a foreach's « $x in »
PS_LEFT = re.compile(r"""(?ix) \s* (?: (?:return|throw|exit|else|do|try|finally|begin|process|end|default|:\w+)(?![\w-]) (?=[\s\x01]|\Z)
    | (?:if|elseif|while|until|switch|foreach|for|catch|param)(?![\w-]) (?:\s*\x01+|(?=\s|\Z)) | \$[\w:]+\s+in(?=[\s\x01])
    | (?:\[[\w.\x01]+\]\s*)+ (?=param(?![\w-]))   # [CmdletBinding()] param($a) ...: the attributes of a script block
    | (?:\[[\w.,\x01]*(?:\[[\w.,\[\]]*\])?\]\s*){0,4} (?:[$\x01]|(?<=\])::)[^=\s;|&,]* (?:\s*,\s*[$\x01][^=\s;|&,]*)* \s*[-+*/%]?= )""")
PS_KEY = re.compile(r"\s*[\w-]+\s*=")   # in @{ }: Name = value
PS_VALUE = re.compile(rf"[$(\[@,!+{SINGLE}{DOUBLE}]|(?:0x[\da-f]+|\d+(?:\.\d+)?(?:[kmgtp]b)?)(?=\s*(?:[-,.+*/%|;)#]|\Z))|-\w*\s*[$(\[\d]", re.I)   # no command's name
# What runs a command given after it: its options, then the command
THROUGH = {
    "timeout": re.compile(r"(?:(?:-[ks]|--(?:kill-after|signal))[ =]\S+ |--?(?:foreground|preserve-status|verbose|v) |-k\S+ )*[\d.]+[smhd]? "),
    "nohup": re.compile(""), "command": re.compile("(?:-p )?"), "builtin": re.compile(""), "exec": re.compile(""),
    "setsid": re.compile("(?:-w )?"), "nice": re.compile(r"(?:-n \S+ |-\d+ )?"), "stdbuf": re.compile(r"(?:-[ioe]\w+ )+"),
    "env": re.compile(r"(?:-u \w+ )*"),
    "xargs": re.compile(r"(?:-[0rt]+ |--null |--no-run-if-empty |-[nPL] ?\d+ |-d ?\S+ |-I ?\{\} )*"),
}

# A plain word: bare characters no shell changes, or quoted text with nothing to expand in it
WORD = r"""(?:[\w./:=+,~^-][\w./:#=@+,~^-]*|'[^']*'|"[^"$`\\]*")(?:[\w./:#=@+,~^-]|'[^']*'|"[^"$`\\]*")*"""
# PowerShell's: a token that opens with a quote ends with it; -x.y is cut in two; an empty argument is dropped, and a "
# inside one, or a \ before its closing quote, joins those after it (Windows PowerShell 5.1)
_SQ, _DQ = rf"'(?:[^{SINGLE}\"\\]|''|\\(?!'))*'", rf'"(?:[^{DOUBLE}$`\\]|\\(?![{DOUBLE}\\]))*"(?![{DOUBLE}])'
_HERE = rf"@'[ \t]*\r?\n(?!\r?\n'@)(?:(?!\r?\n[{SINGLE}]@)[^\"])*(?<!\\)\r?\n'@"
PS_WORD = (rf"(?:(?!-[^-\s][^\s'\"]*\.|-[\w-]+:['\"]|\.['\"])(?:[\w./:=+~^-](?:[\w./:#=@+~^-]|{_SQ}|{_DQ})*|[\w./:=+~^\\-][\w./:#=@+~^\\-]*)"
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


def merges(args: list[str], call: str = "", raw: list[str] | tuple = ()) -> str:
    """What merges a pull request, now or later, in a gh command's arguments, '' when nothing does: ``gh pr merge``, a
    ``gh api`` PUT on a pull's ``/merge``, a graphql mutation. What may be one counts as one: a method or a path held
    by a variable, a query read from a file or a variable while ``call``, the whole call's text, holds the mutation.
    ``raw``: the same words as they are written. One that the shell may split or drop can hold any option, and the
    ``--help`` after it may be its value."""
    spread = any(SPREAD.match(r) for r in raw)
    pos, opts = options(args, MERGE_VALUES)
    if pos[:2] == ["pr", "merge"]:
        return "" if on(opts, "help", "h") and not spread else "gh pr merge"
    if pos[:1] == ["pr"] and "merge" in pos[2:] and any(a.startswith("-") for a in args[:args.index(pos[1])]):
        return "gh pr merge"   # gh takes the word after an option for its value: pr -m 7 merge
    pos, opts = options(args, API_VALUES)
    if pos[:1] != ["api"] or (on(opts, "help", "h") and not spread):
        return ""
    path = pos[1] if len(pos) > 1 else ""
    if re.search(r"(?i)(?:^|/)graphql/?(?:[?#].*)?$", path) or EXPANDS.search(path.split("/")[-1]):
        elsewhere = spread or opts.get("input") or any(re.search(r"=@|[$`%(]", a) for a in args)
        said = next((m[1] for a in [*args, *([call] if elsewhere else [])] for m in [MUTATION.search(a)] if m), "")
        if said:
            return f"gh api graphql {said}"
    method = (opts.get("method") or [""])[-1].strip()
    put = method.upper() == "PUT" or EXPANDS.search(method) or (opts.get("method") and not method) or any(
        re.search(r"(?i)method-override", h) for h in opts.get("header", []))
    if put and any(_pulls_merge(p, call) for p in pos[1:]):
        return "gh api PUT .../pulls/N/merge"
    return "gh api .../pulls/N/merge" if spread and (
        any(PULL_MERGE.search(p) for p in pos[1:]) or PULLS_MERGE.search(call)) else ""


SPREAD = re.compile(r"\$\w+$|\$\{[^}]*\}$|\"?\$[@*]|\"?\$\{\w+\[[@*]|@[\w(]|[(`]|\$\(")   # becomes several words, or none: $x "$@" @a


def _pulls_merge(path: str, call: str) -> bool:
    """Whether ``path`` is a pull's /merge, or may be: what the shell expands in it, told by what is written around."""
    if PULL_MERGE.search(path):
        return True
    if not EXPANDS.search(path):
        return False
    end = re.split(r"[$`%*?\[{(@)\]}][\w:]*", path)[-1]   # what is written after the last thing expanded
    if re.fullmatch(r"(?i)\w*/?merge/?(?:[?#].*)?", end):
        return True
    return not end and ("/" not in path or bool(re.search(r"/pulls/[^/]+/[^/]*$", path)) or bool(MERGE_WORD.search(GIT.sub("", call))))


def _pr_merge(call: str) -> bool:
    """Whether a text says pr, then merge, as one command's words: side by side in any quotes ('pr', 'merge'), or with
    options and computed words alone between them (pr -R a/b merge)."""
    for m in PR.finditer(call):
        i, option = m.end(), False
        for _ in range(9):
            m = AFTER_PR.match(call, i)
            if not m or len(m[1]) > 40 or not BETWEEN.fullmatch(m[1]):
                break
            if m[2].rstrip(".:") == "merge":
                return True
            if not option and m[2][0] not in "-$%":
                break
            i, option = m.end(), m[2][0] == "-" and "=" not in m[2]
    return False


def names(call: str) -> bool:
    """Whether a text names a merge by gh, in whatever quotes, or gh with its own subcommand held by a variable while it
    says merge."""
    return bool(COMPUTED_GH.search(call) or GH_WORD.search(call) and (
        _pr_merge(call) or MUTATION.search(call) or PULLS_MERGE.search(call) or all(p.search(call) for p in PUT_MERGE)
        or (GH_COMPUTED.search(call) or LISTED.search(call) or JOINED.search(call)) and MERGE_WORD.search(GIT.sub("", call))))


def _says(call: str) -> bool:
    """Whether a text holds the words of one, in any order and place, git's own merge left out."""
    text = GIT.sub("", call)
    return bool(GH_WORD.search(text) and re.search(r"\b(?:pr|api)\b", text) and MERGE_WORD.search(text))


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
NUMBERED = re.compile(r"\\(x[0-9a-fA-F]{1,2}|[01][0-7]{2}|u[0-9a-fA-F]{4}|U[0-9a-fA-F]{8})")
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


class Found(NamedTuple):
    """A statement that runs gh on a merge, or may. ``words``: those after ``gh`` when it is written plainly, else None;
    ``program``: the one that may run gh's merge, '' when the statement itself is gh's; ``held``: that program is held
    by a variable, or runs the text it is given (eval, iex)."""
    text: str
    words: tuple[str, ...] | None
    program: str = ""
    held: bool = False

class _Call(NamedTuple):
    """What the whole call says, for each statement of it, inside a string or not."""
    raw: str
    text: str      # bare
    names: bool    # it names a merge (names)
    says: bool     # it holds the words of one (_says)


def _program(word: str) -> str:
    return re.sub(r"\.(?:exe|cmd|bat|com|ps1)$", "", re.split(r"[\\/]", word)[-1].lower())


def _computed(args: list[str], added: bool) -> bool:
    """Whether gh's own subcommand is not written in clear: a variable, a substitution, a splat, or words another
    program gives it (xargs)."""
    pos, _ = options(args, MERGE_VALUES)
    at = 1 if pos[:1] == ["pr"] else 0
    return bool(EXPANDS.search(pos[at])) if len(pos) > at else added


def _in_clear(args: list[str], raw: list[str]) -> bool:
    """Whether gh's command is one of its own, its name given before anything the shell may split or drop (an alias,
    ``gh 'pr'merge`` in PowerShell, ``gh -R $x`` whose value holds the rest, are not)."""
    pos, opts = options(args, MERGE_VALUES)
    if not pos:
        return bool(on(opts, "help", "version", "h") or not args)
    said = pos[:2] if pos[0] == "pr" else pos[:1]
    last = args.index(said[-1])
    return (said[0] in GH_KNOWN and (said[0] != "pr" or len(said) < 2 or said[1] in PR_KNOWN)
            and not any(SPREAD.search(r) or r[:1] in "`(" or r in ("''", '""') for r in raw[:last + 1]))


def _plain(command: str, i: int, powershell: bool) -> tuple[str, ...] | None:
    """The words of the gh command whose name ends at ``i``, None when one of them is not plain."""
    words = []
    while m := PLAIN[powershell].match(command, i):
        if m["word"] is not None:
            words.append(value(m["word"], powershell))
        i = m.end()
    return tuple(words) if ENDS[powershell].match(command, i) else None


# --- each statement ---

def _statement(command: str, mask: str, span: "_Span", powershell: bool, call: _Call) -> Found | None:
    """The statement at ``span`` when it runs gh on a merge, or may."""
    a, b = span.a, span.b
    if powershell:
        operator = span.before == "&"
        while m := PS_LEFT.match(mask, a, b) or (span.keys and PS_KEY.match(mask, a, b)):
            a, operator = m.end(), False
        if m := re.compile(r"\s*\.(?=[\x01$\s])").match(mask, a, b):
            a, operator = m.end(), True
        a += len(mask[a:b]) - len(mask[a:b].lstrip())
        if not operator and (PS_VALUE.match(command, a, b) or (span.before == "}" and command[a:a + 1] in "-.)")):
            return None   # a value, or what follows a block: a text it holds is the call's (named)
    spots = [m.span("word") for m in TOKEN.finditer(mask, a, b) if not m["to"]]
    raw = [command[s:e] for s, e in spots]
    words = [value(r, powershell) if "\x01" in mask[s:e] else r for r, (s, e) in zip(raw, spots, strict=True)]
    text = command[span.a:b]
    if not words:
        return None
    j, added = 0, False
    if not powershell:
        while j < len(words) and (words[j] in LEADS or ASSIGNED.match(words[j])):
            if call.says and words[j].startswith("BASH_ALIASES["):   # an alias by its array: what it holds is a command
                return Found(text, None, "BASH_ALIASES", True)
            j += 1
    through = 0
    while j < len(words) and _program(words[j]) in THROUGH and raw[j] == words[j]:
        through += 1
        if through > 9:   # timeout 9 timeout 9 ...: not read further
            return Found(text, None, words[j][:40])
        m = THROUGH[_program(words[j])].match(" ".join([*(re.sub(r"\s", "\x02", r) for r in raw[j + 1:j + 25]), ""]))
        at = j + 1 + m[0].count(" ") if m else len(words)
        if at >= len(words) or raw[at].startswith("-"):   # command -v gh, env -S ..., nohup alone
            break
        added = added or _program(words[j]) == "xargs"
        j = at
        while j < len(words) and ASSIGNED.match(words[j]):
            j += 1
    if j >= len(words) or (not powershell and raw[j].startswith("((")):
        return None
    word, args, args_raw = words[j], words[j + 1:], raw[j + 1:]
    if powershell and (glued := re.match(r"([\w.-]+)\(", raw[j])):   # Write-Host('x'), exit(1)
        word, args, args_raw = glued[1], [raw[j][glued.end() - 1:], *args], [raw[j][glued.end() - 1:], *args_raw]
    program = _program(word)
    if program == "gh":
        computed = _computed(args, added)
        clear = GH.fullmatch(mask, *spots[j]) and not added and not computed
        if computed or merges(args, call.text, args_raw):
            plain = _plain(command, spots[j][1], powershell) if clear else None
            return Found(command[spots[j][0]:b], plain if plain and merges(list(plain)) else None)   # by these words alone
        return Found(text, None, "gh") if (call.names or call.says) and (added or not _in_clear(args, args_raw)) else None
    if (EXPANDS.search(program) or EXPANDS.search(word)) and word not in NAMED_ALONE:   # $GH pr merge, gh${IFS}pr, & $c
        return Found(text, None, word[:40], True) if call.names or call.says or merges(args[:60], call.text, args_raw[:60]) else None
    if call.says and (program in ALIASES or program == "git" and any(re.match(r"(?i)alias\.", a) for a in args)):
        return Found(text, None, program[:40], True)   # an alias the call makes may hold gh's words: alias m='gh pr'
    if call.says and program in RUNS_TEXT and any(GH_WORD.search(a) or re.match(r'"?\$(?!\()', r) for a, r in zip(args, args_raw, strict=False)):
        return Found(text, None, program[:40], True)
    seen = 0   # a program that may run the command after it: env gh $sub, ssh box gh $sub; echo's too, unread
    for k, w in enumerate(words[j + 1:], j + 1):
        after = words[k + 1:k + 61]
        path = bool(after) and not after[0].startswith("-") and after[0] not in GH_KNOWN and bool(re.search(
            r"[/\\]" if powershell else "/", after[0])) and not EXPANDS.search(raw[k + 1])   # a file, written as it is
        named_gh = _program(w) == "gh" and (not EXPANDS.search(raw[k]) or (bool(after) and not path))   # not "$S/gh" /tmp/x
        seen += named_gh
        if seen > 9:
            return Found(text, None, program[:40])
        if named_gh and (any(EXPANDS.search(r) for r in raw[k + 1:k + 61]) or merges(after, call.text, raw[k + 1:k + 61])):
            return Found(text, None, program[:40])
    return None

class _Span(NamedTuple):
    """A statement's place in the mask, the mark before it, whether it names a function it defines (bash), and whether a
    ``Name = value`` may stand there (PowerShell's ``@{ }``)."""
    a: int
    b: int
    before: str
    defines: bool
    keys: bool


def _spans(mask: str, powershell: bool) -> list[_Span]:
    """Where each statement of the masked text is: between the marks that end one. In bash, the words of an array and
    the patterns of a case are none."""
    out: list[_Span] = []
    a, before, table = 0, "", mask.find("@{") if powershell else -1
    opened: list[str] = []   # bash: the ( , the arrays (=) and the cases open here; in? a pattern of that case is read
    first = 0                # where the statements of that pattern begin in out
    words: list[_Span] = []  # those of the array open here: commands after all, if it never ends
    for m in [*CUTS[powershell].finditer(mask), None]:
        b, mark = (m.start(), m[0]) if m else (len(mask), "")
        text, top = mask[a:b].strip(), opened[-1] if opened else ""
        if text:
            (words if "=" in opened else out).append(_Span(a, b, before, not powershell and mark == "(" and bool(re.compile(r"\(\s*\)").match(mask, b)),
                             0 <= table < a))
        if m:
            a, before = m.end(), mark
        if powershell or top == "=" and mark not in "()":
            continue
        if CASES.match(text):
            opened.append("in?")
            top, first = "in?", len(out) - (mark == ")")
        elif top in ("in", "in?") and text.split()[:1] == ["esac"]:
            opened.pop()
            top = opened[-1] if opened else ""
        if mark == "(" and top != "in?":
            opened.append("=" if top == "=" or mask[b - 1:b] == "=" else "(")
        elif mark == ")" and top == "in?":   # the pattern ends: it is no command, nor what | cuts in it
            del out[first:]
            opened[-1] = "in"
        elif mark == ")" and top in ("(", "="):
            opened.pop()
            words = words if "=" in opened else []
        elif mark == ";" and top == "in" and mask[b + 1:b + 2] in (";", "&"):
            opened[-1], first = "in?", len(out)
    return out + words


CASES = re.compile(r"(?:(?:then|do|else|elif|if|while|until|!|time)\s+)*case\s")   # a statement that opens a case


@lru_cache(maxsize=64)
def statements(command: str, powershell: bool) -> tuple[Found, ...]:
    """Each statement of the call that runs gh on a merge, or may (module docstring). Its
    words are None unless it is written plainly: gh by its name, bare or quoted words, nothing the shell would change
    (a variable, a substitution, an argument in brackets), no argument added by another program (xargs, find -exec),
    and not in a string."""
    if not may_merge(command):
        return ()   # one reading of the whole call: a statement that may merge beside a plain merge, by that merge's
    return tuple(_read(command, powershell, _call(command), 0))   # words or not, counts (gh -R $v, $G pr $_)


# What makes a statement's own words again in the next one: bash's last argument ($_), PowerShell's last and first
# tokens of the line before ($$, $^)
LAST_WORD = {False: re.compile(r"\$_(?![A-Za-z0-9_])|\$\{_(?![A-Za-z0-9_])"), True: re.compile(r"\$(?:[$^]|\{[$^]\})")}


def outside(command: str, found: tuple[Found, ...] | list[Found]) -> str:
    """The call's text without its merges written plainly: what is left of it is text,
    or code that is not plain."""
    for f in found:
        if f.words is not None:
            command = command.replace(f.text, " ", 1)
    return command


def named(text: str) -> bool:
    """Whether a text names a merge by gh (:func:`names`), in any of the ways :func:`_call` reads it."""
    return _call(text).names


@lru_cache(maxsize=64)
def _call(command: str) -> _Call:
    """What the call says, read five ways: its quotes and escapes dropped (g\\h, "g"h), its quotes as blanks (PowerShell's
    'pr'merge), as it is written ('pr', 'merge'), its \\n and \\t as the blanks printf and $'...' make of them, and
    PowerShell's `n and `t as the blanks of a string it runs."""
    if "\\" in command and NUMBERED.search(command):   # letters written by their numbers: $'\x67h'
        command = re.sub(r"\$(?=')", "", NUMBERED.sub(_escaped, command))
    text = bare(command)
    ways = {text, command, re.sub(rf"[{SINGLE}{DOUBLE}]", " ", command), bare(re.sub(r"\\[nrt]", " ", command)),
            bare(re.sub(r"`[0abefnrtv]", " ", command)),   # PowerShell's `n and `t: blanks in a string it runs
            bare(_blanked(command)),   # what bash expands as blanks: ${IFS}, ${s}, $IFS$9
            bare(re.sub(r"\$\{[^}\n]{0,256}\}|\$\w+", " ", command)),   # the same, ${x#{} too: a { that does not nest
            bare(re.sub(r"\$(?:\{(?!IFS)[^}\n]{0,256}\}|(?!IFS)[A-Za-z_]\w*|[0-9]|[@*])", "", command))}   # or empty: m$@erge
    return _Call(command, text, any(map(names, ways)), any(map(_says, ways)))


def _read(command: str, powershell: bool, call: _Call, depth: int) -> list[Found]:
    text = shelltext.read(command, powershell)
    if depth > DEEPEST or not text.sure:   # no safe reading: what may name a merge by gh is refused
        return [Found(command, None)] if call.names or ENCODED.search(command) or (
            GH_WORD.search(call.text) and (call.says or GH_HELD.search(call.text))) else []
    out = []
    for span in _spans(text.mask, powershell):
        found = _statement(command, text.mask, span, powershell, call)
        if found:
            out.append(found)
            if len(out) > MOST:
                return [Found(command, None)]
    for code, clear in text.inner:
        out += [f if clear else f._replace(words=None) for f in _read(code, powershell, call, depth + 1)]
        if len(out) > MOST:
            return [Found(command, None)]
    return out

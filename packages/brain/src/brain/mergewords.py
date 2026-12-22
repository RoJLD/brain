"""What a call's text merges with gh, for the door of a merge (brain.mergedoor; docs/merge-driver.md, « Merges are written
plainly »): each statement of the call that merges a pull request, or may, with its words when they are written plainly
and None when they are not.

The text is read by brain.shelltext, which gives what is a command and what is quoted text, the code inside a string
read in turn. Two questions are asked of it:

1. **Does a statement run gh on a merge?** ``gh pr merge``, ``gh api`` with ``PUT`` on a pull's ``/merge``, a merging
   mutation of graphql; or may it: gh's own subcommand held by a variable, a program held by one before ``pr merge``.
2. **Does the call name a merge elsewhere?** (:func:`names`: in whatever quotes, a message, a heredoc, a variable's value;
   the merges written plainly, which are judged, left out). Then each of its statements runs a program known to run
   nothing of what it is given (:data:`KNOWN`, :func:`_harmless`): printing, searching, git's own commands, gh's, files.
   Any other program may be what runs that text, and the statement counts. The programs that could are never listed:
   that list has no end (trap, env -S, $BASH, mapfile, .NET), and what it forgets is a merge let through. What this
   list forgets is a call refused, with the way out said.

Whatever counts and is not plain is refused by the door, so a doubt here is never a merge let through. Pure text, zero
token: nothing is run.
"""

from __future__ import annotations

import bisect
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

# --- the programs known to run nothing of what they are given ---

FILES = """cat tac head tail wc sort uniq cut paste comm join tr rev fold fmt nl column seq ls cp mv rm ln mkdir rmdir touch
chmod chown stat file du df diff cmp date basename dirname realpath readlink mktemp tee grep egrep fgrep rg jq md5sum
sha1sum sha256sum cksum base64 xxd od strings iconv cygpath sleep ps kill id whoami hostname uname printenv tput curl
git gh brain sed awk gawk find ruff which whereis clear"""
KNOWN = {
    False: frozenset(f"""{FILES} : true false echo printf cd pwd pushd popd test [ [[ exit return break continue shift wait
        }} {{ read set unset export local declare readonly typeset getopts umask type for case select do then else fi done
        esac""".split()),
    True: frozenset(f"""{FILES} echo write cd sl pwd pushd popd dir gci gc type sc ac del copy move md ri cpi mi ni gi gp % ?
        where foreach select measure ft fl fw group gcm gv rv compare oh exit break continue param findstr icacls where-object
        foreach-object select-object sort-object group-object measure-object compare-object tee-object select-string sls
        write-host write-output write-error write-warning write-verbose write-debug write-information write-progress
        out-null out-string out-host out-file get-content set-content add-content clear-content get-childitem get-item
        get-itemproperty get-location set-location push-location pop-location new-item remove-item copy-item move-item
        rename-item test-path join-path split-path resolve-path convert-path convertfrom-json convertto-json
        convertfrom-csv convertto-csv import-csv export-csv format-table format-list format-wide get-date get-random
        get-command get-member get-variable remove-variable get-process get-filehash start-sleep set-strictmode
        invoke-webrequest invoke-restmethod iwr irm""".split())}
GIT_KNOWN = frozenset("""add am apply archive blame branch cat-file check-ignore checkout cherry-pick clean clone commit
count-objects describe diff diff-index diff-tree fetch for-each-ref format-patch grep hash-object help init log ls-files
ls-remote ls-tree merge merge-base merge-tree mv name-rev notes pull push range-diff read-tree rebase reflog remote reset
restore rev-list rev-parse revert rm shortlog show show-branch show-ref stash status switch symbolic-ref tag update-index
update-ref version whatchanged worktree write-tree""".split())
# git's options that name a program to run
GIT_RUNS = re.compile(r"(?i)--(?:exec|upload-pack|receive-pack|open-files|ext-diff|extcmd|textconv|config|template|separate)|ext::")
GIT_LETTERS = {"rebase": "-\\w*x", "grep": "-\\w*O", "clone": "-\\w*[uc]", "ls-remote": "-\\w*u"}   # in one letter, joined or not
GIT_CONFIG = re.compile(r"(?i)(?:user|color|advice|commit|core\.(?:quotepath|autocrlf|eol|longpaths|safecrlf)|diff\.renames)"
                        r"[\w.]*=[\w@.+ -]*")   # -c: a setting that names no program
_AT = r"(?:\d+~\d+|\d+|\$\(\([\w\s$+*/-]*\)\)|\$\{?\w+\}?|\$|/(?:\\.|[^/\\\n])*/I?)"   # a line: 7, $((n-3)), $n, $, /x/
SED = re.compile(rf"""(?x) [;\s]* (?: {_AT} (?:,[ ]*(?:[+~]\d+|{_AT}))? )? [ \t]* !? [ \t]*
    (?: [pdqQ=gGhHxnNDPlFz{{}}] | :\w+ | [btT][ \t]*\w* | [aic](?:\\\n|[ \\])[^\n]* | [sy](?P<d>[^\w\s\\]) (?:\\.|(?!(?P=d))[^\\\n])* (?P=d)
        (?:\\.|(?!(?P=d))[^\\\n])* (?P=d) [gpiIM\d]* (?![\w]) )
    (?=[ \t]*(?:[;\n}}]|\Z)|(?<=\{{))""")   # one command; never e, nor s///e: they run one of the shell's
AWK_RUNS = re.compile(r"system|(?<!\|)\|(?!\|)|getline|@")
AWK_TEXT = re.compile(r'"(?:\\.|[^"\\])*"|/(?:\\.|[^/\\\n])+/')   # its strings and regexes: a | there is no pipe
AWK_WRITES = re.compile(r"\bprintf?\b[^;{}\n]*>")   # print ... > file: a file it writes (its strings and parentheses out)
AWK_STD = re.compile(r'>{1,2}\s*"/dev/(?:stdout|stderr|null)"')
# The variables whose value some program runs; refused when that value may be the merge
RUN_BY_NAME = re.compile(r"\w*(?:EDITOR|PAGER|ASKPASS|BROWSER)|PROMPT_COMMAND|PS[0-4]|ENV|BASH_ENV|SHELL|LESS\w*"
                         r"|GIT_(?!AUTHOR_|COMMITTER_)\w+|PATH|PATHEXT|BASH_FUNC_\w+")
# Where a program reads its settings (aliases, a pager, a hook): any value counts
SETTINGS = re.compile(r"HOME|USERPROFILE|XDG_\w+|GH_CONFIG_DIR|GIT_CONFIG\w*|GIT_DIR|GIT_EXEC_PATH|GIT_TEMPLATE_DIR|LD_\w+")
# Programs that run the text they are given: the words of a merge in any order are enough (a verb put in by -f, or added
# to a list). A second net, under the first one: what it forgets is caught there when the merge is named.
RUNS_TEXT = frozenset("eval iex invoke-expression cmd powershell pwsh start-process saps start".split())
GH_KNOWN = frozenset("""api attestation auth browse cache co codespace completion gist gpg-key help issue label org pr project
release repo ruleset run search secret ssh-key status variable version workflow""".split())
PR_KNOWN = frozenset("""checkout checks close comment create diff edit list lock merge ready reopen review revert status
unlock update-branch view""".split())
# PowerShell's methods that only read or write a text
METHODS = frozenset("""add append clear close contains containskey count endswith equals escape exists format frombase64string
getbytes getencoding getfilename gettempfilename gettemppath getstring indexof insert isnullorempty isnullorwhitespace
join lastindexof length match matches next normalize padleft padright parse readalllines readalltext readtoend remove
replace reverse round split startswith substring toarray tobase64string tolower tolowerinvariant tostring toupper trim
trimend trimstart unescape waitforexit writealllines writealltext writeline getenumerator gettype adddays addhours addminutes
addseconds max min abs floor ceiling combine startnew stop restart new getfolderpath getfiles getdirectories tostring
getvalue sort select where""".split())
METHOD = re.compile(r"(?:(?<!\.)\.(?!\.)|::)[ \t]*(\$?\w*|\x01+)(?=\x01)")
SUBSCRIPT = re.compile(r"\w\[[^\]\n]*(?:\$\(|`)")   # a[$(...)]: bash runs it in a quoted name too (test -v, unset, declare)

# Git's own files, which name what a git command runs (a hook, a pager, an alias, a filter): its folder (a worktree's
# .git file, a bare repo's folder), its settings (~/.gitconfig, /etc/gitconfig, $XDG_CONFIG_HOME/git/config), its
# attributes, a folder of hooks (core.hooksPath's .githooks, husky's)
GIT_FILE = re.compile(r"""(?ix) (?:^(?:--?[\w-]+[=:]|-\w)?|[/\\=:]) (?: [\w.-]*\.git(?:[/\\]|$) | \.?gitconfig[^/\\]*$
    | \.gitattributes$ | git[/\\](?:config|attributes)$ | (?:\.?git[-_]?|\.)?hooks(?:[/\\]|$) | \.husky(?:[/\\]|$) )""")
# A path the shell computes whose file is named like one of git's: ${D}it/config, .gi?/config, $d/attributes
GIT_TAIL = re.compile(r"(?i)(?:^|[/\\=:}*?\]])(?:config(?:\.worktree)?|attributes|[^/\\]*gitconfig[^/\\]*)$")
# A call that names one of them, or asks git where they are: a path it computes may then be one
GIT_NAMED = re.compile(r"""(?ix) (?:^|[\s'"=:(/\\]) (?: \.git(?:[/\\]|(?=[\s'";|&)]|$)) | [\w.-]+\.git[/\\] | \.?gitconfig
    | \.gitattributes | (?:\.?git[-_]?|\.)?hooks[/\\] | \.husky\b ) | --(?:absolute-)?git-(?:dir|path|common-dir)\b
    | \bGIT_(?:COMMON_)?DIR\b""")
# The known programs that write the files their arguments name, and those after which a relative path is in a folder
_WRITES = "cp mv ln install tee uniq sort xxd iconv curl"   # the programs of FILES that do
WRITES = {False: frozenset(_WRITES.split()),
          True: frozenset(f"""{_WRITES} set-content sc add-content ac out-file copy-item cpi copy move-item mi move new-item ni
              tee-object rename-item rni ren export-csv invoke-webrequest iwr invoke-restmethod irm""".split())}
GOES = frozenset("cd pushd chdir sl set-location push-location".split())
WRITE_METHOD = re.compile(r"(?i)(?:\.|::)\s*(?:WriteAll\w*|AppendAll\w*|Copy|Move|Create\w*|Open\w*|Replace)\s*\Z")   # .NET's

LEADS = {"then", "do", "else", "elif", "if", "while", "until", "!", "time"}   # before a command, in bash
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
    """A statement that merges a pull request, or may. ``words``: those after ``gh`` when it is written plainly, else
    None; ``program``: the one that may run the merge the call names, '' when the statement itself is gh's; ``wrote``:
    the file of git's own the statement writes, or may (a git command then runs what it names)."""
    text: str
    words: tuple[str, ...] | None
    program: str = ""
    wrote: str = ""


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


# --- a program that runs nothing of what it is given ---

def _git(args: list[str], added: bool) -> bool:
    """Whether a git command runs no program its arguments name: no alias, no ``rebase --exec``, no setting that is
    one."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] in ("-C", "--git-dir", "--work-tree"):
            i += 2
        elif args[i] == "-c" and GIT_CONFIG.fullmatch("".join(args[i + 1:i + 2])):
            i += 2
        elif args[i] in ("--no-pager", "-P", "--version", "--help", "--no-optional-locks") or re.match(
                r"--(?:git-dir|work-tree)=", args[i]):
            i += 1
        else:
            return False
    sub, rest = "".join(args[i:i + 1]), args[i + 1:]
    if not sub:
        return not added
    if sub == "config":   # read, or a setting that names no program
        said = [a for a in rest if not a.startswith("-")]
        reads = rest[:1] in (["get"], ["list"]) or any(re.fullmatch(r"--(?:get|get-all|get-regexp|list)|-l", a) for a in rest)
        return len(said) < 2 or reads and len(said) < 3 or bool(GIT_CONFIG.fullmatch("=".join(said)))
    if added and sub in ("rebase", "grep", "clone", "ls-remote", "fetch", "pull", "push") or (
            sub in GIT_LETTERS and any(re.match(GIT_LETTERS[sub], a) for a in rest)):
        return False
    texts = {i + 1 for i, a in enumerate(rest) if re.fullmatch(r"-\w*[mFbB]|--(?:message|file|grep|author|format)", a)}
    return sub in GIT_KNOWN and not any(GIT_RUNS.match(a) for i, a in enumerate(rest) if i not in texts)


def _script(args: list[str], takes: str, flags: str, anywhere: bool) -> tuple[list[str], list[str]] | None:
    """(the scripts given by an option, the positionals) of a sed or awk command; None when an option is not known.
    ``takes``: the options that take a value, a script's first; ``flags``: a pattern of the others; ``anywhere``: an
    option after a positional is one too (GNU sed), not a file (awk)."""
    scripts, pos, i = [], [], 0
    while i < len(args):
        a = args[i]
        i += 1
        if a in takes.split():
            if a in ("-e", "--expression"):
                scripts.append("".join(args[i:i + 1]))
            i += 1
        elif a == "--":
            pos += args[i:]
            break
        elif a.startswith("-") and len(a) > 1 and (anywhere or not pos):
            if not re.fullmatch(flags, a):
                return None
        else:
            pos.append(a)
    return scripts, pos


def _sed(args: list[str]) -> bool:
    """Whether a sed runs no command: its scripts are read one command at a time, and one that is not understood is not
    known."""
    read = _script(args, "-e --expression", r"-[nEruszi]+|-i\S*|--(?:quiet|silent|regexp-extended|in-place\S*)", True)
    if not read or not (read[0] or read[1]):
        return False   # its script comes from elsewhere: xargs, a file
    for script in read[0] or read[1][:1]:
        i, script = 0, script.strip()
        while i < len(script):
            m = SED.match(script, i)
            if not m:
                return False
            i = m.end() + len(script[m.end():]) - len(script[m.end():].lstrip("; \t\n"))
    return True


AWK_WORD = re.compile(r"[A-Za-z_]\w*|\d+(?:\.\d*)?(?:[eE][-+]?\d+)?|\$\w*")
AWK_EXPECTS = frozenset("print printf return in getline case do else".split())   # an operand follows them


def _awk_code(script: str) -> str | None:
    """awk's code with its strings, regexes and comments blanked; a / starts a regex only where an operand is expected
    (x=4/2 divides). None when a string or a regex does not end on its line: no safe reading."""
    out, i, operand, n = [], 0, False, len(script)
    while i < n:
        c = script[i]
        if c == '"' or (c == "/" and not operand):
            j = i + 1
            while j < n and script[j] != c:
                if script[j] == "\n":
                    return None
                j += 2 if script[j] == "\\" else 1
            if j >= n:
                return None
            out.append(" " * (j + 1 - i))
            i, operand = j + 1, True
        elif c == "#":
            j = script.find("\n", i)
            j = n if j < 0 else j
            out.append(" " * (j - i))
            i = j
        elif m := AWK_WORD.match(script, i):
            out.append(m[0])
            i, operand = m.end(), m[0] not in AWK_EXPECTS
        else:
            out.append(c)
            i += 1
            if c in ")]":
                operand = True
            elif not c.isspace() or c == "\n":
                operand = c in "+-" and script[i - 2:i] in ("++", "--") and operand
    return "".join(out)


def _awk(args: list[str]) -> bool:
    """Whether an awk runs no command: no system(), no pipe, no file of its own code, and writes no file (print > f:
    one of git's may be it, whatever names it)."""
    read = _script(args, "-F -v", r"-[Fv].+", False)
    if not (read and read[1]):
        return False
    text = _awk_code(AWK_STD.sub("", read[1][0]))
    if text is None:
        return False
    bare = re.sub(r"(?:\\|,|&&|\|\|)[ \t]*\r?\n", " ", text)   # what continues on the next line
    for _ in range(20):   # print ($1 > 3) compares: the parentheses out, the innermost first
        if (inner := re.sub(r"\([^()]*\)", "", bare)) == bare:
            break
        bare = inner
    return not AWK_RUNS.search(text) and not AWK_WRITES.search(bare)


def _own_file(word: str, call: str) -> bool:
    """Whether a program's name is a file's path that may be the call's own script, whatever it is called (./test,
    bin/brain): a relative path, or one the call writes."""
    return bool(re.search(r"[/\\]", word)) and (not re.match(r"[/~$]|[A-Za-z]:|%", word) or bool(
        re.search(r">\s*[\"']?" + re.escape(word), call)))


@lru_cache(maxsize=64)
def _git_named(call: str) -> bool:
    return bool(GIT_NAMED.search(call))


def _computes(raw: str) -> bool:
    """Whether the shell may make of the word ``raw`` another path than the one written: what it expands outside
    single quotes."""
    return bool(EXPANDS.search(re.sub(r"'[^']*'", "", raw)))


def _git_files(program: str, args: list[str], raw: list[str], powershell: bool, added: bool, named: bool) -> str:
    """The file of git's own (:data:`GIT_FILE`) a known program writes or goes into, '' when none: the files cp, tee or
    Set-Content are given, sed -i's, git's --output, the folder of cd. ``named``: the call names one of git's files
    (:data:`GIT_NAMED`), so a path the shell computes, or that xargs gives, may be it."""
    if program == "git":   # git writes where -o or --output say (diff, format-patch, archive)
        given = [a.partition("=")[2] for a in args if re.match(r"--output(?:-directory)?=", a)]
        at = [i + 1 for i, a in enumerate(args) if a in ("-o", "--output", "--output-directory") and i + 1 < len(args)]
        args, raw = [*given, *(args[i] for i in at)], [*given, *(raw[i] for i in at)]
    elif program == "sed" and not any(re.fullmatch(r"-[a-zA-Z]*i\S*|--in-place\S*", a) for a in args):
        return ""
    elif program not in WRITES[powershell] and program not in GOES and program != "sed":
        return ""
    for a, r in zip(args, raw, strict=False):
        if GIT_FILE.search(a.rstrip(",")):
            return a.rstrip(",")
        if _computes(r) and (named or GIT_TAIL.search(a.rstrip(","))) and not re.fullmatch(r"(?i)\$null", a):
            return a
    return "the files xargs gives it" if added and named and program not in GOES else ""


def _redirected(command: str, mask: str, a: int, b: int, powershell: bool, named: bool) -> str:
    """The file of git's own a redirection of the statement at ``a``-``b`` writes (> f, >> f, 3> f), or may: one the
    shell computes in a call that names one of git's files. '' when none."""
    for m in TOKEN.finditer(mask, a, b):
        if m["to"] and ">" in m["to"]:
            s, e = m.span("word")
            raw = command[s:e]
            path = value(raw, powershell) if "\x01" in mask[s:e] else raw
            if GIT_FILE.search(path) or _computes(raw) and (named or GIT_TAIL.search(path)) and not re.fullmatch(
                    r"(?i)\$null", path):
                return path
    return ""


def _harmless(program: str, args: list[str], powershell: bool, added: bool) -> bool:
    """Whether ``program`` is known to run nothing of what it is given: its arguments, its input, a variable.
    ``added``: other arguments come from its input (xargs). A write into git's own files is not: a git command runs
    what they name."""
    if program in THROUGH and not added and (not args or program == "command" and args[0] in ("-v", "-V")):
        return True   # nothing after it: exec 3>&1
    if program not in KNOWN[powershell] or _git_files(program, args, args, powershell, added, False):
        return False
    if program in ("git", "sed", "awk", "gawk"):   # xargs adds the files a sed or awk reads
        return _git(args, added) if program == "git" else (_sed if program == "sed" else _awk)(args)
    if program == "brain":
        return "timed" not in args   # it times the command it is given, after brain's own options (--root X timed)
    if program == "find":   # what -exec runs is read in turn
        if added or len(args) > MOST:
            return False
        for i, a in enumerate(args):
            ran, end = _program("".join(args[i + 1:i + 2])), next((k for k in range(i, len(args)) if args[k] in (";", "+")), None)
            if re.match(r"-(?:ok|fprint|fls)", a) or a.startswith("-exec") and (
                    end is None or ran == "gh" or not _harmless(ran, args[i + 2:end], powershell, True)):
                return False
        return True
    if program in ("rg", "sort"):
        return not added and not any(re.match(r"--(?:pre|hostname-bin|compress-prog|files0)", a) for a in args)
    if not powershell and program in ("test", "[", "[[", "declare", "typeset", "local", "export", "readonly", "read", "unset", "printf"):
        return not any(SUBSCRIPT.search(a) or ((m := ASSIGNED.match(a)) and _run_by_name(m[1], a[m.end():])) for a in args)
    if powershell and any(re.match(r"""(?i)['"]?(?:function|alias|env|variable):""", a) for a in args):
        return False   # a file's cmdlet on a drive that holds functions: it makes a command
    if powershell and program in ("%", "foreach", "foreach-object") and len(args) > 1:   # % Name 'x' calls the method Name
        return args[0].startswith("-") and not args[0].lower().startswith("-m") or args[0].lower() in METHODS
    return True


def _run_by_name(name: str, value: str) -> bool:
    """Whether a variable some program runs (PAGER) or reads its settings from (HOME, GIT_CONFIG_*) is given a value
    that may be a merge: it names one, or expands, or it is a folder of settings. PATH may add folders that are
    absolute, and itself."""
    if SETTINGS.fullmatch(name):
        return True
    if not RUN_BY_NAME.fullmatch(name):
        return False
    if name == "PATH":
        parts = bare(value).split(":" if ";" not in value else ";")
        return not all(re.fullmatch(r"\$\{?PATH\}?|/[^$`]*|[A-Za-z]:[/\\][^$`]*", p) for p in parts)
    return bool(re.search(r"[$`(]", value)) or names(bare(value))


NAMED = re.compile(r"""(?<![\w${])([A-Za-z_]\w*)(?:=("(?:[^"`\\$]|\$(?!\())*"|'[^']*'|[^\s;|&()'"`\\]*)(?=[\s;|&)]|\Z))?""")
PS_NAMED = re.compile(rf"""(?i)\$(?:(?:script|global|local):)?(\w+)(?:\s*=\s*([{SINGLE}][^{SINGLE}\n]*[{SINGLE}]|[{DOUBLE}](?:[^{DOUBLE}`\n$]|\$(?:env:\w+|PWD|HOME|PSScriptRoot)\b)*[{DOUBLE}])
    (?=\s*(?:[;\r\n]|\Z))|(\s*(?:[-+*/]=|=|,\s*\$|in\b)))?""", re.X)
HELD = frozenset("git gh brain grep rg jq curl find sed awk python python3 py node npm uv uvx cargo go make kubectl".split())


def _prose(call: str) -> list[tuple[int, int]]:
    """Where bash's quoted texts hold words and nothing it expands ('Plan B: x', a message): a name there is no variable
    the shell is given. None of it when the text cannot be followed."""
    reading = shelltext.read(call, False)
    if not reading.sure:
        return []
    mask = reading.mask
    return [m.span() for m in re.finditer("\x01+", mask)
            for t in [call[m.start():m.end()]]
            if len(t) > 1 and t[0] in "'\"" and t[-1] == t[0] and re.search(r"\s", t) and not re.search(r"[$`\\]", t)
            and not ASSIGNS.intersection(_before(mask, m.start()).split())]


def _before(mask: str, i: int) -> str:
    """The words of the statement before ``i`` in the mask, 400 characters at most."""
    start = max(0, i - 400)
    return mask[max([start - 1, *(mask.rfind(c, start, i) for c in ";|&\n(){}")]) + 1:i]


# The builtins that give a variable the text they are given: declare 'B[0]=x y' is no prose
ASSIGNS = frozenset("declare typeset local export readonly read printf unset eval let mapfile readarray getopts alias".split())


@lru_cache(maxsize=4)
def _assigned(call: str, powershell: bool) -> dict[str, str]:
    """What each variable holds, where the call gives it one text written in clear and nothing else in it may give
    another: in bash, its name stands nowhere else without its $ (read B, for B in, printf -v B), prose in quotes left
    out. Only where that text begins by a program of HELD: were the variable empty after all (RUN=echo under a
    condition), what follows it would be the command."""
    said: dict[str, set[str | None]] = {}
    prose = [] if powershell else _prose(call)
    starts = [s for s, _ in prose]
    for m in (PS_NAMED if powershell else NAMED).finditer(call):
        if powershell and not (m[2] or m[3]):
            continue   # read, not given
        k = bisect.bisect_right(starts, m.start()) - 1
        if m[2] is None and k >= 0 and m.start() < prose[k][1] and not re.match(r"\s*(?:\+?=|\[)", call[m.end():]):
            continue   # Plan B, in a message; not B+=, B[0]=
        said.setdefault(m[1].lower() if powershell else m[1], set()).add(m[2])
    texts = {name: word[1:-1] if word[:1] in (*SINGLE, *DOUBLE) else word
             for name, held in said.items() if len(held) == 1 for word in held if word}
    return {k: v for k, v in texts.items() if _program(v if powershell else (v.split() or [""])[0]) in HELD}


# --- each statement ---

def _statement(command: str, mask: str, span: "_Span", powershell: bool, call: _Call) -> Found | None:
    """The statement at ``span`` when it merges a pull request, or may, or may run the merge the call names."""
    a, b = span.a, span.b
    value_only = gives = False
    if powershell:
        operator = span.before == "&"
        while m := PS_LEFT.match(mask, a, b) or (span.keys and PS_KEY.match(mask, a, b)):
            a, operator = m.end(), False
            name = re.fullmatch(r"(?i)\s*\$env:(\w+)\s*\+?=", m[0])
            gives = gives or bool(name and _run_by_name(name[1].upper(), command[a:b]))
        if m := re.compile(r"\s*\.(?=[\x01$\s])").match(mask, a, b):
            a, operator = m.end(), True
        a += len(mask[a:b]) - len(mask[a:b].lstrip())
        value_only = not operator and (bool(PS_VALUE.match(command, a, b)) or (
            span.before == "}" and command[a:a + 1] in "-.)"))   # what follows a block: its command's options, a method
    spots = [m.span("word") for m in TOKEN.finditer(mask, a, b) if not m["to"]]
    raw = [command[s:e] for s, e in spots]
    words = [value(r, powershell) if "\x01" in mask[s:e] else r for r, (s, e) in zip(raw, spots, strict=True)]
    text = command[span.a:b]
    named = call.names and _git_named(call.raw)
    if call.names and (wrote := _redirected(command, mask, span.a, b, powershell, named)):
        return Found(text, None, (words or ["a redirection"])[0][:40], wrote)
    if not words:
        return None
    if gives and call.names:
        return Found(text, None, text.strip()[:40])
    if value_only:   # PowerShell's: a value, unless it calls a method that is not known, or = hides a command
        wrote = next((w.rstrip(",") for w in words if GIT_FILE.search(w.rstrip(","))), "") if call.names else ""
        if not wrote and named and span.before == "(" and WRITE_METHOD.search(mask[max(0, span.a - 81):span.a - 1]):   # File.Copy($a, $b)
            wrote = next((w for w, r in zip(words, raw, strict=True) if _computes(r)), "")
        if wrote:
            return Found(text, None, words[0][:40], wrote)
        known = "=" not in mask[a:b] and all(m[1].lower() in METHODS for m in METHOD.finditer(mask, a, b))
        return None if known or not call.names else Found(text, None, words[0][:40])
    j, added = 0, False
    if not powershell:
        while j < len(words) and (words[j] in LEADS or ASSIGNED.match(words[j])):
            m = ASSIGNED.match(words[j])
            gives = gives or bool(m and _run_by_name(m[1], raw[j][raw[j].index("=") + 1:] if "=" in raw[j] else ""))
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
            gives = gives or _run_by_name(ASSIGNED.match(words[j])[1], raw[j].partition("=")[2])
            j += 1
    if gives and call.names:
        return Found(text, None, words[0][:40])
    if j >= len(words) or (not powershell and raw[j].startswith("((")):
        return None
    word, args, args_raw = words[j], words[j + 1:], raw[j + 1:]
    if powershell and (glued := re.match(r"([\w.-]+)\(", raw[j])):   # Write-Host('x'), exit(1)
        word, args, args_raw = glued[1], [raw[j][glued.end() - 1:], *args], [raw[j][glued.end() - 1:], *args_raw]
    held = re.fullmatch(r"\$\{?(\w+)\}?", word)
    said = _assigned(call.raw, powershell).get(held[1].lower() if powershell else held[1], "") if held else ""
    if said:   # B=~/bin/brain; $B item ...: what the shell makes of it; bash splits it when it is not in quotes
        word, *more = [said] if powershell or raw[j][:1] == '"' else said.split() or [said]
        args, args_raw = [*more, *args], [*more, *args_raw]
    program = _program(word)
    if call.names and (wrote := _git_files(program, args, args_raw, powershell, added, named)):
        return Found(text, None, program[:40], wrote)
    if program == "gh":
        computed = _computed(args, added)
        if computed or merges(args, call.text, args_raw):
            clear = GH.fullmatch(mask, *spots[j]) and not added and not computed
            plain = _plain(command, spots[j][1], powershell) if clear else None
            return Found(command[spots[j][0]:b], plain if plain and merges(list(plain)) else None)   # by these words alone
        return Found(text, None, "gh") if (call.names or call.says) and (added or not _in_clear(args, args_raw)) else None
    if EXPANDS.search(program) and program not in KNOWN[powershell]:   # a program the text does not say
        return Found(text, None, word[:40]) if call.names or call.says or merges(args[:60], call.text, args_raw[:60]) else None
    if span.defines:
        return Found(text, None, word[:40]) if call.names else None
    if call.names and (_own_file(word, call.raw) or not _harmless(program, args, powershell, added)) or (
            call.says and program in RUNS_TEXT and any(GH_WORD.search(a) or re.match(r'"?\$(?!\()', r) for a, r in zip(args, args_raw, strict=False))):
        return Found(text, None, program[:40])
    if program not in KNOWN[powershell]:   # env gh $sub, ssh box gh $sub
        seen = 0
        for k, w in enumerate(words[j + 1:], j + 1):
            seen += _program(w) == "gh"
            if seen > 9:
                return Found(text, None, program[:40])
            after = words[k + 1:k + 61]
            if _program(w) == "gh" and (EXPANDS.search("".join(after[after[:1] == ["pr"]:][:1])) or merges(after, call.text, raw[k + 1:k + 61])):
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
    """Each statement of the call that merges a pull request, or may, or may run the merge the call names (module
    docstring). Its words are None unless it is written plainly: gh by its name, bare or quoted words, nothing the
    shell would change (a variable, a substitution, an argument in brackets), no argument added by another program
    (xargs, find -exec), and not in a string."""
    if not may_merge(command):
        return ()
    found = _read(command, powershell, _call(command), 0)
    plain = [f.text for f in found if f.words is not None]
    if plain and len(plain) < len(found):   # the text of a merge judged for itself is nothing another program is given
        rest = command
        for text in plain:
            rest = rest.replace(text, " ", 1)
        call = _call(rest)
        if not call.names:
            found = _read(command, powershell, call._replace(raw=command), 0)
    return tuple(found)


def _call(command: str) -> _Call:
    """What the call says, read four ways: its quotes and escapes dropped (g\\h, "g"h), its quotes as blanks (PowerShell's
    'pr'merge), as it is written ('pr', 'merge'), and its \\n and \\t as the blanks printf and $'...' make of them."""
    if "\\" in command and NUMBERED.search(command):   # letters written by their numbers: $'\x67h'
        command = re.sub(r"\$(?=')", "", NUMBERED.sub(_escaped, command))
    text = bare(command)
    ways = {text, command, re.sub(rf"[{SINGLE}{DOUBLE}]", " ", command), bare(re.sub(r"\\[nrt]", " ", command))}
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

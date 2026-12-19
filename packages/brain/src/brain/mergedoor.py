"""The door of a merge (wi-brain-merge-queue-combined-ci; packages/brain/docs/merge-driver.md, « The door of a merge »):
in a repo whose config.json entry says ``merge.repos.<owner/name>.ready_required: true``, a pull request merges only
with a green ``brain merge-ready`` of its head, whose merged tree was tested on the base as it is at that moment. Two
PRs green alone can break the base together; no check of either one alone says so. Off by default. Zero token.

What the door asks, all of it (:func:`merge_refusal`; '' lets the merge through, anything it cannot read refuses):

- a stamp of brain.mergeready for that repo, PR and head, of the version this engine writes: a missing, unreadable,
  older or newer one is never green;
- GitHub's answer now (one ``gh api graphql`` call, bounded, :func:`pr_now`): the PR's head is the stamp's, its base
  branch too;
- a proof of the merged tree (the stamp's ``tested`` list, :func:`holds`) that holds for the base's commit now. A proof
  is one of: ``head`` (the head held the base's tip ``onto``: its own CI ran on the merged tree), ``tests`` (``brain
  merge-ready N --test``: the tests of the PR's merge onto ``onto``), ``together`` (``--with ... --test``: the PR is
  the last of a set tested as one, and it holds once the base's tree is ``onto_tree``, the set's before it merged).

Who passes by it: the guard ``merges:ready`` (brain.guards.check_merge_ready) for a session's ``gh pr merge``, ``gh
api`` with ``PUT`` on a pull's ``/merge`` and ``gh api graphql``'s merging mutations; ``brain ship``'s one-by-one
merges; the night queue's. The merge train proves its own merged trees, each compared with the one it proved
(brain.mergetrain); the engine's own PRs of generated views and recorded answers (brain.views, brain.answers) do not
ask. Out of its reach: GitHub's button, a tool that is not ``gh``, a ``gh`` alias, two calls at the same moment.

A session's merge is **written plainly** while some repo asks, in whatever repo it merges (:func:`call_refusal`): bare
or quoted words with nothing to expand, the repo named. The guard reads one form and refuses the others, rather than
chase each way a shell has to spell a merge: a merge it misread would be taken for another repo's.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Callable

from . import config, paths, public
from .mergeready import GateError

KEY = "ready_required"
NOW_TIMEOUT = 10.0
SHA = re.compile(r"[0-9a-f]{40}")
SLUG = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*")
PR_URL = re.compile(r"github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/pull/(\d+)")
VARIABLE = re.compile(r"[$`%]")   # a variable or a substitution the guards' reader left in a word
PULL_MERGE = re.compile(r"(?:^|/)repos/([^/]+/[^/]+)/pulls/([^/]+)/merge/?(?:\?.*)?$")
# a path that may be a pull's /merge: a variable alone, or one for what follows /pulls/N/
BLIND_PATH = re.compile(r"(?s)^[^/]*[$`%][^/]*$|/pulls/[^/]+/[^/]*[$`%][^/]*$")
GRAPHQL = re.compile(r"(?i)\b(mergePullRequest|enablePullRequestAutoMerge|enqueuePullRequest)\s*\(")   # its call
# A gh statement in a call's masked text (_masked), and what its own text says of a merge
RUN = re.compile(r"(?i)(?<![^\s;|&(){}=`/\\])(?P<gh>gh)(?:\.exe)?(?=\s)|\bpr[ \t]+merge\b|\bapi(?=[ \t])")
NAMES = re.compile(r"(?i)merge|enqueuePullRequest")   # no merge in a call that holds neither
# gh's command in a variable, an array or a splat, its -R before it or not
HELD = re.compile(r"(?i)(?:[ \t]+(?:(?:-R|--repo)[ \t=]*[^\s=]\S*|pr))*[ \t]+[\"']?[$@`%(]")
PR_MERGE = re.compile(r"(?i)\bpr\W{1,40}merge\b")     # ... which the call fills: args=(pr merge 7), 'pr', 'merge'
MOST = 200   # gh statements read in one call; more, and it is not read as plain
ENDS = re.compile(r"[;|&\n]")
MERGES = re.compile(r"/merge(?=[\s'\"?)}`]|$)")
METHOD = re.compile(r"(?<!\S)(?:-[A-Za-z]*X|--method)[\s=]*[\"']?(?:(?i:PUT)\b|[$`%({])")   # PUT, or a variable
CLOSES = re.compile(r"[;|&\n(){}`]")
LEADS = {"then", "do", "else", "elif", "if", "while", "until", "!", "time"}   # before a command, in bash
PRINTERS = {"echo", "printf", "grep", "egrep", "fgrep", "rg", "findstr", "select-string", "sls", "write-output",
            "write-host"}
ADDERS = re.compile(r"(?i)\b(?:xargs|parallel)\b|-exec(?:dir)?\b|-ok\b")
HEREDOC = re.compile(r"<<-?[ \t]*(?:(['\"])([^'\"\n]+)\1|\\?([A-Za-z_][\w.\-]*))")
# A plain word: bare characters no shell changes, or quoted text with nothing to expand in it
WORD = r"""(?:[\w./:=+,~^-][\w./:#=@+,~^-]*|'[^']*'|"[^"$`\\]*")(?:[\w./:#=@+,~^-]|'[^']*'|"[^"$`\\]*")*"""
QUERY = ("query($owner:String!,$name:String!,$pr:Int!){repository(owner:$owner,name:$name){pullRequest(number:$pr)"
         "{headRefOid baseRefName baseRef{target{oid ... on Commit{tree{oid}}}}}}}")

# gh's options that take a value, by their long name and their letter
MERGE_VALUES = {"author-email": "A", "body": "b", "body-file": "F", "match-head-commit": "", "subject": "t",
                "repo": "R"}
API_VALUES = {"method": "X", "raw-field": "f", "field": "F", "header": "H", "input": "", "jq": "q", "template": "t",
              "preview": "p", "cache": "", "hostname": "", "repo": "R"}


class DoorError(GateError):
    """What the door cannot read: the merge is refused."""


# --- which repos ask for it ---

def required(cfg: config.Config | None = None) -> set[str]:
    """The repos (owner/name, lowercased) whose ``merge.repos`` entry sets ``ready_required``: true, or any value but
    false (brain check names a wrong type; the door stays shut meanwhile). DoorError when config.json cannot be read."""
    cfg = cfg or config.load()
    if cfg.error:
        raise DoorError(f"config.json cannot be read ({cfg.error}): which repos ask for a merge-ready is unknown")
    if cfg.file is None and not cfg.data and paths.personal_root() is not None:
        raise DoorError(f"the personal brain {paths.personal_root()} has no config.json: which repos ask for a "
                        "merge-ready is unknown")
    merge = cfg.data.get("merge") if isinstance(cfg.data.get("merge"), dict) else {}
    repos = merge.get("repos") if isinstance(merge.get("repos"), dict) else {}
    return {str(k).lower() for k, v in repos.items() if isinstance(v, dict) and v.get(KEY) not in (None, False)}


# --- the base and the head now ---

@dataclass(frozen=True)
class Now:
    """The PR as GitHub has it: its head, its base branch, that branch's commit and tree."""
    head: str
    base: str
    base_sha: str
    base_tree: str


def now_argv(slug: str, pr: int) -> list[str]:
    owner, _, name = slug.partition("/")
    return ["api", "graphql", "-f", f"query={QUERY}", "-f", f"owner={owner}", "-f", f"name={name}", "-F", f"pr={pr}"]


def read_now(text: str) -> Now:
    """The answer of :func:`now_argv`'s call; DoorError for anything but a whole one."""
    try:
        p = json.loads(text)["data"]["repository"]["pullRequest"]
        tip = p["baseRef"]["target"]
        now = Now(p["headRefOid"], p["baseRefName"], tip["oid"], tip["tree"]["oid"])
    except (ValueError, KeyError, TypeError, RecursionError):
        raise DoorError("GitHub's answer on the PR could not be read") from None
    if not all(isinstance(x, str) and SHA.fullmatch(x) for x in (now.head, now.base_sha, now.base_tree)) or \
            not isinstance(now.base, str) or not now.base:
        raise DoorError("GitHub's answer on the PR could not be read")
    return now


def pr_now(slug: str, pr: int, timeout: float = NOW_TIMEOUT) -> Now:
    """The PR and its base asked of GitHub now; DoorError when gh is missing, fails or does not answer in time."""
    exe = shutil.which("gh")
    if not exe:
        raise DoorError("gh is not on the PATH")
    try:
        r = subprocess.run([exe, *now_argv(slug, pr)], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, stdin=subprocess.DEVNULL,
                           env={**os.environ, "GH_PROMPT_DISABLED": "1"})
    except subprocess.TimeoutExpired:
        raise DoorError(f"GitHub did not answer in {timeout:.0f} s") from None
    except OSError as exc:
        raise DoorError(f"gh: {exc}") from None
    if r.returncode:
        raise DoorError(f"gh api: {(r.stderr or r.stdout).strip()[-200:] or r.returncode}")
    return read_now(r.stdout)


# --- the stamp ---

def proofs(rec: object) -> list[dict]:
    """The proofs of the merged tree a merge-ready stamp holds, those of a shape this engine knows."""
    rows = rec.get("tested") if isinstance(rec, dict) else None
    return [p for p in rows if isinstance(p, dict) and _whole(p)] if isinstance(rows, list) else []


def _whole(p: dict) -> bool:
    key = "onto_tree" if p.get("how") == "together" else "onto"
    return p.get("how") in ("head", "tests", "together") and isinstance(p.get(key), str) and \
        bool(SHA.fullmatch(p[key]))


def holds(p: dict, base_sha: str, base_tree: str) -> bool:
    """Whether the proof ``p`` is of a merge onto the base at this commit (``together``: of this tree, whatever
    merge method made its commit)."""
    return bool(base_tree) and p["onto_tree"] == base_tree if p["how"] == "together" else \
        bool(base_sha) and p["onto"] == base_sha


def read_stamp(slug: str, head: str) -> dict | None:
    """The merge-ready stamp of ``head`` as written; None when there is none. DoorError when it cannot be read."""
    from . import mergeready
    if not SLUG.fullmatch(slug) or not SHA.fullmatch(head):
        raise DoorError(f"{slug or '?'} at {head or '?'} names no stamp")
    try:
        rec = json.loads(mergeready.stamp_path(slug, head).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError) as exc:
        raise DoorError(f"its merge-ready stamp cannot be read ({type(exc).__name__})") from None
    if not isinstance(rec, dict):
        raise DoorError("its merge-ready stamp cannot be read (not an object)")
    return rec


def _stamp_refusal(rec: dict | None, slug: str, pr: int, head: str) -> str:
    from . import mergeready
    if rec is None:
        return f"no green brain merge-ready of the head {head[:8]}"
    v = rec.get("v")
    if not isinstance(v, int) or isinstance(v, bool) or v < mergeready.STAMP_V:
        return f"the merge-ready stamp of {head[:8]} is of an older brain (it says nothing of the merged tree)"
    if v > mergeready.STAMP_V:
        return (f"the merge-ready stamp of {head[:8]} is of a newer brain (v {v}, this engine knows "
                f"{mergeready.STAMP_V})")
    if str(rec.get("repo") or "").lower() != slug.lower() or rec.get("pr") != pr or rec.get("head") != head:
        return f"the merge-ready stamp of {head[:8]} is of another PR ({rec.get('repo')}#{rec.get('pr')})"
    return ""


def merge_refusal(slug: str, pr: int, head: str, now: Callable[[str, int], Now] = pr_now) -> str:
    """Why PR ``pr`` of ``slug`` does not merge at ``head`` now, '' when it does (module docstring). Never raises: what
    cannot be read refuses."""
    try:
        rec = read_stamp(slug, head)
        why = _stamp_refusal(rec, slug, pr, head)
        if why:
            return why
        at = now(slug, pr)
        if at.head != head:
            return f"the PR's head is {at.head[:8]}, not {head[:8]}: gate the new one"
        if at.base != rec.get("base"):
            return f"the PR merges into {at.base}, its merge-ready was for {rec.get('base')}"
        if not any(holds(p, at.base_sha, at.base_tree) for p in proofs(rec)):
            return (f"its merged tree was not tested on {at.base} as it is now ({at.base_sha[:8]}; the stamp's base is "
                    f"{str(rec.get('base_sha') or '?')[:8]})")
        return ""
    except DoorError as exc:
        return str(exc)
    except Exception as exc:  # noqa: BLE001 - a surprise is no green answer
        return f"its merge-ready could not be judged ({type(exc).__name__})"


def own_refusal(slug: str, pr: int, head: str, ask: Callable[[list[str]], tuple[bool, str, str]]) -> str:
    """:func:`merge_refusal` for a merge the engine makes itself (brain ship, the night queue), '' in a repo that does
    not ask for the door. ``ask`` runs gh with the arguments given, through the caller's own runner: (it answered,
    its output, why not)."""
    try:
        if slug.lower() not in required():
            return ""
    except DoorError as exc:
        return str(exc)

    def now(repo: str, n: int) -> Now:
        ok, out, why = ask(now_argv(repo, n))
        if not ok:
            raise DoorError(f"gh api: {why}")
        return read_now(out)
    return merge_refusal(slug, pr, head, now)


# --- what a call merges ---

def _masked(command: str, powershell: bool) -> str:
    """``command``, as long as it is, with what is no bare word of a command blanked: quoted text (\x01), a comment, a
    heredoc's body, a line continuation and a descriptor copy (2>&1) (spaces)."""
    from .guards import _subst_end
    out = list(command)
    i, n, tags = 0, len(command), []

    def blank(a: int, b: int, by: str = " ") -> int:
        out[a:b] = by * (b - a)
        return b
    while i < n:
        c = command[i]
        here = re.compile(r"@(['\"])\r?\n.*?(?:\n\1@|$)", re.S).match(command, i) if powershell and c == "@" else None
        note = re.compile(r"<#.*?(?:#>|$)", re.S).match(command, i) if powershell and c == "<" else None
        copy = re.compile(r"[\d*]?>&[\d-]?|&>>?").match(command, i)
        tag = HEREDOC.match(command, i) if not powershell and c == "<" else None
        if here or note or copy:
            i = blank(i, (here or note or copy).end(), "\x01" if here else " ")
        elif not powershell and command.startswith("<<<", i):
            i += 3
        elif tag:
            tags.append(tag[2] or tag[3])
            i = blank(i, tag.end())
        elif c in "'\"":
            j = i + 1
            slash = c == '"' or (not powershell and command[i - 1:i] == "$")   # bash's $'it\'s' too
            while j < n and command[j] != c:
                if c == '"' and not powershell and command.startswith("$(", j):   # its own quotes, heredocs included
                    try:
                        k = _subst_end(command, j)
                    except RecursionError:   # nested by the hundred: the guards' reader raises, so refuses
                        k = -1
                    j = k + 1 if k > 0 else n
                else:
                    j += 2 if slash and command[j] == ("`" if powershell else "\\") else 1
            i = blank(i, min(j + 1, n), "\x01")
        elif c == ("`" if powershell else "\\") and i + 1 < n:
            end = i + (3 if command.startswith("\r\n", i + 1) else 2)
            i = blank(i, end, " " if command[i + 1] in "\r\n" else "\x01")
        elif c == "#" and (i == 0 or command[i - 1] in " \t\r\n;|&("):
            j = command.find("\n", i)
            i = blank(i, n if j < 0 else j)
        elif c == "\n" and tags:
            i += 1
            for t in tags:
                m = re.compile(r"^[ \t]*" + re.escape(t) + r"[ \t]*\r?$", re.M).search(command, i)
                i = blank(i, m.end() if m else n)
            tags = []
        else:
            i += 1
    return "".join(out)


def _statements(command: str, powershell: bool) -> list[tuple[str, list[str] | None]]:
    """(its text, its words after ``gh``) of each statement of the call that names a merge, read in the call's own text.
    The words are None unless it is written plainly: gh by its name, bare or quoted words, nothing the shell would
    change (a variable, a substitution, an argument in brackets), no argument added by another program (xargs, find
    -exec). Whatever else says « pr merge » in bare words, its program in a variable or an alias, is not plain either,
    but the arguments of a program that prints or searches."""
    if not NAMES.search(command) or "gh" not in command.lower():
        return []
    masked = _masked(command, powershell)
    blank = r"(?:[ \t\r]|`\r?\n)" if powershell else r"(?:[ \t\r]|\\\r?\n)"
    redirect = re.compile(rf"{blank}*(?:[\d*]?>&[\d-]?|(?:[\d*]?>{{1,2}}|&>{{1,2}}|<){blank}*"
                          rf"(?:\$null\b|{WORD}))", re.I)
    word, blanks = re.compile(rf"{blank}+({WORD})"), re.compile(rf"{blank}*")
    held = PR_MERGE.search(command)
    out, opened, at, read = [], False, 0, 0
    for count, m in enumerate(RUN.finditer(masked)):
        if count == MOST:
            return [(command, None)]
        opened ^= not powershell and masked.count("`", at, m.start()) % 2 == 1   # inside bash's ` ... `, which ends it
        at = m.start()
        if at < read:   # a word of the statement before it
            continue
        end = next((k.start() for k in [ENDS.search(masked, m.end())] if k), len(command))
        before = masked[max(masked.rfind(c, 0, at) for c in ";|&\n({`") + 1:at]
        program = next((w.lower() for w in before.split() if w.lower() not in LEADS), "")
        if program in PRINTERS:   # its arguments, to the bracket that closes it: if (sls x) { gh pr merge 7 } goes on
            read = next((k.start() for k in [CLOSES.search(masked, at)] if k), end)
            continue
        bare, text = masked[at:end], command[at:end]
        api = re.search(r"(?i)\bapi(?=\s)", bare) and \
            (GRAPHQL.search(text) or (MERGES.search(text) and METHOD.search(text)))
        if not (api or re.search(r"(?i)\bpr\s+merge\b", bare) or (m["gh"] and held and HELD.match(command, m.end()))):
            continue
        words, i = [], m.end()
        while m["gh"] and (hit := redirect.match(command, i) or word.match(command, i)):
            if hit.re is word:
                words.append(re.sub(r"'([^']*)'|\"([^\"]*)\"", lambda q: q[1] or q[2] or "", hit[1]))
            i = hit.end()
        read, rest = max(i, end) if not m["gh"] else i, blanks.match(command, i).end()
        plain = m["gh"] and not ADDERS.search(before) and (
            rest == len(command) or command[rest] in ";|&)}\n" or (command[rest] == "#" and rest > i)
            or (command[rest] == "`" and opened))
        out.append((text, words if plain else None))
    return out


def _options(args: list[str], values: dict[str, str]) -> tuple[list[str], dict[str, list[str]]]:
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


def _on(opts: dict[str, list[str]], *names: str) -> bool:
    """Whether a boolean option is on: its last value (``--auto=false`` turns it off)."""
    return any(opts[n][-1].lower() not in ("false", "0", "f") for n in names if opts.get(n))


def merges(args: list[str]) -> str:
    """What merges a pull request, now or later, in a gh command's arguments, '' when nothing does: ``gh pr merge``, a
    ``gh api`` PUT on a pull's ``/merge``, a graphql mutation. What may be one counts as one: a method, or a whole path,
    held by a variable."""
    pos, opts = _options(args, MERGE_VALUES)
    if pos[:2] == ["pr", "merge"]:
        return "" if _on(opts, "help", "h") else "gh pr merge"
    pos, opts = _options(args, API_VALUES)
    if pos[:1] != ["api"] or _on(opts, "help", "h"):
        return ""
    if pos[1:2] == ["graphql"]:
        return next((f"gh api graphql {m[1]}" for a in args for m in [GRAPHQL.search(a)] if m), "")
    method = (opts.get("method") or [""])[-1].strip()
    put = method.upper() == "PUT" or bool(VARIABLE.search(method))
    return "gh api PUT .../pulls/N/merge" if put and any(
        PULL_MERGE.search(p) or BLIND_PATH.search(p) for p in pos[1:]) else ""


def names_merge(command: str, powershell: bool, runs: list[list[str]]) -> bool:
    """Whether the call merges a pull request by gh, or may: a statement of its text says so, or one of ``runs`` (the
    arguments of each gh it runs, as brain.guards reads them: nested shells, wrappers, quoted names too)."""
    return bool(_statements(command, powershell)) or any(merges(r) for r in runs)


@dataclass(frozen=True)
class Merge:
    """A merge written plainly: ``what`` names its command; ``slug`` its repo ('' when it names none), ``pr`` its number
    (0: none), ``head`` the sha it pins."""
    what: str
    slug: str = ""
    pr: int = 0
    head: str = ""
    auto: bool = False


def _named(text: str) -> str:
    """``owner/name`` of what ``-R`` takes ([HOST/]OWNER/REPO, or a URL), '' when it cannot be read."""
    slug = public.repo_slug(text) or "/".join(text.strip().split("/")[-2:])
    return slug if SLUG.fullmatch(slug) else ""


def asked(args: list[str]) -> Merge | None:
    """The merge the plain gh command ``args`` (its words after ``gh``) asks, None when it merges nothing
    (``--disable-auto``, ``--help``, a read)."""
    what = merges(args)
    if not what or what.startswith("gh api graphql"):
        return Merge(what) if what else None
    if what == "gh pr merge":
        pos, opts = _options(args, MERGE_VALUES)
        if _on(opts, "disable-auto"):
            return None
        sel = pos[2] if len(pos) > 2 else ""
        url = PR_URL.search(sel)   # gh takes a URL's repo over -R's
        slug, number = (url[1], url[2]) if url else (_named((opts.get("repo") or [""])[-1]), sel.lstrip("#"))
        head, auto = (opts.get("match-head-commit") or [""])[-1], _on(opts, "auto")
    else:
        pos, opts = _options(args, API_VALUES)
        path = next((m for p in pos[1:] for m in [PULL_MERGE.search(p)] if m), None)
        slug, number = (path[1], path[2]) if path else ("", "")
        slug = slug if SLUG.fullmatch(slug) else ""
        fields = [f.partition("=") for k in ("raw-field", "field") for f in opts.get(k, [])]
        head, auto = next((v for k, _, v in fields if k == "sha"), ""), False
    return Merge(what, slug, int(number) if re.fullmatch(r"[0-9]{1,9}", number) else 0, head.strip().lower(), auto)


def call_refusal(command: str, powershell: bool, runs: list[list[str]],
                 now: Callable[[str, int], Now] = pr_now) -> str:
    """Why the call is refused for the merges it holds, '' when it goes on. While some repo asks for the door, each
    merge is written plainly and names its repo (one that is not cannot be told from one of a repo that asks); one in
    a repo that asks passes the door at the head it pins, one merge of that repo per call. ``runs`` as
    :func:`names_merge` takes them: a merge they hold that no plain statement of the text shows (in quotes, in a nested
    shell, fed to one) is not plain."""
    try:
        repos = required()
    except DoorError as exc:
        return f"gh pr merge refused: {exc}; fix it (brain config --check shows what is wrong)"
    if not repos:
        return ""
    asks = f"config.json merge.repos.*.{KEY} asks a green brain merge-ready of {', '.join(sorted(repos))}"
    plain = (f"{asks}, so a merge is written plainly, in any repo: gh pr merge N -R OWNER/NAME --merge (and "
             "--match-head-commit <the full head sha> where it is asked), every word in clear: no variable, "
             "substitution, bracket, loop value or nested shell")
    found = _statements(command, powershell)
    if any(words is None for _, words in found):
        return f"gh pr merge refused: it is not written plainly; {plain}"
    if sum(1 for r in runs if merges(r)) > sum(1 for _, words in found if merges(words)):
        return f"gh pr merge refused: a merge is inside quotes or another shell; {plain}"
    seen: set[str] = set()
    for m in [m for _, words in found for m in [asked(words)] if m]:
        if not m.slug:
            return f"{m.what} refused: it does not name its repo; {plain}"
        slug = next((r for r in repos if r == m.slug.lower()), "")
        why = (f"this call merges twice in {slug}, and the first merge moves the base the second one was tested on: "
               "one merge per call, brain merge-ready again before the next") if slug in seen else \
            _asked_refusal(m, now) if slug else ""
        if why:
            return f"{m.what} refused: {why}" + (CHAIN_HINT if re.search(r"\bmerge-ready\b", command) else "")
        seen |= {slug} - {""}
    return ""


CHAIN_HINT = (" (this call runs brain merge-ready too, but the guard judges the whole call before anything in it runs: "
              "run the gate in one call and the merge in the next)")


def _asked_refusal(m: Merge, now: Callable[[str, int], Now]) -> str:
    """Why the merge ``m``, in a repo that asks, does not go on, '' when it passes the door."""
    asks = f"config.json merge.repos.{m.slug}.{KEY} asks a green brain merge-ready of the head on the base as it is now"
    form = f"gh pr merge {m.pr or 'N'} -R {m.slug} --merge --match-head-commit <the full head sha>"
    if not m.pr:
        return f"{asks}, and it does not give the PR's number: write {form}"
    if m.auto:
        return f"{asks}, and --auto merges later, on a base nobody tested: merge it once it is ready ({form})"
    if not SHA.fullmatch(m.head):
        pin = form if m.what == "gh pr merge" else "-f sha=<the full head sha>, or " + form
        return f"{asks}, and it does not pin that head: write {pin}"
    why = merge_refusal(m.slug, m.pr, m.head, now)
    return (f"{m.slug}#{m.pr}: {why}; {asks}: run brain merge-ready {m.pr} --test from a checkout of {m.slug}, then, "
            "in another call, the merge it prints") if why else ""

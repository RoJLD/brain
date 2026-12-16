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
api`` with ``PUT`` on a pull's ``/merge`` and ``gh api graphql``'s merging mutations, nested shells and wrappers
included, one merge per call (the guard judges a call before it runs, and a merge moves the base under the next);
``brain ship``'s one-by-one merges; the night queue's. The merge train proves its own merged trees, each compared
with the one it proved (brain.mergetrain); the engine's own PRs of generated views and recorded answers (brain.views,
brain.answers) do not ask. Out of its reach: GitHub's button, a tool that is not ``gh``, a ``gh`` alias, two calls at
the same moment.

:func:`merges` and :func:`asked` read one ``gh`` command into what it merges. The repo is the PR's URL's, else ``-R``'s,
else any of ``GH_REPO``'s values and the checkout's remotes; one that cannot be read is refused while some repo asks for
the door, never taken for another repo, the reason naming the form to write.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Callable

from . import config, merger, paths, public
from .mergeready import GateError

KEY = "ready_required"
NOW_TIMEOUT = 10.0
SHA = re.compile(r"[0-9a-f]{40}")
SLUG = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*")
PR_URL = re.compile(r"github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/pull/(\d+)")
GH_REPO = re.compile(r"\bGH_REPO[\"']?\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s;&|]*)")
VARIABLE = re.compile(r"[$`%]")   # a variable or a substitution the guard did not resolve, in either shell
# PowerShell's ( ... ) as an argument: the guards end the command there, so what follows it, a -R say, is not read
PAREN_ARG = re.compile(r"\)(?:\.\w+|\(\))*\s+--?\w")
PR_MERGE = re.compile(r"(?i)\bpr\s+merge\b")
MERGE_TEXT = re.compile(r"(?i)\bpr\s+merge\b|\bapi\b(?=[^;\n]*/merge\b)")
# a folder change the guards do not follow (a variable, a substitution, cd -, a wrapper's own folder option): the
# checkout gh runs in is not known
BLIND_CD = re.compile(r"(?i)(?<![\w.-])(?:(?:cd|chdir|pushd|sl|set-location|push-location)\s"
                      r"(?:[^;&|\n]*[$`%(]|\s*-(?:\s|[;&|]|$))"
                      r"|(?:env|sudo)\s(?:[^;&|\n]*\s)?(?:(?-i:-[CD])|--chdir)|start-process\s[^;&|\n]*\s-w)")
# a path that may be a pull's /merge: a variable alone, or one for what follows /pulls/N/
BLIND_PATH = re.compile(r"(?s)^[^/]*[$`%][^/]*$|/pulls/[^/]+/[^/]*[$`%][^/]*$")
GRAPHQL = re.compile(r"(?i)\b(mergePullRequest|enablePullRequestAutoMerge|enqueuePullRequest)\s*\(")   # its call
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


# --- what a gh command merges ---

@dataclass(frozen=True)
class Merge:
    """What a gh command merges: ``what`` names the command; ``slugs`` the repo (several: GH_REPO's values and the
    checkout's remotes, one of which gh takes), empty when it cannot be read, ``unread`` saying why; ``blind``: the PR
    is given by what may as well be another repo's URL (a variable, xargs' input)."""
    what: str
    slugs: tuple[str, ...] = ()
    pr: int = 0
    head: str = ""
    auto: bool = False
    unread: str = ""
    blind: bool = False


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


def merges(args: list[str], wide: bool = False) -> str:
    """What merges a pull request in a gh command's arguments, '' when nothing does: ``gh pr merge``, a ``gh api`` PUT
    on a pull's ``/merge``, graphql's ``mergePullRequest``. ``wide``, for a repo that asks for the door: what merges
    later (auto-merge, the merge queue) and what may merge (a method or a whole path held by a variable) too."""
    pos, opts = _options(args, MERGE_VALUES)
    if pos[:2] == ["pr", "merge"]:
        return "" if _on(opts, "help", "h") else "gh pr merge"
    pos, opts = _options(args, API_VALUES)
    if pos[:1] != ["api"] or _on(opts, "help", "h"):
        return ""
    if pos[1:2] == ["graphql"]:
        name = next((m[1] for a in args for m in [GRAPHQL.search(a)] if m), "")
        return f"gh api graphql {name}" if name and (wide or name.lower() == "mergepullrequest") else ""
    method = (opts.get("method") or [""])[-1].strip()
    put = method.upper() == "PUT" or (wide and bool(VARIABLE.search(method)))
    return "gh api PUT .../pulls/N/merge" if put and any(
        merger.MERGE_API.search(p) or (wide and BLIND_PATH.search(p)) for p in pos[1:]) else ""


def _before(command: str) -> str:
    """The call up to its last merge: what may have changed the folder that merge runs in."""
    ends = [m.start() for m in MERGE_TEXT.finditer(command)]
    return command[:ends[-1]] if ends else command


def _hides_options(command: str) -> bool:
    """Whether a PowerShell ``gh pr merge`` of the call has an argument in parentheses with an option after it, in that
    same statement."""
    for m in PR_MERGE.finditer(command):
        depth = 0
        for i in range(m.end(), len(command)):
            c = command[i]
            depth += (c == "(") - (c == ")")
            if depth < 0 or (depth == 0 and c in ";|\n}"):
                break
            if c == ")" and depth == 0 and PAREN_ARG.match(command, i):
                return True
    return False


def _named(text: str) -> str:
    """``owner/name`` of what ``-R`` or GH_REPO takes ([HOST/]OWNER/REPO, or a URL), '' when it cannot be read."""
    text = text.strip().strip("\"'")
    slug = public.repo_slug(text) or "/".join(text.split("/")[-2:])
    return slug if SLUG.fullmatch(slug) else ""


def _repo(opts: dict, command: str, remotes: Callable[[], list[str]]) -> tuple[tuple[str, ...], str]:
    """(the repos gh may act on, why they cannot be read). ``-R`` alone decides when it is given. Else every GH_REPO of
    the call and of the environment, and the checkout's remotes, all of them: which one this very command takes is not
    told apart, and one that asks is enough."""
    if opts.get("repo"):
        slug = _named(opts["repo"][-1])
        return ((slug,), "") if slug else ((), f"the repo {opts['repo'][-1]!r} is not written out")
    env = [x for x in (os.environ.get("GH_REPO", ""), *GH_REPO.findall(command)) if x.strip("\"' ")]
    named = [_named(x) for x in env]
    if not all(named):
        return (), f"the repo {env[named.index('')]!r} is not written out"
    if BLIND_CD.search(_before(command)):
        return (), "the folder it runs in cannot be followed"
    here = remotes()
    if not here and not named:
        return (), "the repo of the folder it runs in cannot be read"
    return tuple(dict.fromkeys([*named, *here])), ""


def asked(what: str, args: list[str], command: str, remotes: Callable[[], list[str]],
          powershell: bool = False) -> Merge | None:
    """The merge the gh command ``args`` (its words after ``gh``) asks, ``what`` being :func:`merges`' name of it; None
    when it merges nothing (``--disable-auto``). ``remotes``: the slugs of the checkout's remotes, none when they cannot
    be read."""
    if what.startswith("gh api graphql"):
        return Merge(what, unread="a graphql merge names its PR by a node id")
    if what == "gh pr merge":
        pos, opts = _options(args, MERGE_VALUES)
        if _on(opts, "disable-auto"):
            return None
        sel = pos[2] if len(pos) > 2 else ""
        url = PR_URL.search(sel)
        slugs, unread = ((url[1],), "") if url else _repo(opts, command, remotes)
        if powershell and not url and "repo" not in opts and _hides_options(command):
            slugs, unread = (), "an argument in parentheses hides what follows it"
        number = url[2] if url else sel.lstrip("#")
        head, auto = (opts.get("match-head-commit") or [""])[-1], _on(opts, "auto")
        blind = not url and (sel == "." or bool(VARIABLE.search(sel)) or "{" in sel)   # ".": what xargs adds
    else:
        pos, opts = _options(args, API_VALUES)
        path = next((m for p in pos[1:] for m in [merger.MERGE_API.search(p)] if m), None)
        if path is None or VARIABLE.search(path[1]):
            return Merge(what, unread="its path is not written out")
        # not a repo's name: gh's {owner}/{repo}, the checkout's
        slugs, unread = ((path[1],), "") if SLUG.fullmatch(path[1]) else _repo({}, command, remotes)
        fields = [f.partition("=") for k in ("raw-field", "field") for f in opts.get(k, [])]
        number, head = path[2], next((v for k, _, v in fields if k == "sha"), "")
        auto = blind = False
    return Merge(what, slugs, int(number) if re.fullmatch(r"[0-9]{1,9}", number) else 0,
                 head.strip().lower(), auto, unread, blind)


def asking(m: Merge, repos: set[str], command: str = "") -> str:
    """The repo of ``repos`` (lowercased) the merge ``m`` is in, '' when it is in none of them: one of its slugs, or,
    the PR given blind, one the call names as a repo (a GitHub URL, a ``-R``), whose PR's URL may be what is given."""
    slug = next((s for s in m.slugs if s.lower() in repos), "")
    return slug or (next((r for r in sorted(repos) if re.search(
        rf"(?i)(?:github\.com[/:]|-R[\s=]*|--repo[\s=]+)[\"']?{re.escape(r)}(?![\w.-])", command)), "")
        if m.blind else "")


def command_refusal(m: Merge, repos: set[str], now: Callable[[str, int], Now] = pr_now, command: str = "") -> str:
    """Why the merge ``m`` of the call ``command`` is refused, '' when it goes on: another repo than ``repos``
    (lowercased), or one of them that passes the door at the head the command pins."""
    slug = asking(m, repos, command)
    if not slug and not m.unread:
        return ""
    asks = (f"config.json merge.repos.{slug or '<owner/name>'}.{KEY} asks a green brain merge-ready of the head on "
            "the base as it is now")
    n = str(m.pr) if m.pr else "N"
    form = f"gh pr merge {n} -R {slug or 'OWNER/NAME'} --merge --match-head-commit <the full head sha>"
    if m.unread:
        return (f"{m.what} refused: {m.unread}, so the guard cannot tell which repo it merges in, and {asks}: write "
                f"{form} (in a repo that does not ask, -R OWNER/NAME is enough)")
    if not m.pr:
        return f"{m.what} refused: {asks}, and the PR's number cannot be read: write {form}"
    if m.auto:
        return (f"{m.what} refused: {asks}, and --auto merges later, on a base nobody tested: merge it once it is "
                f"ready ({form})")
    if len({s.lower() for s in m.slugs}) > 1:
        return f"{m.what} refused: it may merge in {' or '.join(m.slugs)}, and {asks}: name the repo, {form}"
    if not SHA.fullmatch(m.head):
        pin = form if m.what == "gh pr merge" else "-f sha=<the full head sha>, or " + form
        return f"{m.what} refused: {asks}, and the command does not pin that head: write {pin}"
    why = merge_refusal(slug, m.pr, m.head, now)
    return (f"{m.what} refused: {slug}#{m.pr}: {why}; {asks}: run brain merge-ready {m.pr} --test from a checkout of "
            f"{slug}, then, in another call, the merge it prints") if why else ""


def remotes_of(text: str) -> list[str]:
    """``owner/name`` of each of ``git remote -v``'s lines, as their URLs end, whatever the host: an ssh host alias is
    GitHub's too, and gh resolves it."""
    tails = (re.split(r"[/:\\]", (line.split() + ["", ""])[1].rstrip("/"))[-2:] for line in text.splitlines())
    return [s for t in tails if SLUG.fullmatch(s := "/".join(t).removesuffix(".git"))]


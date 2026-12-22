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
  the last of a set tested as one, and it holds once the base's tree is ``onto_tree``, the set's before it merged, and
  the head still leaves the base at ``merge_base``, asked of GitHub then (:func:`fork_now`): a merge is made of three
  trees, and a PR stacked on one that was squashed or rebased leaves the base further back than the set's did).

Who passes by it: ``brain ship``'s one-by-one merges and the night queue's (:func:`own_refusal`). The merge train
proves its own merged trees, each compared with the one it proved (brain.mergetrain); the engine's own PRs of generated
views and recorded answers (brain.views, brain.answers) do not ask. Their gh calls leave brain's own process, through
its runner: no session's shell call is one of them.

A session never merges a pull request of a repo that asks (the owner's choice of 2026-12-22, « Fusions par brain ship
seul »): the guard ``merges:ready`` (brain.guards.check_merge_ready, :func:`call_refusal`) refuses its ``gh pr merge``,
its ``gh api`` ``PUT`` on a pull's ``/merge`` and graphql's merging mutations, a green stamp or not, and names ``brain
ship <pr>``: the merge train or the merger gates it, proves its merged tree and merges it. While some repo asks, a
session's merge elsewhere is **written plainly**, its repo named, and nothing else of the call names a merge: the
guard does not read what a shell may make of a text (which program runs it), it refuses the text. What reaches GitHub
by another way than a session's call that names it (GitHub's button, a file an earlier call wrote, a tool that is not
gh) is out of its reach; a ruleset on GitHub's side would close it (docs/merge-driver.md, « The door on GitHub's
side »). The call's text is read by brain.mergewords and brain.shelltext. This module imports neither the gate nor the
public check until a merge is judged: a call in a brain where no repo asks pays for its config.json only.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import urllib.parse
from dataclasses import dataclass
from typing import Callable

from . import config, mergewords, paths

KEY = "ready_required"
NOW_TIMEOUT = 10.0
SHA = re.compile(r"[0-9a-f]{40}")
SLUG = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*/[A-Za-z0-9_-][A-Za-z0-9_.-]*")
PR_URL = re.compile(r"(?i)https?://[^/]+/([^/]+/[^/]+)/pull/(\d+)(?:[/?#].*)?$")
PULL_PATH = re.compile(r"(?i)(?:^|/)repos/([^/]+/[^/]+)/pulls/([^/]+)/merge/?(?:[?#].*)?$")
QUERY = ("query($owner:String!,$name:String!,$pr:Int!){repository(owner:$owner,name:$name){pullRequest(number:$pr)"
         "{headRefOid baseRefName baseRef{target{oid ... on Commit{tree{oid}}}}}}}")


class DoorError(Exception):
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


def fork_argv(slug: str, base: str, head: str) -> list[str]:
    """GitHub's comparison of the two commits; its second page, which lists no file and still names the merge base."""
    return ["api", f"repos/{slug}/compare/{base}...{head}?per_page=1&page=2", "--jq", ".merge_base_commit.sha"]


def read_fork(text: str) -> str:
    """The answer of :func:`fork_argv`'s call; DoorError for anything but a commit."""
    if not SHA.fullmatch(text.strip()):
        raise DoorError("GitHub's answer on where the PR leaves its base could not be read")
    return text.strip()


def pr_now(slug: str, pr: int, timeout: float = NOW_TIMEOUT) -> Now:
    """The PR and its base asked of GitHub now; DoorError when gh is missing, fails or does not answer in time."""
    return read_now(_gh(now_argv(slug, pr), timeout))


def fork_now(slug: str, base: str, head: str, timeout: float = NOW_TIMEOUT) -> str:
    """The commit where ``head`` leaves the base's commit ``base`` (their merge base), asked of GitHub now; DoorError as
    :func:`pr_now`."""
    return read_fork(_gh(fork_argv(slug, base, head), timeout))


def _gh(argv: list[str], timeout: float) -> str:
    exe = shutil.which("gh")
    if not exe:
        raise DoorError("gh is not on the PATH")
    try:
        r = subprocess.run([exe, *argv], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, stdin=subprocess.DEVNULL,
                           env={**os.environ, "GH_PROMPT_DISABLED": "1"})
    except subprocess.TimeoutExpired:
        raise DoorError(f"GitHub did not answer in {timeout:.0f} s") from None
    except OSError as exc:
        raise DoorError(f"gh: {exc}") from None
    if r.returncode:
        raise DoorError(f"gh api: {(r.stderr or r.stdout).strip()[-200:] or r.returncode}")
    return r.stdout


# --- the stamp ---

def proofs(rec: object) -> list[dict]:
    """The proofs of the merged tree a merge-ready stamp holds, those of a shape this engine knows."""
    rows = rec.get("tested") if isinstance(rec, dict) else None
    return [p for p in rows if isinstance(p, dict) and _whole(p)] if isinstance(rows, list) else []


def _whole(p: dict) -> bool:
    keys = ("onto_tree", "merge_base") if p.get("how") == "together" else ("onto",)
    return p.get("how") in ("head", "tests", "together") and all(
        isinstance(p.get(k), str) and SHA.fullmatch(p[k]) for k in keys)


def holds(p: dict, base_sha: str, base_tree: str, fork: Callable[[], str]) -> bool:
    """Whether the proof ``p`` is of the merge onto the base at this commit. A set's (``together``) was made before its
    other PRs merged, so it names no commit: it holds when the base has the tree they left and the head leaves the base
    where it did in the set (``fork``, asked last: the merge base of the base's commit and the head). Those two and the
    head make the merged tree: a merge commit of the PR before keeps both, its squash or rebase moves the second for a
    PR stacked on it."""
    if p["how"] != "together":
        return bool(base_sha) and p["onto"] == base_sha
    return bool(base_tree) and p["onto_tree"] == base_tree and p["merge_base"] == fork()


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


MOVED = "a PR it is stacked on was squashed or rebased since"


def merge_refusal(slug: str, pr: int, head: str, now: Callable[[str, int], Now] | None = None,
                  fork: Callable[[str, str, str], str] | None = None) -> str:
    """Why PR ``pr`` of ``slug`` does not merge at ``head`` now, '' when it does (module docstring). Never raises: what
    cannot be read refuses. ``now`` and ``fork`` ask GitHub (:func:`pr_now`, :func:`fork_now`)."""
    try:
        rec = read_stamp(slug, head)
        why = _stamp_refusal(rec, slug, pr, head)
        if why:
            return why
        at = (now or pr_now)(slug, pr)
        if at.head != head:
            return f"the PR's head is {at.head[:8]}, not {head[:8]}: gate the new one"
        if at.base != rec.get("base"):
            return f"the PR merges into {at.base}, its merge-ready was for {rec.get('base')}"
        forked: list[str] = []

        def forks() -> str:
            if not forked:
                forked.append((fork or fork_now)(slug, at.base_sha, head))
            return forked[0]
        if not any(holds(p, at.base_sha, at.base_tree, forks) for p in proofs(rec)):
            return (f"its merged tree was not tested on {at.base} as it is now ({at.base_sha[:8]}; the stamp's base is "
                    f"{str(rec.get('base_sha') or '?')[:8]})" + ("; the set it was tested in had it leave the base "
                    f"elsewhere: {MOVED}" if forked else ""))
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

    def answer(argv: list[str]) -> str:
        ok, out, why = ask(argv)
        if not ok:
            raise DoorError(f"gh api: {why}")
        return out
    return merge_refusal(slug, pr, head, lambda repo, n: read_now(answer(now_argv(repo, n))),
                         lambda repo, base, tip: read_fork(answer(fork_argv(repo, base, tip))))


# --- what a call merges (its text read by brain.mergewords) ---

def names_merge(command: str, powershell: bool, runs: list[list[str]]) -> bool:
    """Whether the call merges a pull request by gh, or may, or names one: a statement of its text says so, or one of
    ``runs`` (the arguments of each gh it runs, as brain.guards reads them: nested shells, wrappers, quoted names
    too), or a text of it (brain.mergewords.named)."""
    return bool(mergewords.statements(command, powershell)) or any(mergewords.merges(r) for r in runs) or \
        mergewords.named(command) or mergewords.aliases(command)


@dataclass(frozen=True)
class Merge:
    """A merge written plainly: ``what`` names its command; ``slug`` its repo ('' when it names none), ``pr`` its number
    (0: none)."""
    what: str
    slug: str = ""
    pr: int = 0


def _named(text: str) -> str:
    """``owner/name`` of what ``-R`` takes ([HOST/]OWNER/REPO, or a URL), '' when it cannot be read: gh drops a URL's
    query and fragment, which may hold another repo's name."""
    from . import public
    if re.search(r"[?#%]", text):
        return ""
    slug = public.repo_slug(text) or "/".join(text.strip().split("/")[-2:])
    slug = re.sub(r"(?i)\.git$", "", slug)   # gh trims it, as it drops a URL's port and lowers its host
    return slug if SLUG.fullmatch(slug) else ""


def asked(args: list[str]) -> Merge | None:
    """The merge the plain gh command ``args`` (its words after ``gh``) asks, None when it merges nothing
    (``--disable-auto``, ``--help``, a read)."""
    what = mergewords.merges(args)
    if not what or what.startswith("gh api graphql"):
        return Merge(what) if what else None
    if what == "gh pr merge":
        pos, opts = mergewords.options(args, mergewords.MERGE_VALUES)
        if mergewords.on(opts, "disable-auto"):
            return None
        sel = pos[2] if len(pos) > 2 else ""
        if re.match(r"(?i)https?:", sel):   # gh takes a URL's repo over -R's, whatever its host's case, its port, its %xx
            url = PR_URL.match(urllib.parse.unquote(sel))
            slug, number = (url[1], url[2]) if url and SLUG.fullmatch(url[1]) else ("", "")
        else:
            slug, number = _named((opts.get("repo") or [""])[-1]), sel.lstrip("#")
    else:
        pos, opts = mergewords.options(args, mergewords.API_VALUES)
        path = next((m for p in pos[1:] for m in [PULL_PATH.search(p)] if m), None)
        slug, number = (path[1], path[2]) if path else ("", "")
        slug = slug if SLUG.fullmatch(slug) else ""
    return Merge(what, slug, int(number) if re.fullmatch(r"[0-9]{1,9}", number) else 0)


def call_refusal(command: str, powershell: bool, runs: list[list[str]]) -> str:
    """Why a session's call is refused for the merges it holds or names, '' when it goes on (module docstring). While
    some repo asks for the door: a merge of a repo that asks is refused, the way out ``brain ship <pr>``; a merge
    elsewhere is written plainly and names its repo (one that is not cannot be told from one of a repo that asks), and
    nothing else of the call names a merge (brain.mergewords.named: whatever may run that text). ``runs`` as
    :func:`names_merge` takes them: a merge they hold that no plain statement of the text shows (in quotes, in a nested
    shell, fed to one) is not plain. Nothing is asked of GitHub: no session's merge of a repo that asks goes on."""
    try:
        repos = required()
    except DoorError as exc:
        return f"gh pr merge refused: {exc}; fix it (brain config --check shows what is wrong)"
    if not repos:
        return ""
    way = (f"config.json merge.repos.*.{KEY} asks for the door in {', '.join(sorted(repos))}: a pull request there is "
           "merged by the merge train or the merger, never by a session's call (brain ship <pr> queues it); a merge "
           "elsewhere is written plainly, its repo named: gh pr merge N -R OWNER/NAME --merge, every word in clear (no "
           "variable, substitution, bracket, loop value or nested shell, nor gh's own subcommand in one)")
    found = mergewords.statements(command, powershell)
    if any(f.words is None and not f.program for f in found):
        return f"gh pr merge refused: it is not written plainly, or it stands in a string the shell runs; {way}"
    if mergewords.aliases(command):
        return ("refused: this call makes an alias (alias, BASH_ALIASES, git's alias., Set-Alias) beside gh's name and the "
                f"word merge: the alias may make a merge of words that are none; make it in a call of its own. {way}")
    said = [m for m in (asked(list(f.words)) for f in found if f.words is not None) if m]
    for m in said:
        if m.slug and m.slug.lower() in repos:
            return (f"{m.what} refused: config.json merge.repos.{m.slug.lower()}.{KEY}: a pull request of {m.slug} is "
                    "merged by the merge train or the merger, never by a session's call. "
                    f"brain ship {m.pr or '<pr>'} (from a checkout of {m.slug}) queues it: the merger gates it, tests its "
                    "merged tree on the base as it is and merges it (brain ship --list shows the queue)")
    rest = mergewords.outside(command, found)
    texts = mergewords.named(rest) or any(   # a body, a subject: $_ may run it, with gh's name or without
        mergewords.named(w) or (re.search(r"\s", w) and mergewords.named(f"gh {w}"))
        for f in found if f.words is not None and f.words[:2] != ("api", "graphql") for w in f.words) or any(
        mergewords.named(re.sub(r"^\S+", " ", f.text, count=1))   # its redirections' files and its comment, gh's name out
        for f in found if f.words is not None)
    if any(f.words is not None for f in found) and mergewords.LAST_WORD[powershell].search(rest):
        return (f"refused: this call merges written plainly and then reads back a word of it ({'$$ or $^' if powershell else '$_'}), "
                f"which may make it another merge: run the next command in a call of its own; {way}")
    runs_it = [f.program for f in found if f.words is None and f.program]
    held = next((f.program for f in found if f.words is None and f.program and mergewords.named(f.text) and (
        f.program == "gh" or f.held)), "")   # $GH pr merge 7: what the text does not say
    if held or (runs_it and not texts):
        return (f"refused: this call may merge by gh through {held or runs_it[0]!r}, which may run the command it is "
                "given (gh's subcommand or the merge's words held by a variable, or another program before gh); "
                f"{way}")
    if texts:
        return ("refused: this call names a merge by gh in a text (a message, a body, a search, a comment, a heredoc, a "
                "read of a pull's /merge), and the guard does not read what may run that text: it refuses it. Write "
                "the text to a file with the Write tool and pass the file by its name (git commit -F, gh pr create "
                f"--body-file, grep -f). {way}")
    other = [asked(r) for r in runs if mergewords.merges(r)]   # as the guards' own reader has them
    read = {(m.slug.lower(), m.pr) for m in said}
    if len([m for m in other if m]) > len(said) or any(m and m.slug and (m.slug.lower(), m.pr) not in read for m in other):
        return f"gh pr merge refused: a merge is inside quotes or another shell; {way}"
    for m in said:
        if not m.slug:
            return f"{m.what} refused: it does not name its repo; {way}"
    return ""

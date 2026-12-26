"""The public text guard (wi-brain-owner-name-in-public, the ``public`` guard's ``message`` check of brain.guards): the
owner's name, and any other private term, never enters a public repo through a commit's message or a pull request's
text.

The ``commit`` check reads the files a commit records; its message was read later, by ``brain check --public
--history`` before the push, when a message can only change by making the branch again (the lesson
les-brain-owner-name-in-public regressed that way), and a pull request's text only at ``brain merge-ready``, once
published. This check reads both in the call that writes them:

- git: ``commit``, ``commit-tree``, ``merge``, ``tag`` and ``notes``, also run by ``rebase --exec``, in a checkout whose branch pushes to a repo of config.json's
  ``public.repos``: ``-m``, ``-F`` and ``--trailer``;
- gh, on a repo of ``public.repos``: ``pr`` create (new), edit, comment, review, merge, close, reopen and revert, ``issue`` create (new), edit,
  comment, close and reopen, ``release`` create (new) and edit, ``label`` create and edit, ``repo`` edit: the title,
  the body, the notes, the comment, the description and their files; and ``api``: those fields, ``--input``'s file and
  a GraphQL mutation. The repo is the pull request's or issue's URL when one is given (the path's, for ``api``), else
  ``-R``, else ``GH_REPO``, else the checkout's. One that cannot be known is read as any it may be, a public one.

It is the owner's to turn on: config.json's ``public.message_guard``, off by default.

Where a text comes from is brain.calltext's, a model of the call run on paper: its words, its variables, its pipes and
heredocs, its files as its earlier commands leave them. What the model does not know is read as what it may be, and the
refusal says so.

Each text passes the line checks of ``brain check --public`` (brain.public.scan_lines: the denied terms, the owner's
name among them from ``identity.owner`` by brain.denylist, e-mail addresses, home folders, secrets, and the personal
graph's ids and titles, the ``Contract:`` line of a gh text free to name its ADR's id); a text of gh is also compared
with the private repos of this machine (public.copied), as the check before the push compares it. A literal ``\\n``,
``\\t`` or ``\\r`` (PowerShell's `` `n``) is read as white space too; the command itself never is: a path in it may name a
private repo.

Not read here, and left to the checks above: a message typed in an editor, one ``-C`` or ``--fixup`` takes from another
commit, ``--fill``'s (the commits' own), ``--template`` and ``--recover``; what a program prints or writes from a source
outside the call (another ``sed`` script on a file, a script, inline code, .NET's File class), a command run from a
script, by ssh or by an alias of git's or gh's; options held in an array; a variable an earlier branch of an ``if``
set, what a loop, an ``if`` or a function prints, a function's arguments, the redirections of ``exec``, PowerShell's
loops, splatting and Set-Variable; a repo ``GIT_DIR`` names, a commit in a folder or a worktree the same call makes;
names (an author, a branch, a tag, a new label, a milestone, a release's asset); and gh's other ways to publish:
``gist``, ``project``, ``repo create``, ``workflow run``, ``variable``. The guard is for what is written without a
thought, not for a text disguised on purpose: a program's name built from variables, look-alike letters or invisible
characters pass.

Override, the owner's only: ``BRAIN_GUARD_ALLOW=public:message``.
"""

from __future__ import annotations

import functools
import os
import re
from dataclasses import replace
from pathlib import Path
from typing import NamedTuple

from . import config, guards, public
from .calltext import Call, unresolved
from .shelltext import CONTROL, MARK, UNKNOWN

CHECK = "message"
SHOWN = 3   # the findings a refusal names; it counts the rest


# --- the options that hold a text ------------------------------------------------------------------------------------

class Options(NamedTuple):
    """How a command takes its texts: the short options with a value, those whose value is only ever attached (git's
    -S and -u), and, among the options, those whose value is a text, those whose value is a file that holds one, and
    the long ones with another value, where a word matters."""
    values: str
    attached: str
    text: frozenset[str]
    file: frozenset[str]
    other: frozenset[str]


def _options(values: str, text: str, file: str = "", attached: str = "", other: str = "") -> Options:
    return Options(values, attached, *(frozenset(names.split()) for names in (text, file, other)))


GIT = {
    "commit": _options("mFCct", "-m --message --trailer", "-F --file", attached="Su"),
    "commit-tree": _options("mFp", "-m", "-F", attached="S"),
    "merge": _options("mFsX", "-m --message", "-F --file", attached="S"),
    "tag": _options("mFu", "-m --message --trailer", "-F --file", attached="n"),
    "notes": _options("mFCc", "-m --message", "-F --file"),
}
_BODY = "-F --body-file"
GH = {
    ("pr", "create"): _options("aBbFHlmprRtT", "-t --title -b --body", _BODY),
    ("pr", "edit"): _options("BbFmRt", "-t --title -b --body", _BODY),
    ("pr", "comment"): _options("bFR", "-b --body", _BODY),
    ("pr", "review"): _options("bFR", "-b --body", _BODY),
    ("pr", "merge"): _options("AbFRt", "-t --subject -b --body", _BODY),
    ("pr", "close"): _options("cR", "-c --comment"),
    ("pr", "reopen"): _options("cR", "-c --comment"),
    ("pr", "revert"): _options("bFRt", "-t --title -b --body", _BODY),   # a later gh's (2.46 has none)
    ("issue", "create"): _options("abFlmpRtT", "-t --title -b --body", _BODY),
    ("issue", "edit"): _options("bFmRt", "-t --title -b --body", _BODY),
    ("issue", "comment"): _options("bFR", "-b --body", _BODY),
    ("issue", "close"): _options("cRr", "-c --comment"),
    ("issue", "reopen"): _options("cR", "-c --comment"),
    ("release", "create"): _options("FnRt", "-t --title -n --notes", "-F --notes-file"),
    ("release", "edit"): _options("FnRt", "-t --title -n --notes", "-F --notes-file"),
    ("label", "create"): _options("cdR", "-d --description"),
    ("label", "edit"): _options("cdnR", "-d --description -n --name"),
    ("repo", "edit"): _options("dh", "-d --description -h --homepage",
                               other="--add-topic --remove-topic --default-branch --visibility"),
}
GH |= {(noun, "new"): GH[noun, "create"] for noun in ("pr", "issue", "release")}   # gh's own aliases
_EXEC = ("exec", "exe", "ex")   # git rebase's, shortened too
# gh api: its options with a value, the fields that hold a text, the repo its path names.
_API = "XfFHqtp", ("method", "raw-field", "field", "header", "input", "jq", "template", "cache", "preview", "hostname")
_API_TEXTS = {"title", "body", "description", "homepage", "message", "commit_title", "commit_message", "name", "query"}
_API_REPO = re.compile(r"(?:https://api\.github\.com)?/?repos/([^/\s]+/[^/\s?]+)")
_REPO = re.compile(r"[\w.-]+/[\w.-]+")
_URL = re.compile(r"https?://(?:www\.)?github\.com/([\w.-]+/[\w.-]+)/(?:pull|issues)/\d+")


def texts(args: list[str], how: Options) -> tuple[list[str], list[str], list[str]]:
    """(the texts, the files that hold one, the other words) that ``args`` give: ``-m x``, ``-mx``, ``-am x``,
    ``--message x``, ``--message=x`` and a long option shortened as git takes it (``--mes``); ``--`` ends the
    options."""
    out: tuple[list[str], list[str], list[str]] = ([], [], [])
    i = 0
    while i < len(args) and args[i] != "--":
        name, value = _option(args[i], how)
        if name and value is None:
            i += 1
            value = args[i] if i < len(args) else ""
        if name in how.text:
            out[0].append(value or "")
        elif name in how.file:
            out[1].append(value or "")
        elif not name and not args[i].startswith("-"):
            out[2].append(args[i])
        i += 1
    out[2].extend(args[i + 1:])
    return out


def _option(word: str, how: Options) -> tuple[str, str | None]:
    """(the option ``word`` is, the value it holds; None: the next word); ('', None) when it takes no value here. A
    long option ``how`` does not name is none: its value is then read as a word, and a command whose words name its
    repo by more than a URL (gh repo edit) names them all."""
    if word.startswith("--"):
        name, eq, value = word.partition("=")
        full = next((o for o in sorted(how.text | how.file | how.other) if o.startswith("--") and
                     (o == name or (len(name) > 2 and o.startswith(name)))), "")
        return full, value if eq else None
    if word.startswith("-"):
        for k, letter in enumerate(word[1:], 1):
            if letter in how.values:
                return f"-{letter}", word[k + 1:].removeprefix("=") or None
            if letter in how.attached:   # -Sabc: abc is the key, no cluster of options
                break
    return "", None


# --- what the call writes --------------------------------------------------------------------------------------------

class Text(NamedTuple):
    """A text a command of the call writes: the command, its folder, the repo it names ('': the checkout's), and the
    texts, a mark in the place of what cannot be known (Call.unknown)."""
    what: str
    folder: str
    slug: str
    texts: list[str]


class _Written(Call):
    """A call and the texts its git and gh commands write (``found``)."""

    def __init__(self, cwd: str, dash: bool = False):
        super().__init__(cwd, dash)
        self.found: list[Text] = []

    def _note(self, run: list[str], folder: str, stdin: str, words: list[str]) -> None:
        """Keep the texts a git or gh command writes. ``words``: the command with its wrappers (env GH_REPO=O/R gh)."""
        prog, args = guards._prog(run[0]), run[1:]
        before = words[:len(words) - len(run)]
        how, what, slug = None, "", ""
        if prog == "git" and (parts := guards.git_parts([unresolved(w) for w in run], folder)):
            folder, verb, rest = parts
            how, what, args = GIT.get(verb), f"git {verb}", run[len(run) - len(rest):]
            for option, run_by in guards._getopt(args, "x", _EXEC)[1] if verb == "rebase" else ():
                if option == "-x" or option[2:] in _EXEC:
                    self.run(run_by, False, "", folder)
        elif prog == "gh":
            verbs = guards._first(args, ("-R", "--repo", "--hostname"))[:2]
            how, what = GH.get(tuple(verbs)), f"gh {' '.join(verbs)}"
            if verbs[:1] == ["api"]:
                self._api(args, folder, stdin, before)
        if not how:
            return
        given, files, others = texts(args, how)
        if prog == "gh":
            slug = self._repo(verbs[0], args, others, before)
        given += [self._read(f, folder, stdin) for f in files]
        self.found.append(Text(what, folder, slug, given))

    def _api(self, args: list[str], folder: str, stdin: str, before: list[str]) -> None:
        """Keep the texts ``gh api`` writes in a repo: the fields of _API_TEXTS, --input's file; of GraphQL a mutation's
        only, whose repo no word names."""
        pos, opts = guards._getopt(args, *_API)
        path, graphql = "".join(pos[1:2]), pos[1:2] == ["graphql"]
        if any(o in ("-X", "--method") and v.upper() == "GET" for o, v in opts):
            return
        given = [t for o, v in opts for t in self._field(o, v, graphql, folder, stdin)]
        if graphql:
            slug = UNKNOWN if any("mutation" in t for t in given) else None
        else:
            named = _API_REPO.match(path)
            slug = named[1] if named else UNKNOWN if UNKNOWN in path else None
        if slug is not None:
            slug = self._gh_repo(before) if "{" in slug or ":" in slug else slug   # gh's {owner}/{repo}, :owner/:repo
            self.found.append(Text("gh api", folder, slug, given))

    def _field(self, option: str, value: str, every: bool, folder: str, stdin: str) -> list[str]:
        """The text an option of gh api gives, [] for none: a field's of _API_TEXTS, or of ``every`` name, --input's."""
        if option == "--input":
            return [self._read(value, folder, stdin)]
        key, _, text = value.partition("=")
        if "[" in key:   # comments[][body] holds a text, author[name] a name
            last = (re.findall(r"\w+", key) or [""])[-1]
            key = "" if last == "name" else last
        if option not in ("-f", "--raw-field", "-F", "--field") or not (every or key in _API_TEXTS):
            return []
        if option in ("-F", "--field") and text.startswith("@"):   # -F body=@file, @- for stdin
            return [self._read(text[1:], folder, stdin)]
        return [text]

    def _prints(self, run: list[str], folder: str, stdin: str) -> str:
        """As Call, and the checkout's repo for ``gh repo view --json nameWithOwner -q ...``."""
        if guards._prog(run[0]) == "gh" and run[1:3] == ["repo", "view"] and run[3:4] == ["--json"] and \
                run[4:5] == ["nameWithOwner"] and len(run) == 7:
            return _slug(folder) + "\n"
        return super()._prints(run, folder, stdin)

    def _repo(self, noun: str, args: list[str], others: list[str], before: list[str]) -> str:
        """The repo a gh command names: its pull request's or issue's URL, gh repo edit's word, -R, GH_REPO; '' for the
        checkout's, a mark in it when it cannot be known."""
        url = next((m for w in others if (m := _URL.match(w))), None)
        if url and noun in ("pr", "issue"):
            return url[1]
        named = next((w for w in others if _REPO.fullmatch(w) or public.repo_slug(w)), "") if noun == "repo" else \
            guards._new_value(args, ("-R", "--repo"))
        slug = (named or self._gh_repo(before)).removeprefix("=")
        return slug if UNKNOWN in slug else public.repo_slug(slug) or slug

    def _gh_repo(self, before: list[str]) -> str:
        """GH_REPO as gh sees it: before the command (``before``: its wrappers' words), exported by the call, or the
        environment's."""
        wrapped = next((w[8:] for w in before if w.startswith("GH_REPO=")), "") or self.prefix.get("GH_REPO")
        name, env = "gh_repo" if self.ps else "GH_REPO", os.environ.get("GH_REPO")
        if f"export {name}" in self.env or (env is not None and not self.ps):
            env = self.env.get(name, env)
        return wrapped or env or ""


# --- the check -------------------------------------------------------------------------------------------------------

_LITERAL_SPACE = re.compile(r"\\[ntr]|`[ntr]")
# The line checks take a time that grows with the square of a word's length: a longer one is read in parts, each with
# the end of the one before, so that a term is whole in one of them.
_LONG_WORD = re.compile(r"\S{500}(?=\S)")


def _findings(text: str, rules, gh: bool = False) -> list[str]:
    """The findings of a text, also read with its literal \\n, \\t, \\r (`n, `t, `r) as white space: a term glued to one
    (\\nName) is the term. ``gh``: a pull request's text, whose ``Contract:`` line may name its ADR's id
    (public.scan_pr)."""
    text = _LONG_WORD.sub(lambda m: f"{m[0]} {m[0][-60:]}", MARK.sub(" ", text))
    if gh:
        lines = _LITERAL_SPACE.sub(lambda m: "\n" if m[0][1] == "n" else " ", text)
        found = public.scan_pr("<text>", enumerate(lines.splitlines(), 1), rules)
        plain = replace(rules, graph=None, drafts=None)
        return [f.text() for f in found + (public.scan_lines("<text>", enumerate(text.splitlines(), 1), plain)
                                           if lines != text else [])]
    spaced = _LITERAL_SPACE.sub(" ", text)
    return [f.text() for t in dict.fromkeys((text, spaced))
            for f in public.scan_lines("<text>", enumerate(t.splitlines(), 1), rules)]


def _copied(texts: tuple[str, ...], rules, cfg, slug: str, folder: str) -> list[str]:
    """The passages of a private repo of this machine that ``texts``, a pull request's, hold (public.copied): refused
    before they are sent, a pull request being public, its history of edits too, once it is."""
    from . import privatecopy, publishednames
    top = Path(folder) if folder and _slug(folder) == slug else dict(publishednames.checkouts(cfg)).get(slug)
    passages = [privatecopy.Passage("<text>", tuple(enumerate(MARK.sub(" ", t).splitlines(), 1))) for t in texts]
    return [f.text() for f in public.copied(passages, rules, cfg, slug, top, "origin")[0]]


def _slug(folder: str) -> str:
    try:
        return guards.push_slug(folder)
    except ValueError:   # a folder no system call takes
        return ""


def _public(call: _Written, text: Text, cfg, pushed) -> list[str]:
    """The public repos ``text`` goes to; for a repo that cannot be known, those among the ones it may be (a loop's
    words), else each of config.json's."""
    if UNKNOWN not in text.slug:
        slug = text.slug or pushed(text.folder)
        return [slug] if public.is_public(slug, cfg) else []
    words = [w for t in call.maybe(text.slug) for w in t.split()]
    found = [w for w in dict.fromkeys(words) if public.is_public(w, cfg)]
    return found or ([] if words and all(map(_REPO.fullmatch, words)) else public.public_repos(cfg))


def _refusal(call: _Written, text: Text, slug: str, scan) -> str | None:
    """The refusal of ``text`` for the public repo ``slug``, or None. ``scan``: (the texts, whether gh's, the slug) ->
    their findings."""
    gh = text.what.startswith("gh ")
    found, where, also = scan(tuple(text.texts), gh, slug), "its text holds", ""
    if not found:
        found = scan(tuple(dict.fromkeys(s for t in text.texts for s in call.maybe(t))), gh, slug)
        where = ("where its text comes from cannot be read, it may be a heredoc of the call or another text the call "
                 "gives a program, and one holds")
        also = ". If a command of this call takes it out, run that command first, in a call of its own"
    if not found:
        return None
    if UNKNOWN in text.slug:
        where = f"the repo it goes to cannot be read and may be a public one; {where}"
    more = f" and {len(found) - SHOWN} more" if len(found) > SHOWN else ""
    return (f"{text.what} refused: {where} what {slug}, a public repo (config.json public.repos), must not: "
            f"{'; '.join(list(found)[:SHOWN])}{more}. Reword it (« the owner », an invented name) before it is written: "
            f"a commit's message changes only by making the commit again{also}")


def check(cmds, powershell: bool = False, command: str = "", cfg=None, cwd: str = "") -> str | None:
    """The refusal of a call that writes a private term in a public repo's commit message or pull request text, or
    None. ``cwd``: the folder the call starts in, else its first command's (``cmds``, guards.calls)."""
    cfg = cfg if cfg is not None else config.load()
    if not config.message_guard(cfg) or not public.public_repos(cfg):
        return None
    calls, folder = [], cwd or (cmds[0][1] if cmds else os.getcwd())
    for dash in (False, True):   # an apostrophe in "${N:-it's}": bash pairs it, dash does not, and sh may be either
        if not dash or calls[0].forked:
            calls.append(_Written(folder, dash))
            calls[-1].run(CONTROL.sub("", command.encode("utf-8", "replace").decode("utf-8")), powershell)
    pushed, rules_of = functools.cache(_slug), functools.cache(lambda slug: public.rules(cfg, slug))

    @functools.cache
    def drafted(slug):   # with the ADRs not merged or not pulled yet: read for a text of gh alone
        r = replace(rules_of(slug))
        public.with_drafts(r, cfg, [], True)
        return r

    @functools.cache
    def scan(texts, gh, slug):
        rules = (drafted if gh else rules_of)(slug)
        found = dict.fromkeys(f for t in texts for f in _findings(t, rules, gh))
        return found or (dict.fromkeys(_copied(texts, rules, cfg, slug, folder)) if gh and any(texts) else {})

    for call, text in ((c, t) for c in calls for t in c.found):
        for slug in _public(call, text, cfg, pushed) if any(text.texts) else ():
            if refusal := _refusal(call, text, slug, scan):
                return refusal
    return None

"""The public text guard (wi-brain-owner-name-in-public, the ``public`` guard's ``message`` check of brain.guards): the
owner's name, and any other private term, never enters a public repo through a commit's message or a pull request's
text.

The ``commit`` check reads the files a commit records; its message was read later, by ``brain check --public
--history`` before the push, when a message can only change by making the branch again (the lesson
les-brain-owner-name-in-public regressed that way), and a pull request's text only at ``brain merge-ready``, once
published. This check reads both in the call that writes them:

- git: ``commit``, ``merge``, ``tag`` and ``notes`` in a checkout whose branch pushes to a repo of config.json's
  ``public.repos``: ``-m``, ``-F`` and a commit's ``--trailer``;
- gh: ``pr`` create, edit, comment, review, merge and close, ``issue`` create, edit, comment and close, ``release``
  create and edit, on a repo of ``public.repos`` (``-R``, else the checkout's): the title, the body, the notes, the
  comment and their files.

Each text passes the line checks of ``brain check --public`` (brain.public.scan_lines: the denied terms, the owner's
name among them from ``identity.owner`` by brain.denylist, e-mail addresses, home folders, secrets, and in a git message
the personal graph's ids: a pull request's text may name them, its ``Contract:`` lines have to), the command itself
never: a path in it may name a private repo. A text read from stdin, or from a file the same call
writes, is looked for in the call's heredocs. Not read here, and left to the checks above: a message typed in an
editor, one ``-C`` or ``--fixup`` takes from another commit, ``--fill``'s (the commits' own), and ``gh api``'s fields.

Override, the owner's only: ``BRAIN_GUARD_ALLOW=public:message``.
"""

from __future__ import annotations

import re
from typing import NamedTuple

from . import config, guards, public

CHECK = "message"
SHOWN = 3   # the findings a refusal names; it counts the rest


class Options(NamedTuple):
    """How a command takes its texts: the short options with a value, and, among the options, those whose value is a
    text and those whose value is a file that holds one."""
    values: str
    text: frozenset[str]
    file: frozenset[str]


def _options(values: str, text: str, file: str = "") -> Options:
    return Options(values, frozenset(text.split()), frozenset(file.split()))


GIT = {
    "commit": _options("mFCct", "-m --message --trailer", "-F --file"),
    "merge": _options("mFsX", "-m --message", "-F --file"),
    "tag": _options("mFu", "-m --message", "-F --file"),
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
    ("issue", "create"): _options("abFlmpRtT", "-t --title -b --body", _BODY),
    ("issue", "edit"): _options("bFmRt", "-t --title -b --body", _BODY),
    ("issue", "comment"): _options("bFR", "-b --body", _BODY),
    ("issue", "close"): _options("cRr", "-c --comment"),
    ("release", "create"): _options("FnRt", "-t --title -n --notes", "-F --notes-file"),
    ("release", "edit"): _options("FnRt", "-t --title -n --notes", "-F --notes-file"),
}
_CAT = re.compile(r"\$\(\s*(?:cat\s+|<\s*)(?!<)([^\s()<>|;&]+)\s*\)")   # $(cat FILE), $(<FILE)


def texts(args: list[str], how: Options) -> tuple[list[str], list[str]]:
    """(the texts, the files that hold one) that ``args`` give: ``-m x``, ``-mx``, ``-am x``, ``--message x``,
    ``--message=x`` and a long option shortened as git takes it (``--mes``); ``--`` ends the options."""
    out: tuple[list[str], list[str]] = ([], [])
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
        i += 1
    return out


def _option(word: str, how: Options) -> tuple[str, str | None]:
    """(the option ``word`` is, the value it holds; None: the next word); ('', None) when it takes no value here. A
    long option that is not a text's is none: its value is then read as a word, which changes nothing."""
    if word.startswith("--"):
        name, eq, value = word.partition("=")
        full = next((o for o in sorted(how.text | how.file) if o.startswith("--") and
                     (o == name or (len(name) > 4 and o.startswith(name)))), "")
        return full, value if eq else None
    if word.startswith("-"):
        for k, letter in enumerate(word[1:], 1):
            if letter in how.values:
                return f"-{letter}", word[k + 1:].removeprefix("=") or None
    return "", None


def _written(cmds, powershell: bool, command: str):
    """(what, folder, repo slug, texts, files) of each command of the call, or one it runs, that writes a text."""
    for words, d, *_ in guards.actions(cmds, "ps" if powershell else "bash", command=command, here=True):
        prog = guards._prog(words[0])
        if prog == "git":
            parts = guards.git_parts(words, d)
            if parts and parts[1] in GIT:
                yield (f"git {parts[1]}", parts[0], "", *texts(parts[2], GIT[parts[1]]))
        elif prog == "gh":
            pos = guards._first(words[1:], ("-R", "--repo", "--hostname"))[:2]
            how = GH.get(tuple(pos))
            if how:
                yield (f"gh {' '.join(pos)}", d, guards._new_value(words[1:], ("-R", "--repo")) or "",
                       *texts(words[1:], how))


def _read(given: list[str], files: list[str], folder: str, command: str) -> list[str]:
    """The texts themselves: those given, with the files a ``$(cat FILE)`` in them prints, and the files' own; the
    call's heredocs when one is stdin, is not there yet or is written by the call."""
    named = files + [m.group(1).strip("'\"") for t in given for m in _CAT.finditer(t)]
    out, missing = list(given), False
    for name in named:
        text = guards._read_file(name, folder)
        out.append(text)
        missing = missing or not text or bool(re.search(r">\s*['\"]?" + re.escape(name), command))
    return out + (guards._heredocs(command) if missing else [])


def check(cmds, powershell: bool = False, command: str = "", cfg=None) -> str | None:
    """The refusal of a call that writes a private term in a public repo's commit message or pull request text, or
    None."""
    cfg = cfg if cfg is not None else config.load()
    if not public.public_repos(cfg):
        return None
    for what, folder, slug, given, files in _written(cmds, powershell, command):
        if not given and not files:
            continue
        slug = (public.repo_slug(slug) or slug) if slug else guards.push_slug(folder)   # -R O/R, or a URL
        if not public.is_public(slug, cfg):
            continue
        # a pull request's Contract: line names the private ADR it must (brain.contracts): as brain merge-ready, no graph
        # id is read in a text of gh
        rules = public.rules(cfg, slug if what.startswith("git ") else "")
        found = [f.text() for text in _read(given, files, folder, command)
                 for f in public.scan_lines("<text>", enumerate(text.splitlines(), 1), rules)]
        found = list(dict.fromkeys(found))
        if found:
            more = f" and {len(found) - SHOWN} more" if len(found) > SHOWN else ""
            return (f"{what} refused: its text holds what {slug}, a public repo (config.json public.repos), must not: "
                    f"{'; '.join(found[:SHOWN])}{more}. Reword it (« the owner », an invented name) before it is "
                    "written: a commit's message changes only by making the commit again")
    return None

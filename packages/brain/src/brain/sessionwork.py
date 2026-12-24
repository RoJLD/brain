"""What a session did with each item it names: a role per item, read from its transcript, its report and its pull
requests at zero token (wi-brain-session-item-links). Standard library only.

An item cited in a last message is not one worked on. The roles, the strongest first (:data:`ROLES`):

  delivered  a merged pull request the session opened is its: the session closed the item as done with that ``--pr``, or
             the title ends with it in parentheses (« Fix the tree (wi-x, wi-y) ») and the session neither closed it
             another way nor left it open. In doubt an item is ``acted``, never ``delivered``: an item named elsewhere in
             a title or in a text is not read, a title or a ``--pr`` held in a variable delivers nothing, nor does an item
             whose last write does not show what it left. Merged is the desktop app's word: without the app, or once it
             forgets the session, nothing is delivered but what a graph proves (:func:`with_graph`);
  acted      a ``brain item`` command that writes (add, set, close, link, unlink, alias, priority) succeeded on it. The
             proof is the line the command prints once it has written (``close: wi-x [done]; then brain sync...``) in the
             output of a command that may have written it (:func:`_may_write`), so a refused command, a ``--help``, an
             ``item show`` or a report that quotes the line never counts, and a loop or a script does. An ``item add``
             whose output kept no more than its ``milestone:`` line counts too, as does an item that a pull request's title
             of the session names and that a write left in doubt. Any other cut output, a command left to
             the background, a sub-agent's write (its own transcript) and the turns a fork copies show nothing;
  assigned   the session's brief (its first prompt) names it; once the session has claimed items (``brain claim``), those
             it claimed: a brief names others as context;
  mentioned  only cited: in the brief, the last message, the wrap-up, or a command that did not succeed.

The Stop hook's report (brain.sessions.build_report) keeps them: ``items`` stays a list of ids, the brief's first, then
the others worked on, none ever cut; the mentioned ones fill it up to :data:`ITEMS_MAX`. ``roles`` maps each id to its
role; a pull request the session opened carries the ``items`` it delivers, so that a merge that comes after the session's
end still raises them when the report is read (:func:`current`, from brain.sessions.app_work); ``work`` keeps what the
roles come from (:meth:`Work.state`: the items written with the status each was left in, claimed, closed with which pull
request, the titles), so that a later turn adds to it and infers nothing from the roles.

The transcript is read back from its end to the last report's time (:func:`lines_back`), so a turn reads what it added;
the first report of a session reads it whole, up to :data:`READ_MAX`.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import paths, shellread

ROLES = ("delivered", "acted", "assigned", "mentioned")   # the strongest first
WORKED = ROLES[:3]
ITEMS_MAX = 20   # a report's items: the mentioned ones fill it up to this many, a worked one is never cut
STEP = 256 * 1024            # the transcript's end read first, then four times more at each step back
READ_MAX = 64 * 1024 * 1024  # how far back a transcript is read
CMD_MAX = 60_000             # a command's characters read: a here-document may hold a whole file
UNSURE = "?"                 # a close whose pull request the command does not say
SHELLS = ("Bash", "PowerShell")
_ID = r"(?:wi|ms|spec)-[a-z0-9]+(?:-[a-z0-9]+)*"
# the items a pull request's title ends with: « ... (wi-x, wi-y) »
_TITLED_RE = re.compile(r"\((wi-[a-z0-9]+(?:-[a-z0-9]+)*(?:,[ ]*wi-[a-z0-9]+(?:-[a-z0-9]+)*)*)\)$")
# what `brain item` prints once it has written (brain.commands.item): the verb, the id it wrote, the status it left
# (a script may print a call's return code before its line)
_PROOF_RE = re.compile(rf"^(?:(?:\[?\d+\]?[ \t]+(?=[a-z]+: \S+ \[\w*\]; then brain sync))?(add|set|close): ({_ID}) \[(\w*)\]"
                       rf"|(?:link|unlink): ({_ID}) -|alias \w+: ({_ID}) answers to |validated: ({_ID}) )", re.M)
_QUOTED_PROOF_RE = re.compile(rf"\b(?:set|close): ({_ID}) \[\w*\]; then brain sync")   # wherever a line holds it
_CLAIM_RE = re.compile(rf"^(?:claimed|renewed)\s+[\w.-]+/({_ID})\s", re.M)   # brain claim's line
_WRITES = frozenset({"add", "set", "close", "link", "unlink", "alias", "priority"})   # brain item's verbs that write
_LEAVES = ("add", "set", "close")   # those whose line shows the status the item is left in
_ADDED_RE = re.compile(r"^milestone: ", re.M)   # item add's last line, once it has written
# what a result that says any of it holds, or a call that writes: each is found from the other
MARKS = (b"then brain sync", b"milestone: ", b"claimed  ", b"renewed  ", b'"gitOperation"', b"item set ", b"item close ", b"/pulls/")
# programs that only print, what files hold or what they are given, and the shell's own words
READERS = frozenset("""grep egrep rg cat bat head tail sed awk less more jq cut sort uniq wc ls dir find diff tr tee column
    git gh brain select-string get-content gc select-object where-object foreach-object format-table format-list out-string
    measure-object get-childitem test-path findstr type cd pushd popd set-location echo printf write-host write-output true
    false : test [ [[ sleep start-sleep set export local unset read wait exit return break continue for foreach case function
    in % ?""".split())
_RUNNERS = ("uv", "poetry", "pdm", "hatch", "rye")   # their `run` runs another program
_PULL_RE = re.compile(r"([\w.{}-]+)/pulls/(\d+)$")   # gh api repos/ada/lab/pulls/7
_CUT_RE = re.compile(r"\b(?:tail|head)\b|/dev/null|out-null|select-object|>", re.I)   # a line whose output may be cut
_ITEM_OPTIONS = ("--project", "--root", "--store")   # brain's own, before its subcommand
_PR_REF_RE = re.compile(r"([\w.-]+)?(?:/pull/|\s*#)(\d+)")
_PR_URL_RE = re.compile(r"github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")
_TS_RE = re.compile(rb'"timestamp":\s*"([^"]+)"')
_CALL_ID_RE = re.compile(rb'"(?:tool_use_)?id":\s*"([^"]+)"')   # a call's id, on its own line and its result's


def pr_key(repo: str, number) -> str:
    """``acme/brain`` and 63 -> ``brain#63``, lower case: an item's ``pr`` prop names the repo without its owner."""
    return f"{str(repo).rsplit('/', 1)[-1].lower()}#{number}"


def pr_refs(text: str) -> list[str]:
    """The pull requests a text names (``brain #63, #64``, a GitHub URL), as :func:`pr_key`."""
    out, repo = [], ""
    for named, n in _PR_REF_RE.findall(str(text or "")):
        repo = named or repo
        out += [pr_key(repo, n)] if repo else []
    return out


# --- the transcript, read back from its end ---

def _before(lines: list[bytes], since: str) -> bool:
    """The oldest dated line of ``lines`` was written before ``since``."""
    first = next((m.group(1) for raw in lines for m in [_TS_RE.search(raw)] if m), None)
    return first is not None and first.decode("ascii", "replace")[:19] < since[:19]


def lines_back(f: Path, since: str = "", most: int = READ_MAX) -> list[bytes]:
    """The transcript's last lines, oldest first: at least those written since ``since`` (an ISO time; '' for the whole
    file), at most ``most`` bytes; [] when it cannot be read."""
    n = STEP
    try:
        size = f.stat().st_size
        while True:
            n = min(n, most)
            with open(f, "rb") as fh:
                fh.seek(max(0, size - n))
                lines = fh.read(n).split(b"\n")[1 if size > n else 0:]   # the first line of a cut is partial
            if size <= n or n >= most or (since and _before(lines, since)):
                return lines
            n *= 4
    except OSError:
        return []


def record(raw: bytes) -> dict | None:
    """A transcript line parsed; None for one that is no record."""
    try:
        rec = json.loads(raw)
    except ValueError:
        return None
    return rec if isinstance(rec, dict) else None


def blocks(rec: dict) -> list[dict]:
    """The content blocks of a turn's record, [] for a plain text and for the copies a transcript keeps of what was
    sent (records of another type, undated)."""
    msg = rec.get("message") if rec.get("type") in ("user", "assistant") else None
    content = msg.get("content") if isinstance(msg, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def with_calls(lines: list[bytes], marks: tuple[bytes, ...]) -> list[dict]:
    """The records whose line holds one of ``marks``, in order, and with a call its result, with a result its call: the
    only ones parsed."""
    recs = {i: r for i, raw in enumerate(lines) if any(m in raw for m in marks) and (r := record(raw)) is not None}
    want = {str(b.get("tool_use_id") or b.get("id")).encode() for r in recs.values() for b in blocks(r)
            if b.get("type") in ("tool_result", "tool_use")}
    for i, raw in enumerate(lines):
        if i not in recs and b'"tool_' in raw and want.intersection(_CALL_ID_RE.findall(raw)):
            recs[i] = record(raw) or {}
    return [recs[i] for i in sorted(recs)]


def text_of(content) -> str:
    """A tool result's text, whichever way it is written."""
    if isinstance(content, str):
        return content
    return "\n".join(str(b.get("text") or "") for b in content if isinstance(b, dict)) \
        if isinstance(content, list) else ""


# --- what the session did ---

class Work:
    """What the session did with items, from the records fed in order after an earlier report's (``state``): each item it
    wrote with the status its last write left ('' when it said none), those it claimed, the pull requests each was closed
    with (:data:`UNSURE` when the command does not say which), the ones it opened and the items each one's title ends with;
    ``unproven``: the items a command wrote last without showing that it did, or what it left."""

    def __init__(self, state: dict | None = None) -> None:
        state = state if isinstance(state, dict) else {}
        self.wrote: dict[str, str] = {str(i): str(s) for i, s in _dict(state.get("wrote")).items() if _is_id(i)}
        self.claimed: list[str] = [i for i in _ids(state.get("claimed")) if _is_id(i)]
        self.closed: dict[str, list[str]] = {str(i): _ids(p) for i, p in _dict(state.get("closed")).items() if _is_id(i)}
        self.unproven: list[str] = [i for i in _ids(state.get("unproven")) if _is_id(i)]
        self.opened: list[str] = _ids(state.get("opened"))
        self.titles: dict[str, list[str]] = {str(k): _ids(i) for k, i in _dict(state.get("titles")).items()}
        self._calls: dict[str, tuple[str, bool]] = {}   # a shell call waiting for its result: its command, PowerShell's or not

    def state(self) -> dict:
        """What the next report goes on from: the report's ``work``, its empty parts left out. An id that looks like a
        secret is dropped: the report's values are scanned before it is written, its keys are not."""
        self.wrote = {i: s for i, s in self.wrote.items() if _is_id(i)}
        self.closed = {i: p for i, p in self.closed.items() if i in self.wrote}
        self.claimed = [i for i in self.claimed if _is_id(i)]
        kept = {k: getattr(self, k) for k in ("wrote", "claimed", "closed", "unproven", "opened", "titles")}
        return {k: v for k, v in kept.items() if v}

    def feed_lines(self, lines: list[bytes]) -> Work:
        for rec in with_calls(lines, MARKS):
            self.feed(rec)
        return self

    def feed(self, rec: dict) -> None:
        if rec.get("forkedFrom"):   # a fork's copy of its parent's turn: the parent's work
            return
        for b in blocks(rec):
            if b.get("type") == "tool_use" and b.get("name") in SHELLS:
                cmd = str((b.get("input") or {}).get("command") or "")
                self._calls[str(b.get("id"))] = (cmd[:CMD_MAX], b["name"] == "PowerShell")
            elif b.get("type") == "tool_result" and str(b.get("tool_use_id")) in self._calls:
                self._result(*self._calls.pop(str(b["tool_use_id"])), text_of(b.get("content")), rec)

    def _result(self, cmd: str, powershell: bool, text: str, rec: dict) -> None:
        lines, whole = shellread.ran(cmd, powershell)
        ran = [_program(words) for words in lines]
        if not whole or ".output" in cmd or _may_write(ran):   # a background task's output file holds the session's own command
            self._wrote(ran, text, cmd)
        self._retitled(ran)
        done = rec.get("toolUseResult")
        git = done.get("gitOperation") if isinstance(done, dict) else None
        pr = git.get("pr") if isinstance(git, dict) else None
        if isinstance(pr, dict) and pr.get("action") in ("created", "edited") and pr.get("url"):
            created = pr["action"] == "created"
            titles = [_option(args, "--title", "-t") for args in _pr_calls(ran)]
            title = titles[0] if whole and len(titles) == 1 else None   # of two, nothing says which this one's is
            named = _TITLED_RE.search((title or "").strip())
            for key in pr_refs(pr["url"]):
                self.opened += [key] if created and key not in self.opened else []
                if created or titles or not whole:   # a new title, read or not, ends the old one
                    self.titles[key] = re.split(r",[ ]*", named.group(1)) if named else []

    def _retitled(self, ran: list[tuple[str, list[str]]]) -> None:
        """A title given by ``gh api -X PATCH repos/ada/lab/pulls/7 -f title=...``, which no gitOperation says; a body in a
        file may hold one."""
        for args in (args[1:] for name, args in ran if (name == "gh" or name[:1] == "$") and args[:1] == ["api"]):
            pull = next((m for m in map(_PULL_RE.search, args) if m), None)
            title = next((w[6:] for w in args if w.startswith("title=")), None)
            if pull is None or title is None and _option(args, "--input") is None:
                continue
            named = _TITLED_RE.search((title or "").strip())
            key = pr_key(pull.group(1), pull.group(2))
            for k in [key] if "{" not in key else [k for k in self.titles if k.endswith(f"#{pull.group(2)}")]:
                self.titles[k] = re.split(r",[ ]*", named.group(1)) if named else []

    def _wrote(self, ran: list[tuple[str, list[str]]], text: str, cmd: str) -> None:
        writes = [_write(args) for name, args in ran if name == "brain" or name[:1] == "$"]
        said = [(verb, item, args) for verb, item, args in filter(None, writes) if verb in _LEAVES]
        shown: list[str] = []   # the items whose line says what a write left, one per write
        for verb, item, status, *others in _PROOF_RE.findall(text):
            for i in filter(None, (item, *others)):
                self.wrote.setdefault(i, "")
            if not item:
                continue
            shown.append(item)
            own = [args for v, i, args in said if (v, i) == (verb, item)]
            if verb != "set" or status != "done" or any("status=done" in args for args in own):
                self.wrote[item] = status   # a set that prints done may only touch an item done before
            if verb == "close":
                self.closed.pop(item, None)
                pr = _option(own[-1], "--pr") if own else UNSURE
                self.closed.update({item: _ties(pr)} if pr is not None else {})
        adds = [i for v, i, _ in said if v == "add"]
        if adds and len(_ADDED_RE.findall(text)) == len(adds):   # cut to its last line, one per add
            for i in filter(None, adds):
                self.wrote.setdefault(i, "todo")
                shown += [i] if i not in shown else []
        self._doubt(said, shown, text, cmd)
        self.claimed += [i for i in dict.fromkeys(_CLAIM_RE.findall(text)) if i not in self.claimed]

    def _doubt(self, said: list, shown: list[str], text: str, cmd: str) -> None:
        """Keep as ``unproven`` the items that a command wrote, or may have, without a line for each write: its output may
        be cut, and what it left is not known. A write through a variable may be any item the command names, and when its
        output is cut, any that a pull request of the session is tied to."""
        wrote = [i for _, i, _ in said]
        named = re.findall(rf"\b{_ID}(?![\w-])", cmd) if "" in wrote else []   # not the start of wi-x-$N
        if "" in wrote and _CUT_RE.search(cmd):
            named += [i for ids in (*self.titles.values(), self.closed) for i in ids]
        doubt = [i for i in dict.fromkeys(filter(None, [*wrote, *named, *_QUOTED_PROOF_RE.findall(text)]))
                 if shown.count(i) < max(1, wrote.count(i))]
        self.unproven = [i for i in self.unproven if i not in shown and i not in doubt] + doubt

    def delivers(self, key: str, opened: set[str]) -> list[str]:
        """The items a pull request of the session (``opened``: all it opened) delivers once merged: those it closed with
        it, and those its title ends with, unless the session closed one with another, or does not say which, or left it
        open. In doubt, none: a coordinator skips what reads delivered."""
        ids = [i for i in self.titles.get(key, []) if i not in self.closed and self.wrote.get(i, "") in ("", "done")]
        ids += [i for i, ties in self.closed.items() if self.wrote.get(i) == "done" and len(ties) == 1   # of two, one may be open
                and (ties == [key] or ties[0][:1] == "#" and [k for k in opened if k.endswith(ties[0])] == [key])]
        return [i for i in dict.fromkeys(ids) if i not in self.unproven]


def _ties(text: str) -> list[str]:
    """The pull requests a ``--pr`` names: with their repo, else by number (``#7``), else :data:`UNSURE` (``"$PR"``)."""
    return pr_refs(text) or [f"#{n}" for n in re.findall(r"#(\d+)", text)] or [UNSURE]


def _is_id(text) -> bool:
    from . import secretscan
    return isinstance(text, str) and bool(re.fullmatch(_ID, text)) and secretscan.clean_text(text)[0] == text


def _option(args: list[str], *names: str) -> str | None:
    """The value of an option among a program's arguments (``--pr X``, ``--pr=X``, ``-tX``); None when it is not there."""
    for i, w in enumerate(args):
        name, eq, value = w.partition("=")
        if name in names and (eq or i + 1 < len(args)):
            return value if eq else args[i + 1]
        if w[:2] in names and len(w) > 2:
            return w[2:]
    return None


def _program(words: list[str]) -> tuple[str, list[str]]:
    """(the program a simple command runs, its arguments), read through ``uv run`` and ``python -m brain``; ``words`` from
    :func:`brain.shellread.ran`."""
    while words and shellread.name_of(words[0]) in _RUNNERS and words[1:2] == ["run"]:
        words = shellread.runs(shellread.without(words[2:], shellread.RUN_VALUED))
    if words and (words[0][:1] == "$" or shellread.name_of(words[0]).startswith("py")):
        module = shellread.without([w for w in words[1:] if w != "-m"], ("-X", "-W"))   # python -X utf8 -m brain
        words = module if module[:1] == ["brain"] and "-m" in words[1:words.index("brain")] else words
    return (shellread.name_of(words[0]), words[1:]) if words else ("", [])


def _write(args: list[str]) -> tuple[str, str, list[str]] | None:
    """(the verb, the item, the verb's arguments) of a ``brain`` command that writes an item, '' for an item it holds in a
    variable; None for any other, for one that only says its help or writes a node of another type (a feature)."""
    while args and (args[0].startswith("-") or args[0].startswith("$")):   # brain's options, some held in a variable
        args = args[1:] if args[0][:1] == "$" else shellread.without(args, _ITEM_OPTIONS)
    if len(args) < 2 or args[0] != "item" or args[1] not in _WRITES or {"--help", "-h"} & set(args):
        return None
    rest = args[2:]
    ids = [w for i, w in enumerate(rest) if re.fullmatch(_ID, w) and (i == 0 or not rest[i - 1].startswith("--"))]
    first = rest[0] if rest and not rest[0].startswith("-") else ""
    if first and rest[:1] != ids[:1]:
        return (args[1], "", rest) if re.search(r"[$({*%]", first) else None
    return args[1], (ids or [""])[0], rest


def _pr_calls(ran: list[tuple[str, list[str]]]) -> list[list[str]]:
    """The arguments of each command that gives a pull request its title: ``gh pr create``, and ``gh pr edit`` with one."""
    calls = [shellread.without(args, ("-R", "--repo")) for name, args in ran if name == "gh" or name[:1] == "$"]
    return [args[2:] for args in calls if args[:2] == ["pr", "create"]
            or args[:2] == ["pr", "edit"] and _option(args[2:], "--title", "-t") is not None]


def _may_write(ran: list[tuple[str, list[str]]]) -> bool:
    """The command may have written an item, so that a proof line in its output is its own: any but one whose programs all
    only print, what files hold (grep, cat, git, gh) or what a brain report says (``brain sessions show --report``)."""
    return any(name and name not in READERS or name == "brain" and (_write(args) or "claim" in args[:3]) for name, args in ran)


def done_by(session: str, records: list[dict], prior: dict) -> Work:
    """The session's work: what the earlier report (``prior``) kept, then the records since: ``records`` (its
    transcript's end, already read) when they go back that far, else its transcript on this machine; ``records`` alone
    when it is not here. An earlier report that kept none is an older engine's: the transcript is read whole, once."""
    since = str(prior.get("at") or "") if isinstance(prior.get("work"), dict) else ""
    oldest = next((str(r["timestamp"]) for r in records if r.get("timestamp")), "")
    whole = bool(since and oldest) and oldest[:19] < since[:19]
    f = paths.find_transcript(session) if session and not whole else None   # a walk of every project's folder
    work = Work(prior.get("work"))
    if f is not None:
        return work.feed_lines(lines_back(f, since))
    for rec in records:
        work.feed(rec)
    return work


# --- the report's items, roles and pull requests ---

def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def roles_of(rep: dict) -> dict[str, str]:
    """A report's roles, those this engine knows; {} for a report without any, or a damaged one."""
    return {str(i): r for i, r in _dict(rep.get("roles")).items() if r in ROLES}


def _prs(rep: dict) -> list[dict]:
    prs = rep.get("prs")
    return [p for p in prs if isinstance(p, dict)] if isinstance(prs, list) else []


def _ids(value) -> list[str]:
    return [i for i in value if isinstance(i, str)] if isinstance(value, list) else []


def _key(p: dict) -> str:
    return pr_key(p.get("repo") or "", p.get("number"))


def report_prs(sr: dict, final: str) -> list[dict]:
    """The session record's PRs, then the GitHub PR links its last message (``final``) names."""
    prs = [{k: p[k] for k in ("repo", "number", "url", "state") if p.get(k)} for p in sr.get("prs") or []]
    numbers = {str(p.get("number")) for p in prs}
    for repo, num in _PR_URL_RE.findall(final):
        if num not in numbers:
            prs.append({"repo": repo, "number": int(num)})
            numbers.add(num)
    return prs


def pr_items(prs: list[dict], opened: set[str], work: Work) -> list[dict]:
    """``prs``, each one the session opened (``opened``: their keys) with the ``items`` it delivers."""
    out = []
    for p in prs:
        ids = work.delivers(_key(p), opened) if _key(p) in opened else []
        out.append({**p, "items": ids} if ids else p)
    return out


def merged(host_id: str) -> set[str]:
    """The session's pull requests that have merged, as the desktop app last saw them (:func:`pr_key`)."""
    from . import sessions
    work = sessions.app_work(host_id) if host_id else None
    return {pr_key(repo, n) for repo, n, state in (work or {}).get("prs") or [] if state == "MERGED"}


def ranked(roles: dict[str, str]) -> list[str]:
    """The ids worked on in the order they came (the brief's first: what the hand-over drafts, which show the first
    ones, name), then the mentioned ones, up to :data:`ITEMS_MAX` in all."""
    did = [i for i, r in roles.items() if r in WORKED]
    return did + [i for i in roles if i not in did][:max(0, ITEMS_MAX - len(did))]


def report_work(session: str, records: list[dict], sr: dict, final: str, assigned: list[str], cited: list[str],
                host_id: str = "") -> dict:
    """``{items, roles, prs, work}`` of a session's report, from its record (``sr``) and its last message (``final``):
    ``assigned`` the items its brief names, ``cited`` those its last message, its wrap-up and its commands name. The
    roles come from the work kept in ``work``, never from the earlier report's roles, but for a delivery the app may have
    forgotten since."""
    from . import sessions
    prior = sessions.read_report(session)
    work, before = done_by(session, records, prior), roles_of(prior)
    brief = assigned or [i for i, r in before.items() if r == "assigned"]
    given = [*(i for i in brief if i in work.claimed), *work.claimed] if work.claimed else brief
    prs = pr_items(report_prs(sr, final), {_key(p) for p in _prs(sr) if "created" in (p.get("actions") or [])}
                   | set(work.opened), work)
    roles = {i: "mentioned" for i in [*given, *work.wrote, *brief, *cited]}
    roles.update(dict.fromkeys(given, "assigned") | dict.fromkeys(work.wrote, "acted")
                 | {i: "acted" for ids in work.titles.values() for i in ids if i in work.unproven})
    carried = {(_key(p), i) for p in _prs(prior) for i in _ids(p.get("items"))}   # not one it closed with another since
    roles = _raise(roles, prs, merged(host_id) if any(p.get("items") for p in prs) else set(),
                   [i for i, r in before.items() if r == "delivered" and any((_key(p), i) in carried for p in prs
                                                                                if i in p.get("items", ()))])
    ids = ranked({i: r for i, r in roles.items() if _is_id(i)})
    return {"items": ids, "roles": {i: roles[i] for i in ids}, "prs": prs, "work": work.state()}


def _raise(roles: dict[str, str], prs: list[dict], done: set[str], also: list[str] = ()) -> dict[str, str]:
    """``roles`` with the items of the merged pull requests (``done``), and ``also``, delivered."""
    ids = [i for p in prs if _key(p) in done for i in _ids(p.get("items"))]
    return {**roles, **dict.fromkeys([*ids, *also], "delivered")}


def current(rep: dict, host_id: str = "") -> dict:
    """A report as of now: an item whose pull request has merged since is delivered. The report itself when it keeps
    no role (an older engine's), or when nothing moved."""
    roles = roles_of(rep)
    left = [p for p in _prs(rep) if any(roles.get(i) != "delivered" for i in _ids(p.get("items")))]
    now = _raise(roles, left, merged(host_id or str(rep.get("host_id") or ""))) if left else roles
    if now == roles:
        return rep
    ids = ranked({i: now.get(i, "mentioned") for i in dict.fromkeys([*_ids(rep.get("items")), *now])})
    return {**rep, "items": ids, "roles": {i: now.get(i, "mentioned") for i in ids}}


def with_graph(rep: dict, sr: dict, nodes: dict[str, dict]) -> dict:
    """A report with what a project's graph proves: an item done by a pull request (its ``pr``) that the session opened
    (its record's ``created``) is delivered, whether or not the transcript named it."""
    own = {_key(p) for p in _prs(sr) if "created" in (p.get("actions") or [])}   # all of an item's: of two, one is not enough
    done = [str(i) for i, n in nodes.items() if own and n.get("type") == "WorkItem" and n.get("status") == "done"
            and (refs := set(pr_refs((n.get("props") or {}).get("pr") or ""))) and refs <= own]
    if not done:
        return rep
    roles = roles_of(rep)
    now = {**{i: roles.get(i, "mentioned") for i in _ids(rep.get("items"))}, **dict.fromkeys(done, "delivered")}
    ids = ranked(now)
    return {**rep, "items": ids, "roles": {i: now[i] for i in ids}}


# --- in words ---

def worked(rep: dict) -> list[tuple[str, str]]:
    """(item, role) of the items a report says the session worked on, in its order."""
    roles = roles_of(rep)
    return [(i, roles[i]) for i in _ids(rep.get("items")) if roles.get(i) in WORKED]


def items_text(rep: dict, limit: int = 5) -> str:
    """A report's items on one line: the worked ones with their role (``limit`` of them, 0 for all), how many more, and
    how many are only mentioned. An older engine's report, which keeps no role, names its first items as it did."""
    ids = _ids(rep.get("items"))
    if not isinstance(rep.get("roles"), dict):
        return ("items " + ", ".join(ids[:5]) + (" …" if len(ids) > 5 else "")) if ids else ""
    did = worked(rep)
    shown = did[:limit or None]
    parts = [f"{i} {role}" for i, role in shown]
    parts += [f"{len(did) - len(shown)} more worked on"] if len(did) > len(shown) else []
    parts += [f"{len(ids) - len(did)} only mentioned"] if len(ids) > len(did) else []
    return "items " + ", ".join(parts) if parts else ""


def role_lines(rep: dict, indent: str = "    ") -> list[str]:
    """Every item a report says the session worked on, one line per role, then how many it only mentions; the older
    engine's line for a report that keeps no role."""
    if not isinstance(rep.get("roles"), dict):
        text = items_text(rep)
        return [indent + text] if text else []
    did = worked(rep)
    out = [f"{indent}items {role}: {', '.join(ids)}" for role in WORKED for ids in [[i for i, r in did if r == role]]
           if ids]
    cited = len(_ids(rep.get("items"))) - len(did)
    return out + ([f"{indent}items only mentioned: {cited} (--json names them)"] if cited else [])


# --- the family's items, and an item's sessions ---

def family(tree, key: str, seen: set[str] | None = None) -> list[dict]:
    """The items the sessions ``key`` started worked on, theirs in turn included: [{item, role, key, session}], in the
    order the sessions started."""
    from . import sessions
    seen = (seen or set()) | {key}
    out = []
    for k in tree.children.get(key, []):
        if k in seen:
            continue
        node = tree.nodes[k]
        rep = current(sessions.read_report(str(node.get("session") or "")), str(node.get("host_id") or ""))
        out += [{"item": i, "role": role, "key": k, "name": str(node.get("name") or "")
                 or sessions.short(str(node.get("host_id") or node.get("session") or k))} for i, role in worked(rep)]
        out += family(tree, k, seen)
    return out


def of_item(nid: str) -> list[dict]:
    """The sessions of this machine whose report names ``nid``, the last active first: [{session, host_id, name, at,
    role, prs}], archived ones included; the role is '' in the report of an engine that kept none."""
    from . import sessions
    out = []
    for f in paths.sessions_dir().glob("*.report.json") if paths.sessions_dir().is_dir() else ():
        try:
            if nid.encode("utf-8") not in f.read_bytes():
                continue
        except OSError:
            continue
        sid = f.name.removesuffix(".report.json")
        rep = current(sessions.read_report(sid))
        if nid in _ids(rep.get("items")):
            out.append({"session": sid, "host_id": str(rep.get("host_id") or ""), "name": str(rep.get("name") or ""),
                        "at": str(rep.get("at") or ""), "role": roles_of(rep).get(nid, ""),
                        "prs": [p for p in _prs(rep) if nid in _ids(p.get("items"))]})
    return sorted(out, key=lambda r: r["at"], reverse=True)


def item_lines(nid: str, limit: int = 8) -> list[str]:
    """The sessions that worked on an item in words, the last active first: each one's role, name, day, pull requests
    that deliver the item and the id ``brain sessions show`` takes, an archived one said; then those whose report names
    it and says no role (an older engine's), and how many only mention it."""
    from . import sessions
    found = of_item(nid)
    did = [s for s in found if s["role"] in WORKED]
    named = [s for s in found if not s["role"]]
    app = (sessions.app_index() or {}) if did or named else {}
    out = []
    for s in [*did, *named][:limit]:
        ref = sessions.short(s["host_id"] or s["session"])
        prs = ", ".join(_key(p) for p in s["prs"])
        out.append(f"{s['role'] or 'named'}: {s['name'] or ref}, {s['at'][:10]}"
                   + (", archived" if (app.get(s["host_id"]) or {}).get("archived") else "")
                   + (f"; PR {prs}" if prs else "") + f" (brain sessions show {ref})")
    out += [f"{len(did) - limit} more worked on it"] if len(did) > limit else []
    unsaid = len(named) - max(0, min(len(named), limit - len(did)))
    out += [f"{unsaid} more name it (reports that keep no role)"] if unsaid else []
    cited = len(found) - len(did) - len(named)
    return out + ([f"{cited} more only mention it"] if cited else [])


def family_of(session: str) -> list[dict]:
    """:func:`family` of a session by its transcript's id, from the app's files and the ledger."""
    from . import sessions
    tree = sessions.load(briefs=False)
    key = tree.key_of(session)
    return family(tree, key) if key else []


def by_wave(rows: list[dict], homes: dict[str, tuple]) -> list[tuple[str, list[dict]]]:
    """``rows`` (:func:`family`'s) grouped by the wave that holds each item now (brain.waves), in the waves' order,
    those of no wave last: [(« wave-s3 (0.4.0) », its rows)]; ``homes``: {item: (its project, that project's graph)}."""
    from . import waves
    graphs = {name: st for name, st in homes.values() if st is not None}
    plans = {name: waves.build(st.nodes, st.edges) for name, st in graphs.items()}   # once per project
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        name = homes[r["item"]][0]
        plan = plans.get(name)
        wid = plan.wave_of(r["item"]) if plan else None
        at = (0, name, plan.waves.index(wid) if wid in plan.waves else 0, f"{wid} ({plan.label(wid)})") if wid else \
            (1, "", 0, "no wave")
        groups.setdefault(at, []).append(r)
    return [(at[-1], groups[at]) for at in sorted(groups)]

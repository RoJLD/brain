"""The owner's queue: ``brain queue [--project P | --all] [--kind K]... [--days N] [--json]``, ``brain queue add``,
``brain queue done`` (wi-brain-human-queue; spec 2026-11-01 context engine, section 4). The owner is config.json's
``identity.owner`` (brain.config); the views name them.

One list of what waits on the owner, in three kinds:

- ``decision``: a choice. A pending DDR of kind decision, an item's open question (``props.open``), an unanswered
  question of a spec, a spec still proposed;
- ``action``: what only the owner may do, always. A pending DDR of kind action, an item whose ``owner`` prop names
  the owner, and any entry whose text falls in one of the ``OWNER_ONLY`` categories (keys, money, arming, visibility,
  accounts, scheduled tasks or services, legal reading): an item's open question that asks the owner to rotate a
  password is an action;
- ``permission``: what an agent could do but a permission stopped. A denied tool call of the last ``--days`` days in
  the transcripts, a pending DDR of kind permission, an item prop that names the owner's approval. The owner grants a
  narrow allow rule (wi-brain-permission-grants) and the task goes back to the agent, or does it once themself.

The kind is computed, never asked: a permission or a question whose text falls in an ``OWNER_ONLY`` category is an
action, never granted by an allow rule. The categories carry out the rules' "<owner> decides" lists (config.json's
``rules``, and "<owner> decides" or "<owner>'s alone" in the project's ``CLAUDE.md``; "the owner" is read too): a term
of those lists that no category names is reported as uncovered, so a new term in the rules shows until a category
detects it.

Sources, all read at zero token: ``records/ddr``; the store's nodes and edges (PyYAML); ``research_graph pending``
for the spec questions (the project's venv, skipped by ``--no-graph``); the transcripts (``~/.claude/projects``, files
changed in the window; one read before and found without a denial is not opened again while it does not change,
:func:`unmarked_file`); the ledger (``$BRAIN_HOME/ledger``): the core plugin's guard refusals are counted, not queued
(their reason tells the agent its own fix: a worktree, no attribution line, no secret), but those of the owner and
power guards are actions, with their exact command, folder and ref (``guard-...``) until ``brain queue add --guard
REF`` writes the DDR that carries them (its ``guard`` and ``command``: the cockpit's Apply); ``brain queue done``
stamps a denial or a guard refusal there (``queue-<month>.jsonl``) until it is denied again. A denial is also gone
when the same session later ran the same call without an error (the permission was granted). The owner's own refusals
("doesn't want to proceed") are their answer already: not queued.

A session's question to the owner left unanswered (wi-brain-queue-session-asks: its wrap-up's ask, an open question
tool, a closing question, with no message from the owner since; brain.asks) is a ``decision`` too (an ``action`` when
its text falls in an ``OWNER_ONLY`` category), its id ``ask-...``, read from the transcripts of the last ``--days``
days, live sessions and archived ones alike: an archived session's question is the one a queue must not lose. It is
gone once the owner answers in the session (unarchived first when archived), or with ``brain queue done ID``.

What the last ``brain launch --apply`` left of the owner's on this machine (wi-brain-launch-recipe, brain.launch.left:
the lingering session, the GitHub token, the seat...) is an ``action`` of the personal brain's own project, its id
``launch-<step>``, with the command in its ``how``: on this machine alone, gone at the next apply that finds it done.

A message addressed to the owner (wi-brain-msg-owner-queue: a ``brain.msg/v1`` line whose ``to`` holds ``owner``,
brain.msg) that no status line marks handled is a ``decision`` too (an ``action`` when its subject falls in an
``OWNER_ONLY`` category), its id ``msg-<the message's id>``, read from the inbox cache every ``brain msg`` command and
the SessionStart hook's fetch write (``<BRAIN_HOME>/stream/inbox.json``: headers only, never a body, no git): its
project is the one its ``project`` header names, else the one its brain's root is, else outside; it holds up the item
it names. It is gone once ``brain msg ack ID`` marks it handled (an answer alone leaves it, answered); ``brain queue
done`` refuses it and names that command. The cockpit's queue panel reads the same entries.

The messages sessions sent each other with no ack back (wi-brain-msg-ack-watch, brain.acks: an id past config.json
``coordination.ack_minutes``, or not delivered, in the last ``--days``) are listed under their sender's folder's
project, after the entries (``unacked``, ``ack-<id>``): no entry of the owner's, a line to read, cleared by an ack or
by ``brain queue done ack-<id>`` (until it is sent again).

Each entry says what it unblocks: the open items it is attached to (a DDR's ``links``, the items whose props name it,
the items of its specs when it names none; the item a denial's worktree is named after) and every open item or
pending milestone
downstream of them (``depends_on``, ``part_of``).

The queue is ranked by what each entry holds up (wi-brain-queue-priority, QUEUE-1 and QUEUE-2), at zero token: a score
of terms (``terms``, shown by ``brain queue --explain``): the highest priority among the items and milestones it holds
up (P0 above P1...), their count (capped: many P3s never outweigh a P1 by number), the critical path's slip per day of
waiting and the nearest milestone (from the project's last ``brain forecast --json``, its saved latest.json:
brain.forecast.waiting), a stated deadline (the DDR's ``due``, or a ``due``/``deadline`` prop of what it holds up:
it weighs above the count), the owner's effort in minutes (a quick one a little higher), its age and the blocking
flag. Then three bands: now (blocking, the critical path, a P0 or a deadline within 2 days), this week (a P1, a slip,
a deadline within the week, a milestone within 14 days), when you can. The owner's own order and band (``brain queue
order``, stamped in the ledger) win: first in their band, then the score. A denial (perm-, guard-) expires once
every session it was refused in is archived or gone in the desktop app's eyes (``session_states``).

The view names the owner by their display name (config.json ``identity.display_name``, else ``identity.owner``:
brain.config.name_of), while ``--by`` and the records keep the owner's id.

Under the entries, the lane of the priorities proposed and not validated (wi-brain-priority-proposal: an item's
``props.priority_proposed`` without ``props.priority``, or a backfill's proposal beside a priority no validation
stamps, shown ``P2->P3?``; brain.ranking.proposed_only, brain.priorities.rows): their count by level and the first
ones (by the level proposed), validated by batches with ``brain item priority``; the data's ``proposals``.

Then the gates written on the project's open nodes (``props.gate``, brain.gates) each count what they
hold, downstream included: « hardware gpu-box holds 3 milestone(s) » (wi-brain-forecast-gates).

``build`` is the data function the TUI's panel calls (wi-brain-tui-cockpit); ``collect`` builds several projects with
one transcript scan and returns the denials outside any registered project too.

``brain queue --json`` prints that data, a contract for a program that reads the owner's queue
(wi-brain-queue-json-contract): each project's document carries ``v`` (:data:`V`) and each entry its ``project``; the
keys ``schemas/queue.schema.json`` names keep their name, type and meaning under that ``v``, and a reader ignores a key
it does not know (docs/formats.md, « Out: the queue document »).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from functools import lru_cache

from . import (acks, actions, chain, config, decisions, forecast, gates, graph, guards, paths, permissions, priorities, projects,
               records, resume, secretscan, stateio, timing)

KINDS = decisions.KINDS
DAYS = 7
OPEN = {"WorkItem": {"todo", "doing", "blocked"}, "Milestone": {"pending"}, "Spec": {"proposed", "active"},
        "Idea": {"open", "active"}}
ITEM_TYPES = ("WorkItem", "Milestone")
OUTSIDE = "(other folders)"
# The queue document's v (brain queue --json, schemas/queue.schema.json; wi-brain-queue-json-contract): a program reads
# the keys the schema names and ignores the others; a rename, a removal or a change of meaning bumps it.
V = 1

# What only the owner may do: brain.permissions' never-grantable categories (keys, money, arming, visibility,
# accounts, scheduled tasks or services, legal reading), extended by the personal brain's permissions.yaml (never:).
OWNER_ONLY = permissions.NEVER
_PERMISSION_RE = re.compile(r"(?i)\bpermissions?\b|\ballow(?:ed)? rules?\b|\bapprov|\bgrant|\bgo-ahead\b|\brestart")
_PROPS = ("open", "owner", "external_blocker", "needs", "external_note")
_IDEA_PROPS = ("open",)   # an idea asks only its written question; without one it waits for the triage (brain.ideas)
_WORKTREE_RE = re.compile(r"[\\/]worktrees[\\/]([^\\/]+)")
_APPLY_RE = re.compile(r"^\s*(?:brain|(?:\.[\\/])?install\.ps1)(?:\s|$)", re.I)  # what the owner's Apply runs

# Denied tool calls, as the tool result's text says it (Claude Code 2.1.3xx, 2026-11-02).
_DENIALS = (
    ("auto-mode classifier", re.compile(r"^Permission for this action was denied by the Claude Code auto mode "
                                        r"classifier\. Reason: (.+?)(?:\. If you have|\s*$)", re.S)),
    ("safety check", re.compile(r"^Permission for this command was denied by a built-in Claude Code safety check")),
    ("permission rule", re.compile(r"^Permission to use (.{1,300}?) has been denied", re.S)),
)
# The guards whose refusals are the owner's actions, with their exact command.
GUARD_REQUESTS = ("owner", "power", "third-party")
_MARKERS = (b"Permission for this", b"Permission to use")
UNMARKED_V = 1   # the layout of the cache of the transcripts without a marker; another is read as none
_MARKER_HEAD = b"Permission "   # what every marker starts with (a test checks it): one search before theirs


class QueueError(Exception):
    pass


def _short(text, n: int = 160) -> str:
    return decisions._short(text, n)


def _cut(line: str, n: int) -> str:
    return line if len(line) <= n else line[: n - 1] + "…"


def _date_in(*texts) -> str:
    """The first YYYY-MM-DD in the texts, else ''."""
    for t in texts:
        m = re.search(r"\b20\d\d-\d\d-\d\d\b", str(t or ""))
        if m:
            return m.group(0)
    return ""


def _days(since: str, today: date) -> int | None:
    try:
        return (today - date.fromisoformat(str(since)[:10])).days
    except ValueError:
        return None


# --- the rules' "<owner> decides" lists and the categories ---

@dataclass(frozen=True)
class Owner:
    """The owner's name and the patterns that find it: "<owner> decides:" / "<owner>'s alone:" lists (or "the
    owner"), the name, and "(<owner>, 2026-10-29)", who said something rather than who waits."""
    name: str
    lists: re.Pattern
    named: re.Pattern
    attribution: re.Pattern


@lru_cache(maxsize=8)
def owner_patterns(name: str) -> Owner:
    who = rf"(?:{re.escape(name)}|the owner)"
    return Owner(name, re.compile(rf"(?i)\b(?:{who} decides|{who}'s alone)\W{{0,3}}:\s*(.*)"),
                 re.compile(rf"\b{re.escape(name)}\b"),
                 re.compile(rf"\(?\b{re.escape(name)},? 20\d\d-\d\d-\d\d\)?"))


def _owner(owner: str | None = None) -> Owner:
    return owner_patterns(owner or config.owner_of())


def guard_mark() -> str:
    """How the core plugin's guards sign a refusal (brain.guards): ``<plugin> guard:``, the plugin of config.json's
    adapters.claude."""
    return f"{config.claude(config.load())['plugin']} guard:"


def owner_only(text: str, cats=None) -> str:
    """The first never-grantable category ``text`` falls in (brain.permissions: ``OWNER_ONLY`` and permissions.yaml's
    never), else ''. ``cats``: permissions.default_categories() already read (a loop over a store's props asks it once,
    not once a prop: finding the file costs a config lookup each time)."""
    return permissions.never_category(text, cats)


def _list_terms(text: str, owner: str | None = None) -> list[str]:
    """The terms of each "<owner> decides:" / "<owner>'s alone:" list: the rest of its line and its indented
    continuation, without parentheses, split on commas, 'and' and 'or'."""
    out = []
    lines = text.splitlines()
    pats = _owner(owner)
    for i, line in enumerate(lines):
        m = pats.lists.search(line)
        if not m:
            continue
        body = [m.group(1)]
        for nxt in lines[i + 1:]:
            if not nxt.startswith("  ") or nxt.lstrip().startswith(("- ", "* ")):
                break
            body.append(nxt.strip())
        flat = re.sub(r"\([^)]*\)", "", " ".join(body)).split(". ")[0]
        out += [t.strip(" .*") for t in re.split(r",|\band\b|\bor\b", flat) if t.strip(" .*")]
    return out


def rules(project=None, owner: str | None = None) -> dict:
    """The rules' lists of what the owner decides (config.json's ``rules``, then the project's CLAUDE.md), and the
    terms no category names (``uncovered``)."""
    cfg = config.load()
    owner = owner or config.owner(cfg)
    files = config.rules_files(cfg) + ([project.root / "CLAUDE.md"] if project is not None else [])
    terms, read = [], []
    for f in files:
        try:
            text = f.read_text(encoding="utf-8")
        except OSError:
            continue
        read.append(f.as_posix())
        terms += [t for t in _list_terms(text, owner) if t not in terms]
    cats = permissions.default_categories()
    uncovered = [t for t in terms if not any(c.names and c.names.search(t) for c in cats)]
    return {"files": read, "terms": terms, "uncovered": uncovered, "categories": [c.name for c in cats]}


# --- the graph: open items and what waits on them ---

@dataclass
class Graph:
    nodes: dict = field(default_factory=dict)
    down: dict = field(default_factory=dict)  # node -> the nodes that wait on it (depends_on, part_of)
    by_spec: dict = field(default_factory=dict)  # spec -> the nodes it specifies
    text: dict = field(default_factory=dict)  # open node -> its props as text (who names a DDR id)

    def is_open(self, nid: str) -> bool:
        n = self.nodes.get(nid) or {}
        return n.get("status") in OPEN.get(n.get("type"), ())

    def mentioning(self, ref: str) -> set[str]:
        return {nid for nid, t in self.text.items() if ref in t}

    def unblocks(self, attached) -> list[str]:
        """The open items and pending milestones among ``attached`` and downstream of them."""
        own = {a for a in attached if self.is_open(a)}
        return sorted(n for n in own | chain.downstream(own, self.down, self.is_open)
                      if self.nodes[n].get("type") in ITEM_TYPES)


def load_graph(store: Path | None) -> Graph:
    g = Graph()
    if store is None or not (store / "nodes").is_dir():
        return g
    g.nodes, edges = resume.read_store(store)
    g.down = chain.dependents(edges, kinds=("depends_on",), up=("part_of",))   # a gate holds nothing up here
    for e in edges:
        if e.get("type") == "specified_by":
            g.by_spec.setdefault(str(e.get("to")), set()).add(str(e.get("from")))
    g.text = {nid: json.dumps(n.get("props") or {}, ensure_ascii=False, default=str) for nid, n in g.nodes.items()
              if g.is_open(nid)}
    return g


# --- entries ---

def _entry(kind: str, source: str, eid: str, title: str, *, since: str, today: date, g: Graph, attached=(),
           **extra) -> dict:
    unblocked = g.unblocks(attached)
    e = {"id": eid, "kind": kind, "source": source, "title": " ".join(str(title).split()), "since": since[:10],
         "age_days": _days(since, today), "blocking": False, "unblocks": len(unblocked), "unblocked": unblocked}
    e.update({k: v for k, v in extra.items() if v not in (None, "", [])})
    return e


def _ddrs(root: Path, loaded: dict | None = None) -> list[tuple[Path, dict]]:
    """``decisions.load(root)``, read once a queue run when ``loaded`` (the run's memo, by root) is given: a build
    reads its DDRs for its entries and for the guard refusals they carry, and collect once more for all its
    projects (the queue writes no DDR between)."""
    if loaded is None:
        return decisions.load(root)
    key = str(root)
    if key not in loaded:
        loaded[key] = decisions.load(root)
    return loaded[key]


def _ddr_entries(project, g: Graph, kinds, today: date, loaded: dict | None = None) -> list[dict]:
    if not (project.root / records.RECORDS_DIR / "ddr").is_dir():
        return []
    out = []
    for _, d in _ddrs(project.root, loaded):
        kind = decisions.kind_of(d)
        if d.get("status") != "pending" or kind not in kinds:
            continue
        links = d.get("links") or {}
        attached = set(links.get("items") or []) | g.mentioning(d["id"])
        for s in links.get("specs") or [] if not attached else []:
            attached |= g.by_spec.get(s, set())
        rec = (d.get("recommendation") or {}).get("option")
        how = (f"brain decision answer {d['id']} <option>" if kind == "decision" else
               f"brain queue apply {d['id']} (or the cockpit's A): shows {d['command']}, runs it once "
               f"{config.name_of()} confirms, then marks it done" if kind == "action" and d.get("command") else
               f"do it, then brain queue done {d['id']}" if kind == "action" else
               f"grant a narrow allow rule or do it once, then brain queue done {d['id']}")
        words = len(" ".join(str(x) for x in (d.get("title"), d.get("question"), d.get("context"),
                                              *(json.dumps(o, ensure_ascii=False) for o in d.get("options") or ())))
                    .split())
        minutes = d.get("minutes") or (max(1, math.ceil((words * 60 / READ_WPM + CHOOSE_S) / 60))
                                       if kind == "decision" else None)
        e = _entry(kind, "ddr", d["id"], d.get("title", ""), since=str((d.get("asked") or {}).get("at", "")),
                   today=today, g=g, attached=attached, detail=" ".join(str(d.get("question", "")).split()),
                   recommended=rec, how=how, due=str(d["due"]) if d.get("due") else None, command=d.get("command"),
                   guard=d.get("guard"), minutes=minutes)
        e["blocking"] = bool(d.get("blocking"))
        out.append(e)
    return out


def _prop_kind(prop: str, value: str, owner: Owner, cats=None) -> str:
    """The kind of an item prop that waits on the owner, '' when it does not."""
    if prop == "owner":
        return "action" if owner.named.search(value) else ""
    if owner_only(value, cats):
        return "action"
    if prop == "open":
        return "decision"
    if not owner.named.search(owner.attribution.sub("", value)):
        return ""
    return "permission" if _PERMISSION_RE.search(value) else "action"


def _prop_entries(g: Graph, kinds, today: date, owner: Owner) -> list[dict]:
    out = []
    cats = permissions.default_categories()   # read once for every prop of the store
    for nid, n in sorted(g.nodes.items()):
        if not g.is_open(nid):
            continue
        props = n.get("props") or {}
        filed = props.get("created") if n.get("type") == "Idea" else ""   # brain idea add's day
        for prop in _IDEA_PROPS if n.get("type") == "Idea" else _PROPS:
            value = " ".join(str(props.get(prop) or "").split())
            kind = _prop_kind(prop, value, owner, cats) if value else ""
            if kind not in kinds:
                continue
            text = n.get("title", "") if prop == "owner" else value
            category = owner_only(text, cats) or ("owner" if prop == "owner" else "")
            how = ("answer it; the model records it on the item (brain decision ask, or the item's props)"
                   if kind == "decision" else f"once done, the model clears it: brain item set {nid} {prop}=")
            if prop == "owner":
                how = f"do it, then the model closes it: brain item close {nid}"
            attached = [nid, *g.by_spec.get(nid, ())]  # a spec's open question waits on the items it specifies
            out.append(_entry(kind, f"prop:{prop}", f"{nid}:{prop}", text, since=_date_in(value, props.get("idea"), filed),
                              today=today, g=g, attached=attached, item=nid, category=category if kind == "action"
                              else "", how=how))
    return out


def _spec_entries(project, store: Path, g: Graph, today: date) -> tuple[list[dict], str]:
    """The unanswered spec questions and the specs still proposed, from research_graph pending."""
    data = graph.research_graph_json(project.root, store, "pending")
    if not isinstance(data, dict):
        return [], "research_graph pending did not run: spec questions not listed"
    out = []
    for s in data.get("spec_questions") or []:
        for q in s.get("questions") or []:
            out.append(_entry("decision", "spec", f"{s['id']}:{q['label']}", q.get("question", ""),
                              since=str(s.get("date") or ""), today=today, g=g, attached=g.by_spec.get(s["id"], ()),
                              detail=q.get("section"),
                              how=f"answer in the spec's decisions section ({s.get('anchor')})"))
    for s in data.get("proposed_specs") or []:
        out.append(_entry("decision", "spec", f"{s['id']}:validate", f"validate the spec: {s.get('title', '')}",
                          since=str(s.get("date") or ""), today=today, g=g, attached=g.by_spec.get(s["id"], ()),
                          how=f"validate it (props.validated) or ask for changes ({s.get('anchor')})"))
    return out, ""


# --- denied tool calls: transcripts and ledger ---

def _call_key(name: str, inp) -> str:
    inp = inp if isinstance(inp, dict) else {}
    for k in ("command", "file_path", "notebook_path", "url", "path"):
        if inp.get(k):
            return f"{name}: {inp[k]}"
    return f"{name}: {json.dumps(inp, sort_keys=True, ensure_ascii=False)}"


def _result_text(block: dict) -> str:
    t = block.get("content")
    if isinstance(t, list):
        t = "\n".join(x.get("text", "") for x in t if isinstance(x, dict))
    t = str(t or "").strip()
    for prefix in ("<tool_use_error>", "Error: "):
        if t.startswith(prefix):
            t = t[len(prefix):]
    return t


def _denial(text: str) -> tuple[str, str] | None:
    """(via, reason) when a tool result's text is a permission denial, else None."""
    for via, rx in _DENIALS:
        m = rx.search(text)
        if m:
            return via, " ".join((m.group(1) if m.groups() else via).split()).strip("[]")
    return None


def _lines_with(data: bytes, needles: tuple[bytes, ...]) -> list[bytes]:
    """The lines of ``data`` (each with its ``\\n``, as a binary file's iteration gives them) that hold one of
    ``needles`` at least, in their order, each once: found by searching the needles, not by reading every line."""
    spans = set()
    for needle in needles:
        i = data.find(needle)
        while i != -1:
            end = data.find(b"\n", i)
            end = len(data) if end == -1 else end + 1
            spans.add((data.rfind(b"\n", 0, i) + 1, end))
            i = data.find(needle, end)
    return [data[a:b] for a, b in sorted(spans)]


def unmarked_file() -> Path:
    """The cache of the transcripts read and found without a denial's marker (:func:`scan`): paths, sizes and times,
    never a text. Derived: deleting it costs one full read."""
    return paths.brain_home() / "cache" / "denials.json"


def _load_unmarked() -> dict[str, list]:
    """{a transcript: its [size, mtime_ns] when it was read and held none of :data:`_MARKERS`}; {} when the cache was
    made with other markers or cannot be read."""
    from . import sessions
    data = sessions._read_json(unmarked_file())
    same = isinstance(data, dict) and data.get("v") == UNMARKED_V and data.get("markers") == _marker_texts()
    files = data.get("files") if same else None
    return files if isinstance(files, dict) else {}


def _save_unmarked(files: dict[str, list]) -> None:
    """Written whole under a temporary name of its own, then renamed: of two queues at once, the last one's stays. One
    that cannot be written costs the next run a full read."""
    f = unmarked_file()
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        stateio.write_atomic(f, json.dumps({"v": UNMARKED_V, "markers": _marker_texts(), "files": files}), tries=3)
    except OSError:
        pass


def _marker_texts() -> list[str]:
    return [m.decode() for m in _MARKERS]


def _scan_file(f: Path, since: str, mark: str | None = None, unmarked: list[Path] | None = None) -> list[dict]:
    """The denials of one transcript at or after ``since`` (ISO), each resolved or not. A refusal of the core
    plugin's guards is not one: the ledger counts those (``mark``: :func:`guard_mark`, read once by :func:`scan` for
    all its files). A transcript that holds none of the denials' markers holds no denial: it is read once and left,
    no line parsed (most of them, and the largest); in the others, each pass takes only the lines that hold what it
    looks for (:func:`_lines_with`), the lines a reading of every line would keep. ``unmarked`` takes a file that holds
    no marker: until it changes, reading it again finds nothing."""
    mark = guard_mark() if mark is None else mark
    data = f.read_bytes()
    if _MARKER_HEAD not in data or not any(m in data for m in _MARKERS):
        if unmarked is not None:
            unmarked.append(f)
        return []
    found: dict[str, dict] = {}
    errors: set[str] = set()
    for raw in _lines_with(data, (b'"is_error":true', b'"is_error": true')):
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        content = (rec.get("message") or {}).get("content") if isinstance(rec, dict) else None
        for b in content if isinstance(content, list) else []:
            if not (isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error")):
                continue
            errors.add(str(b.get("tool_use_id")))
            if not any(m in raw for m in _MARKERS) or str(rec.get("timestamp", "")) < since:
                continue
            text = _result_text(b)
            hit = None if mark in text[:200] else _denial(text)
            if hit:
                found[str(b.get("tool_use_id"))] = {
                    "via": hit[0], "reason": hit[1], "at": str(rec.get("timestamp", ""))[:19] + "Z",
                    "session": rec.get("sessionId") or "", "cwd": rec.get("cwd") or "",
                    "branch": rec.get("gitBranch") or ""}
    if not found:
        return []
    calls = []
    for raw in _lines_with(data, (b'"tool_use"',)):
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        content = (rec.get("message") or {}).get("content") if isinstance(rec, dict) else None
        for b in content if isinstance(content, list) else []:
            if isinstance(b, dict) and b.get("type") == "tool_use":
                calls.append((str(rec.get("timestamp", "")), str(b.get("id")), b.get("name") or "?",
                              b.get("input")))
    by_id = {c[1]: c for c in calls}
    out = []
    for tuid, d in found.items():
        call = by_id.get(tuid)
        if call is None:
            continue
        key = _call_key(call[2], call[3])
        d["tool"], d["key"] = call[2], key
        d["resolved"] = any(c[0] > call[0] and c[1] not in errors and _call_key(c[2], c[3]) == key for c in calls)
        out.append(d)
    return out


def _ledger_guards(since: str = "") -> list[dict]:
    rows = []
    for f in sorted(paths.ledger_dir().glob("guards-*.jsonl")):
        if f.stem[7:] < since[:7]:
            continue
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("decision") == "denied" and str(r.get("at", "")) >= since:
                rows.append(r)
    return rows


def done_stamps() -> dict[str, str]:
    """id -> time of the last ``brain queue done`` of a denial (``<BRAIN_HOME>/ledger/queue-<month>.jsonl``)."""
    out: dict[str, str] = {}
    for f in sorted(paths.ledger_dir().glob("queue-*.jsonl")):
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("event") == "queue-done" and r.get("id"):
                out[r["id"]] = max(out.get(r["id"], ""), str(r.get("at", "")))
    return out


def scan(days: int = DAYS, today: date | None = None, projects_dir: Path | None = None) -> dict:
    """The denied tool calls of the last ``days`` days in the transcripts, grouped by call (tool and input) with their
    occurrences, minus the resolved ones; and the guard refusals of the ledger (``guards``). A transcript already read
    and found without a denial's marker is not opened again until its size or time changes (:func:`unmarked_file`): a
    week holds thousands of them, and on Windows the opens cost more than the reads."""
    today = today or date.today()
    since = (today - timedelta(days=days)).isoformat()
    start = datetime.combine(today - timedelta(days=days), datetime.min.time(), timezone.utc).timestamp()
    base = projects_dir or paths.projects_dir()
    occurrences = []
    files = sorted(base.rglob("*.jsonl")) if base.is_dir() else []
    mark = guard_mark() if files else ""
    known = _load_unmarked() if files else {}
    unmarked: dict[str, list] = {}
    for f in files:
        clean: list[Path] = []
        try:
            st = f.stat()   # before the read: a line written after it changes the size, and the file is read again
            stamp = [st.st_size, st.st_mtime_ns]
            if known.get(str(f)) == stamp:
                unmarked[str(f)] = stamp
            elif st.st_mtime >= start:
                occurrences += _scan_file(f, since, mark, clean)
        except OSError:
            continue
        if clean:
            unmarked[str(f)] = stamp
    if files and unmarked != known:
        _save_unmarked(unmarked)
    stamps = done_stamps()
    groups: dict[str, dict] = {}
    for o in sorted(occurrences, key=lambda o: o["at"]):
        gid = "perm-" + hashlib.sha1(o["key"].encode("utf-8")).hexdigest()[:10]
        g = groups.setdefault(gid, {"id": gid, "tool": o["tool"], "call": o["key"], "occurrences": []})
        g["occurrences"].append(o)
    denials = []
    expired = []
    ledger = _ledger_guards(since)
    state = session_states(base, names={f.stem for f in files}) if groups or ledger else None
    for g in groups.values():
        live = [o for o in g["occurrences"] if not o["resolved"] and o["at"] > stamps.get(g["id"], "")]
        if not live:
            continue
        last = live[-1]
        call, _ = secretscan.clean_text(g["call"])
        sessions = sorted({o["session"] for o in live if o["session"]})
        why = stale({"sessions": sessions}, state)
        if why:
            expired.append({"id": g["id"], "why": why, "cwds": sorted({o["cwd"] for o in live if o["cwd"]})})
            continue
        denials.append({"id": g["id"], "tool": g["tool"], "call": call, "via": last["via"], "reason": last["reason"],
                        "first": live[0]["at"], "last": last["at"], "count": len(live),
                        "sessions": sorted({o["session"] for o in live if o["session"]}),
                        "cwds": sorted({o["cwd"] for o in live if o["cwd"]}),
                        "branches": sorted({o["branch"] for o in live if o["branch"]})})
    guards, requests = [], {}
    for r in ledger:
        req = r.get("request") if r.get("guard") in GUARD_REQUESTS else None
        if isinstance(req, dict) and req.get("ref"):
            requests.setdefault(req["ref"], []).append(r)
        else:
            guards.append(r)
    for ref, rows in requests.items():
        live = [r for r in rows if str(r.get("at", "")) > stamps.get(ref, "")]
        if not live:
            continue
        req = live[-1]["request"]
        why = stale({"sessions": sorted({r["session_id"] for r in live if r.get("session_id")})}, state)
        if why:
            expired.append({"id": ref, "why": why, "cwds": sorted({str(r["cwd"]) for r in live if r.get("cwd")})})
            continue
        denials.append({"id": ref, "tool": live[-1].get("tool"), "call": req.get("command") or req.get("what", ""),
                        "via": f"guard {live[-1]['guard']}", "reason": live[-1].get("reason", ""),
                        "first": live[0]["at"], "last": live[-1]["at"], "count": len(live),
                        "sessions": sorted({r["session_id"] for r in live if r.get("session_id")}),
                        "cwds": sorted({str(r["cwd"]) for r in live if r.get("cwd")}), "branches": [],
                        "guard": live[-1]["guard"], "category": req.get("category", ""), "request": req})
    return {"since": since, "denials": denials, "guards": guards, "expired": expired,
            "asks": session_asks(days, base, stamps), "unacked": unacked(days, stamps)}


def unacked(days: int = DAYS, stamps: dict | None = None) -> list[dict]:
    """The messages sent to other sessions with no ack back (brain.acks, wi-brain-msg-ack-watch): an id past
    config.json ``coordination.ack_minutes``, or not delivered, within the last ``days``; [] when the ledger cannot be
    read (logged: the queue goes on)."""
    try:
        return acks.unacked(days=days, done=done_stamps() if stamps is None else stamps)
    except Exception as exc:  # noqa: BLE001 - a malformed ledger line never costs the owner their queue; logged
        from .capture import _log_error
        _log_error("queue unacked", exc)
        return []


def ask_id(a: dict) -> str:
    """A session's question's queue id: stable while it waits (its session and the time it was asked)."""
    return "ask-" + hashlib.sha1(f"{a.get('session')}|{a.get('at')}".encode("utf-8")).hexdigest()[:10]


def session_asks(days: int = DAYS, projects_dir: Path | None = None, stamps: dict | None = None) -> list[dict]:
    """The sessions' questions to the owner still unanswered (brain.asks.recent over the last ``days``), each with its
    ``id``, its session's app id, title and archived flag when the desktop app knows it; those ``brain queue done``
    stamped since they were asked left out."""
    from . import asks, sessions
    stamps = done_stamps() if stamps is None else stamps
    try:
        found = asks.recent(days, projects_dir=projects_dir)
        app = {m.get("session"): m for m in (sessions.app_index() or {}).values() if m.get("session")}
    except Exception:  # noqa: BLE001 - the queue never fails on a transcript or the app's files
        return []
    out = []
    for a in found:
        aid = ask_id(a)
        if stamps.get(aid, "") >= str(a.get("at") or ""):
            continue
        m = app.get(a["session"]) or {}
        out.append({**{k: v for k, v in a.items() if k != "path"}, "id": aid, "host_id": m.get("host_id") or "",
                    "title": m.get("title") or "", "archived": bool(m.get("archived"))})
    return out


def _ask_entry(a: dict, g: Graph, today: date, owner: str) -> dict:
    """A session's unanswered question's entry; ``owner``: the name its how text shows (config.name_of)."""
    category = owner_only(a["text"])
    who = a.get("host_id") or a["session"]
    named = f"« {a['title']} » ({who})" if a.get("title") else who
    how = (f"answer it in the session {named}" + (", unarchived first (it is archived)" if a.get("archived") else "")
           + f"; or, answered elsewhere, brain queue done {a['id']}")
    kind_text = {"wrap-up": "its wrap-up's question", "question": "its question tool",
                 "closing": "its closing question"}.get(a.get("kind"), "its question")
    return _entry("action" if category else "decision", "session", a["id"], a["text"], since=a.get("at") or "",
                  today=today, g=g, attached=_worktree_items(g, [a.get("cwd") or ""]),
                  detail=f"{kind_text}, {'archived' if a.get('archived') else 'live'} session {named}",
                  sessions=[a["session"]], folders=[a["cwd"]] if a.get("cwd") else [], category=category, how=how,
                  blocking=bool(a.get("blocked")) or None)   # a session stopped on it: blocking


def guard_request(ref: str) -> tuple[dict, dict]:
    """(the ledger row, its request) of the last refusal of the owner, power or third-party guard whose ref is ``ref``."""
    for r in reversed(_ledger_guards()):
        req = r.get("request")
        if r.get("guard") in GUARD_REQUESTS and isinstance(req, dict) and req.get("ref") == ref:
            return r, req
    raise QueueError(f"no refusal {ref} of the owner, power or third-party guard in "
                     f"{paths.ledger_dir().as_posix()}/guards-*.jsonl")


# --- denials -> projects and items ---

def _norm(p) -> str:
    return os.path.normcase(os.path.normpath(str(p)))


_SIBLING_RE = re.compile(r"^(.+)-wt-[^\\/]+$")  # a checkout beside its repo: <repo>-wt-<name> (E:/x/brain-wt-023)


class Placer:
    """The registered project a folder belongs to: under its root or one of its declared repos (``repos:``, e.g. the
    engine's checkout of a personal brain; worktrees under .claude/worktrees included), else the project whose root or
    repo is the folder's main checkout (a worktree elsewhere), else, for a folder gone, the repo it is named beside
    (``<repo>-wt-<name>``). A project's own root wins over another project's repo at the same place. The main
    checkouts are asked of git side by side (paths.main_checkouts): the projects' at once, the folders' by
    :meth:`prime`."""

    def __init__(self, projects_list):
        roots = {(_norm(p.root), p.name, 0) for p in projects_list}
        mains = paths.main_checkouts([p.root for p in projects_list if p.root.is_dir()])
        for p in projects_list:  # a registry read in a worktree resolves "root: ." to the worktree
            main = mains.get(str(p.root)) if p.root.is_dir() else None
            if main:
                roots.add((_norm(main), p.name, 0))
            try:
                repos = projects.repos_of(p)
            except (ValueError, OSError):   # RepoError, or a path on another Windows drive than the root's
                repos = []
            roots |= {(_norm(r.path), p.name, 1) for r in repos}
        self.roots = [(root, name) for root, name, _ in sorted(roots, key=lambda r: (-len(r[0]), r[2], r[1]))]
        self.cache: dict[str, str] = {}
        self.mains: dict[str, Path | None] = {}   # folder -> its main checkout, asked by prime

    def prime(self, cwds) -> None:
        """Ask git at once, side by side, for the main checkout of each folder of ``cwds`` no root holds: the answers
        :meth:`__call__` would ask one by one."""
        todo = [c for c in dict.fromkeys(cwds) if c not in self.cache and c not in self.mains
                and not self._under(_norm(c)) and Path(c).is_dir()]
        self.mains.update(paths.main_checkouts(todo))

    def __call__(self, cwd: str) -> str:
        if cwd in self.cache:
            return self.cache[cwd]
        name = self._under(_norm(cwd))
        if not name and Path(cwd).is_dir():
            main = self.mains[cwd] if cwd in self.mains else paths.main_checkout(cwd)
            name = self._under(_norm(main)) if main else ""
        if not name:
            m = _SIBLING_RE.match(_norm(cwd).rstrip(os.sep))
            name = self._exact(m.group(1)) if m else ""
        self.cache[cwd] = name
        return name

    def _under(self, c: str) -> str:
        for root, name in self.roots:
            if c == root or c.startswith(root.rstrip(os.sep) + os.sep):
                return name
        return ""

    def _exact(self, c: str) -> str:
        return next((name for root, name in self.roots if c == root), "")


NODE_WORD = re.compile(r"[\w@][\w@.:/-]*")   # what a node's id looks like in a sentence
MSG_PREFIX = "msg-"   # a message to the owner's entry: msg-<the message's id> (brain.msg, wi-brain-msg-owner-queue)
LAUNCH_PREFIX = "launch-"   # a gesture the last brain launch --apply left on this machine: launch-<step> (brain.launch)


def _launch_entries(project, g: Graph, today: date) -> list[dict]:
    """The owner's gestures the last ``brain launch --apply`` left on this machine (brain.launch.left), in the project
    at the personal brain's root; [] elsewhere, and when the report does not read."""
    from . import launch
    rep = launch.left()
    cfg = config.load() if rep else None
    if cfg is None or cfg.file is None or getattr(project, "shares_root_with", ""):
        return []
    here, brain = (paths.main_checkout(p) or p for p in (project.root, cfg.root))
    if _norm(here) != _norm(brain):
        return []
    out = []
    for s in rep["steps"]:
        commands = [str(x) for x in s.get("commands") or []]
        out.append(_entry("action", "launch", LAUNCH_PREFIX + s["name"], f"{rep['machine']}: {s['why']}",
                          since=rep["at"], today=today, g=g, attached=[rep["item"]] if rep["item"] else (),
                          category=owner_only(s["why"]) or "owner",
                          how="on that machine, in your own terminal: " + ", then ".join([*commands,
                                                                                          "brain launch --apply"])))
    return out


def owner_messages() -> list[tuple[str, dict]]:
    """The messages addressed to the owner and not handled (brain.msg.to_owner: the inbox cache, headers only)."""
    from . import msg
    try:
        return msg.to_owner()
    except Exception:   # noqa: BLE001 - a cache this engine cannot read takes nothing from the queue
        return []


def _message_place(root: str, h: dict, place) -> str:
    """The project a message belongs to: the one its ``project`` header names, else the one its brain's root is
    ('' when neither: collect lists it outside)."""
    named = str(h.get("project") or "")
    return named or (place(root) if root else "")


def _names_hidden(h: dict, hidden: set[str] | frozenset[str]) -> bool:
    """Whether a cached message names a node of ``hidden``, by its item, its thread, the message its thread starts at
    or a word of its subject: such a message is left out whole, its subject with it."""
    if not hidden:
        return False
    texts = [str(h.get(k) or "") for k in ("item", "thread", "thread_from", "subject")] + [_message_thread(h)]
    return any(w in hidden or w.rstrip(".:-/") in hidden for t in texts for w in (t, *NODE_WORD.findall(t)))


def _message_cfg() -> dict | None:
    """The config the owner's guard reads the owner's names from (brain.msgguard.speaks_as_owner); config.load
    reports what it cannot read and never raises: the guard then runs on its own words."""
    return config.load().data


def _message_thread(h: dict) -> str:
    """The thread a cached message names: the one the cache holds (brain.msg.Board.thread_of), else, in a cache an
    older engine wrote, its ``thread``, else its ``item``, else its subject's slug."""
    from . import msg
    subject = str(h.get("subject") or "")
    return str(h.get("thread") or h.get("item") or (msg.slug(subject) if subject else ""))


def _message_headers(h: dict, cfg_data: dict | None) -> tuple[str, str, list[str]]:
    """(the subject as a cached message's entry shows it, the item it may attach, the detail's words on its thread,
    its item and what is held back): its headers screened like a body (brain.msgguard.screen_headers:
    the secret scan and the owner's guard), one held back said so, never shown."""
    from . import msgguard
    raw = str(h.get("subject") or "")   # screened as written, collapsed only to be shown
    shown, held = msgguard.screen_headers({"subject": raw, "thread": _message_thread(h),
                                           "item": str(h.get("item") or "")}, cfg_data,
                                          [str(h["thread_from"])] if h.get("thread_from") else [])
    subject = " ".join((shown["subject"] or "").split()) or ("(subject held back)" if raw.strip() else "(no subject)")
    words = [f"thread {shown['thread']}" if shown["thread"] else "", f"item {shown['item']}" if shown["item"] else "",
             *(held[k] for k in msgguard.SCREENED if k in held)]
    return subject, shown["item"] or "", words


def _message_seat(h: dict, cfg_data: dict | None) -> tuple[str, str, list[str]]:
    """(a cached message's sender's seat as its entry shows it, its time, why either is held back): screened like its
    subject (brain.msgguard.screen_identity), ``(seat held back)`` and '' when it may not be shown."""
    from . import msgguard
    ids, held = msgguard.screen_identity({"from": h.get("from"), "at": str(h.get("at") or "")}, cfg_data)
    return msgguard.shown_seat(ids.get("from"), held), str(ids.get("at") or ""), list(held.values())


def _message_entry(h: dict, g: Graph, today: date, cfg_data: dict | None = None) -> dict:
    """A message to the owner's entry: a decision to read (an action when its subject falls in an OWNER_ONLY
    category), what it holds up the item it names, the thread it belongs to; its body never: brain msg read opens it.
    Its subject, thread, item and sender's seat are screened (:func:`_message_headers`, :func:`_message_seat`): one
    held back is said so."""
    from . import courier
    subject, item, words = _message_headers(h, cfg_data)
    seat, at, seat_held = _message_seat(h, cfg_data)
    words += seat_held
    category = owner_only(" ".join(str(h.get("subject") or "").split()))
    unsigned = ("" if h.get("signature") in (None, "verified") else "not signed: a Claude project's, by the courier"
                if h.get("signature") == courier.SIG else "its signature not verified here: its body is held back")
    detail = ", ".join(x for x in (f"a {h.get('kind') or 'note'} from {seat}", *words, unsigned) if x)
    return _entry("action" if category else "decision", "message", MSG_PREFIX + h["id"],
                  f"« {subject} » from {seat}", since=at, today=today, g=g,
                  attached=[item] if item in g.nodes else [], detail=detail, category=category,
                  how=f"brain msg read {h['id']}, then "
                      + ("" if h.get("signature") == courier.SIG else f"brain msg reply {h['id']} or ")
                      + f"brain msg ack {h['id']} (handled for every machine)")


def _worktree_items(g: Graph, folders) -> set[str]:
    """Open items named like a worktree the call ran in: ``.../worktrees/human-queue-a765ad`` -> wi-*-human-queue."""
    out = set()
    for cwd in folders:
        m = _WORKTREE_RE.search(cwd)
        if not m:
            continue
        name = re.sub(r"-[0-9a-f]{6}$", "", m.group(1))
        out |= {nid for nid in g.text if nid == name or nid.endswith(f"-{name}")}
    return out


def _denial_entry(d: dict, g: Graph, today: date, owner: str) -> dict:
    """A denial's entry; ``owner``: the name its how text shows (config.name_of)."""
    attached = _worktree_items(g, d["cwds"] + d["branches"])
    category = d.get("category") or owner_only(f"{d['call']} {d['reason']}")
    kind = "action" if category or d.get("guard") else "permission"
    if d.get("guard"):   # refused by the owner or power guard: the owner's, never an allow rule
        how = (f"queue it with its item: brain queue add --kind action --guard {d['id']} --item ID; or {owner} does it, "
               f"then brain queue done {d['id']}")
    elif kind == "action":
        how = f"only {owner} may: do it yourself, then brain queue done {d['id']}"
    else:
        how = f"grant a narrow allow rule (wi-brain-permission-grants) or run it once, then brain queue done {d['id']}"
    return _entry(kind, "guard" if d.get("guard") else "denial", d["id"], d["call"], since=d["first"], today=today,
                  g=g, attached=attached,
                  detail=f"{d['via']}: {d['reason']}" if d["reason"] != d["via"] else d["via"], last=d["last"][:10],
                  count=d["count"], sessions=d["sessions"], folders=d["cwds"], category=category, how=how)


# --- the queue ---

def _carried(projects_list, loaded: dict | None = None) -> set[str]:
    """The guard refusals a DDR of these projects already carries (its ``guard``): queued, not listed twice.
    ``loaded``: the run's DDRs already read (:func:`_ddrs`)."""
    out = set()
    for p in projects_list:
        if (p.root / records.RECORDS_DIR / "ddr").is_dir():
            out |= {d["guard"] for _, d in _ddrs(p.root, loaded) if d.get("guard")}
    return out


# --- the rank: what each entry holds up (wi-brain-queue-priority, QUEUE-1, QUEUE-2) ---

BANDS = ("now", "week", "later")
BAND_NAMES = {"now": "now", "week": "this week", "later": "when you can"}
BAND_WHY = {"now": "blocking, the critical path, a P0 or a deadline within 2 days",
            "week": "a P1, a slip on a milestone, a deadline or a milestone within the window",
            "later": "the rest"}
PRIORITY_VALUE = {"P0": 8.0, "P1": 4.0, "P2": 2.0, "P3": 1.0}
# The weights of the score's terms: a written setting, zero token. A deadline weighs above any count (COUNT_MAX).
WEIGHTS = {"count": 0.25, "slip": 6.0, "milestone": 3.0, "effort": 1.0, "age": 0.1, "blocking": 4.0}
COUNT_MAX = 3.0        # the count term's cap: twelve P3s never outweigh one P1 by their number alone
AGE_MAX = 2.0          # the age term's cap (20 days)
DEADLINE = ((0, 12.0), (2, 10.0), (7, 6.0))   # (days left at most, weight): overdue, two days, the week
WINDOW_DAYS = 7        # the slip is a milestone's delay per day of waiting, over this window
SOON_DAYS = 14         # a held-up milestone whose p50 is this close puts the entry in this week's band
HORIZON_DAYS = 42      # the milestone term fades to zero at the forecast's horizon
EFFORT = {"action": 5, "permission": 1}   # the owner's minutes when an entry says none (a decision: its reading)
EFFORT_MAX = 30        # beyond 30 minutes, no quick-win bonus
READ_WPM, CHOOSE_S = 200, 10               # a decision's reading time, as brain.batch counts it


def order_stamps() -> dict[str, dict]:
    """id -> {order, band} of the owner's last ``brain queue order`` (``<BRAIN_HOME>/ledger/queue-<month>.jsonl``);
    a cleared one is left out."""
    out: dict[str, dict] = {}
    for f in sorted(paths.ledger_dir().glob("queue-*.jsonl")):
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("event") == "queue-order" and r.get("id"):
                out[r["id"]] = {"order": r.get("order"), "band": r.get("band")}
    return {k: v for k, v in out.items() if v["order"] is not None or v["band"] in BANDS}


def order(ref: str, *, at: str, position: int | None = None, band: str = "", clear: bool = False,
          by: str = "") -> str:
    """The owner's own order for an entry: its position in its band (1 first) and, optionally, its band. It wins over
    the score; ``clear`` gives the entry back to the score."""
    if band and band not in BANDS:
        raise QueueError(f"--band takes one of {', '.join(BANDS)}")
    if not clear and position is None and not band:
        raise QueueError("brain queue order ID N [--band B], or --clear")
    if position is not None and position < 1:
        raise QueueError("the position starts at 1")
    d = paths.ledger_dir()
    d.mkdir(parents=True, exist_ok=True)
    row = {"at": at, "event": "queue-order", "id": ref, "order": None if clear else position,
           "band": None if clear else (band or None), "by": by or config.owner_of()}
    timing.append(d / f"queue-{at[:7]}.jsonl", row)
    if clear:
        return f"{ref}: back to the score's order"
    return (f"{ref}: {config.name_of()}'s order" + (f" {position}" if position is not None else "")
            + (f" in the band {band}" if band else "") + f", stamped in {d.as_posix()}/queue-{at[:7]}.jsonl")


def _deadline(text) -> date | None:
    try:
        return date.fromisoformat(str(text)[:10]) if text else None
    except ValueError:
        return None


def _minutes(e: dict) -> int:
    if isinstance(e.get("minutes"), int) and e["minutes"] > 0:
        return e["minutes"]
    if e["kind"] == "decision":
        words = len(f"{e.get('title', '')} {e.get('detail', '')}".split())
        return max(1, math.ceil((words * 60 / READ_WPM + CHOOSE_S) / 60))
    return EFFORT.get(e["kind"], 5)


def terms(e: dict, g: Graph, fc: dict, today: date, owner_order: dict | None = None) -> dict:
    """An entry's score, each of its terms and the facts behind them, and its band: from what it holds up (the items
    and milestones it unblocks, their priority, a deadline among them), the critical path's slip per day of waiting
    and the nearest milestone (``fc``, the project's last ``brain forecast --json``), the owner's minutes and its age.
    The owner's order and band (``brain queue order``) win."""
    held = []
    top = ""
    for nid in e["unblocked"]:
        n = g.nodes.get(nid) or {}
        p, proposed = forecast._priority(n.get("props") or {})
        held.append({"id": nid, "type": n.get("type"), "priority": p + ("?" if p and proposed else "")})
        if p and (not top or forecast.PRIORITY_RANK[p] < forecast.PRIORITY_RANK[top]):
            top = p
    wait = forecast.waiting(fc, e["unblocked"], WINDOW_DAYS, today) if fc else {}
    for h in held:
        h.update(wait.get("items", {}).get(h["id"], {}))
    dues = [(d, src) for d, src in [(_deadline(e.get("due")), e["id"])]
            + [(_deadline(((g.nodes.get(n) or {}).get("props") or {}).get("due")
                          or ((g.nodes.get(n) or {}).get("props") or {}).get("deadline")), n) for n in e["unblocked"]]
            if d]
    due, due_src = min(dues) if dues else (None, "")
    left = (due - today).days if due else None
    minutes = _minutes(e)
    t = {"priority": PRIORITY_VALUE.get(top, 0.0),
         "count": min(COUNT_MAX, WEIGHTS["count"] * len(e["unblocked"])),
         "slip": WEIGHTS["slip"] * wait.get("slip", 0.0),
         "milestone": (WEIGHTS["milestone"] * max(0.0, 1 - wait["nearest_days"] / HORIZON_DAYS)
                       if wait.get("nearest_days") is not None else 0.0),
         "deadline": next((w for days, w in DEADLINE if left is not None and left <= days), 0.0),
         "effort": WEIGHTS["effort"] * max(0.0, 1 - minutes / EFFORT_MAX),
         "age": min(AGE_MAX, WEIGHTS["age"] * max(0, e.get("age_days") or 0)),
         "blocking": WEIGHTS["blocking"] if e.get("blocking") else 0.0}
    t = {k: round(v, 2) for k, v in t.items()}
    slip = wait.get("slip", 0.0)
    if e.get("blocking") or top == "P0" or slip >= 0.5 or (left is not None and left <= 2):
        band, why = "now", ("blocking" if e.get("blocking") else "a P0" if top == "P0"
                            else f"the critical path of {wait.get('slip_milestone')}" if slip >= 0.5
                            else f"the deadline {due.isoformat()}")
    elif (top == "P1" or slip > 0 or (left is not None and left <= WINDOW_DAYS)
          or (wait.get("nearest_days") is not None and wait["nearest_days"] <= SOON_DAYS)):
        band, why = "week", ("a P1" if top == "P1" else f"a slip on {wait.get('slip_milestone')}" if slip > 0
                             else f"the deadline {due.isoformat()}" if left is not None and left <= WINDOW_DAYS
                             else f"{wait.get('nearest')} within {SOON_DAYS} d")
    else:
        band, why = "later", "nothing urgent held up"
    mine = (owner_order or {}).get(e["id"]) or {}
    if mine.get("band") in BANDS:
        band, why = mine["band"], f"{config.name_of()}'s band"
    return {"score": round(sum(t.values()), 2), "terms": t, "band": band, "band_why": why,
            "order": mine.get("order"), "held": held, "top": top, "slip": slip,
            "slip_milestone": wait.get("slip_milestone", ""), "nearest": wait.get("nearest", ""),
            "nearest_p50": wait.get("nearest_p50", ""), "minutes": minutes,
            "due": due.isoformat() if due else "", "due_from": due_src if due else "", "forecast": bool(fc)}


def rank(entries: list[dict], g: Graph, fc: dict, today: date, owner_order: dict | None = None) -> list[dict]:
    """Each entry with its score, terms and band (:func:`terms`), sorted: the band, the owner's order first, then the
    score, then the oldest."""
    for e in entries:
        e.update(terms(e, g, fc, today, owner_order))
    return _sort(entries)


def _sort(entries: list[dict]) -> list[dict]:
    return sorted(entries, key=lambda e: (BANDS.index(e.get("band") or "later"), e.get("order") is None,
                                          e.get("order") or 0, -e.get("score", 0), -e["unblocks"],
                                          e["since"] or "9999", e["id"]))


def bands(entries: list[dict]) -> dict[str, int]:
    return {b: sum(1 for e in entries if (e.get("band") or "later") == b) for b in BANDS}


# --- the stale denials: their session archived or gone ---

def session_states(projects_dir: Path | None = None, names: set[str] | None = None):
    """A function: Claude Code session id -> live, archived or gone, as the desktop app knows its sessions
    (brain.sessions.app_known, read only): archived when its session file says so; gone when the app keeps no file for
    it and no transcript ``<id>.jsonl`` is left. None when the app is not on this machine: a denial never expires.
    ``names``: the transcripts' names already listed under ``projects_dir`` (:func:`scan`'s), not listed again."""
    from . import sessions
    known = sessions.app_known()
    if known is None:
        return None
    if names is None:
        base = projects_dir or paths.projects_dir()
        names = {f.stem for f in base.rglob("*.jsonl")} if base.is_dir() else set()
    return lambda sid: known.get(sid) or ("live" if sid in names else "gone")


def stale(d: dict, state) -> str:
    """Why a denial expired ('' when it did not): every session it was refused in is archived or gone (``state``:
    :func:`session_states`)."""
    if state is None or not d.get("sessions"):
        return ""
    seen = {state(s) for s in d["sessions"]}
    if "live" in seen:
        return ""
    return ("its session is archived" if seen == {"archived"} else "its session is gone" if seen == {"gone"}
            else "its sessions are archived or gone")


def build(project, *, kinds=KINDS, days: int = DAYS, today: date | None = None, with_graph: bool = True,
          transcripts: bool = True, scanned: dict | None = None, placer=None, owner: str | None = None,
          fc: dict | None = None, owner_order: dict | None = None, loaded: dict | None = None,
          hidden: set[str] | frozenset[str] = frozenset()) -> dict:
    """The owner's queue for one project: its entries ranked (:func:`rank`: in bands, the owner's order first, then
    the score of what each holds up), their counts by kind and band, the guard refusals not queued, the rules' terms
    no category detects. ``fc``: the project's forecast (default its last saved one, brain forecast's latest.json).
    The TUI's data function. ``loaded``: the DDRs a run already read, by root (:func:`_ddrs`; default read once
    here). ``hidden``: ids no message shown may name (:func:`_names_hidden`; the personal sphere's, for brain serve)."""
    today = today or date.today()
    kinds = tuple(kinds)
    loaded = {} if loaded is None else loaded
    owner = owner or config.owner_of()
    store = next((s for s in project.stores if (s / "schema.yaml").is_file()), None)
    g = load_graph(store)
    notes = []
    entries = _ddr_entries(project, g, kinds, today, loaded) + _prop_entries(g, kinds, today, _owner(owner))
    if with_graph and store is not None and "decision" in kinds:
        specs, note = _spec_entries(project, store, g, today)
        entries += specs
        if note:
            notes.append(note)
    guards = expired = 0
    unacked_rows = []
    if transcripts:   # the messages with no ack back (wi-brain-msg-ack-watch), under the sender's folder's project
        scanned = scanned if scanned is not None else scan(days, today)
        place = placer or Placer([project])
        unacked_rows = [r for r in scanned.get("unacked") or [] if place(r.get("cwd") or "") == project.name]
    if transcripts and kinds:
        scanned = scanned if scanned is not None else scan(days, today)
        place = placer or Placer([project])
        carried = _carried([project], loaded)
        name = config.name_of()   # once, not once an entry: each call opens config.json
        for d in scanned["denials"]:
            if d["id"] not in carried and place(d["cwds"][0] if d["cwds"] else "") == project.name:
                e = _denial_entry(d, g, today, name)
                if e["kind"] in kinds:
                    entries.append(e)
        for a in scanned.get("asks") or []:   # the sessions' unanswered questions (wi-brain-queue-session-asks)
            if place(a.get("cwd") or "") == project.name:
                e = _ask_entry(a, g, today, name)
                if e["kind"] in kinds:
                    entries.append(e)
        guards = sum(1 for r in scanned["guards"] if place(str(r.get("cwd") or "")) == project.name)
        expired = sum(1 for x in scanned.get("expired") or []
                      if place(x["cwds"][0] if x["cwds"] else "") == project.name)
    if "action" in kinds:   # what the last brain launch --apply left on this machine
        entries += _launch_entries(project, g, today)
    if kinds:   # the messages to the owner (wi-brain-msg-owner-queue), from the inbox cache
        place = placer or Placer([project])
        cfg_data = _message_cfg()
        for root, h in owner_messages():
            if _message_place(root, h, place) == project.name and not _names_hidden(h, hidden):
                e = _message_entry(h, g, today, cfg_data)
                if e["kind"] in kinds:
                    entries.append(e)
    fc = forecast.load_latest(project.name) if fc is None else fc
    entries = rank(entries, g, fc, today, order_stamps() if owner_order is None else owner_order)
    if not fc:
        notes.append("no forecast saved: the slip and milestone terms are 0 (brain forecast)")
    for e in entries:
        e["project"] = project.name
    return {"v": V, "project": project.name, "root": str(project.root), "today": today.isoformat(), "days": days,
            "owner": owner, "name": config.name_of(), "entries": entries,
            "counts": {k: sum(1 for e in entries if e["kind"] == k) for k in KINDS}, "bands": bands(entries),
            "guard_refusals": guards, "expired": expired, "proposals": priorities.rows(g.nodes), "gates": held_by_gates(
                g, today, gates.Resolver(getattr(project, "registry_dir", None), here=(project.name, g.nodes))),
            "rules": rules(project, owner), "notes": notes, "unacked": unacked_rows}


def held_by_gates(g: Graph, today: date | None = None, resolver: gates.Resolver | None = None) -> list[dict]:
    """What each gate written on an open node holds (props.gate, brain.gates; wi-brain-forecast-gates): [{gate, kind,
    on, items, milestones}], the open items and pending milestones it holds, downstream ones included, the gate
    holding the most first. A gate that passed (a count elapsed, another project's item done) or is malformed
    (brain check names it) holds nothing here."""
    today = today or date.today()
    resolver = resolver or gates.Resolver(None, here=("", g.nodes))
    out: dict[str, dict] = {}
    for nid, n in sorted(g.nodes.items()):
        if not g.is_open(nid):
            continue
        for gt in gates.of(n.get("props")):
            if gates.problems(gt) or gates.prepare(gt, today=today, resolver=resolver, nodes=g.nodes, ddrs=[],
                                                   work=[], flow={}).get("passed"):
                continue
            e = out.setdefault(gates.label(gt), {"gate": gates.label(gt), "kind": gt.get("kind"), "on": [],
                                                 "held": set()})
            e["on"].append(nid)
            e["held"].update(g.unblocks([nid]))
    rows = []
    for e in out.values():
        held = sorted(e.pop("held"))
        rows.append({**e, "items": [x for x in held if g.nodes[x].get("type") == "WorkItem"],
                     "milestones": [x for x in held if g.nodes[x].get("type") == "Milestone"]})
    return sorted(rows, key=lambda r: (-len(r["milestones"]) - len(r["items"]), r["gate"]))


def gates_line(rows: list[dict]) -> str:
    """'gates: hardware gpu-box holds 3 milestone(s), 2 item(s); ...' ('' without a gate)."""
    parts = [f"{r['gate']} holds " + ", ".join(f"{len(r[k])} {k[:-1]}(s)" for k in ("milestones", "items") if r[k])
             for r in rows if r["milestones"] or r["items"]]
    return "  gates: " + "; ".join(parts) if parts else ""


def _folders(scanned: dict) -> list[str]:
    """The folders a scan's rows are placed by (:class:`Placer`): its denials', expired ones', asks', guard refusals'
    and messages with no ack back."""
    rows = [*(scanned.get("denials") or []), *(scanned.get("expired") or [])]
    return ([r["cwds"][0] for r in rows if r.get("cwds")]
            + [str(r.get("cwd") or "") for k in ("asks", "guards", "unacked") for r in scanned.get(k) or []])


def collect(projects_list, *, only=None, kinds=KINDS, days: int = DAYS, today: date | None = None,
            with_graph: bool = True, transcripts: bool = True, scanned: dict | None = None,
            hidden: set[str] | frozenset[str] = frozenset()) -> list[dict]:
    """``build`` for each project (or only the one given: a worktree's layout, say) with one transcript scan, the
    denials placed among all of them; then the denials outside every one, as the project ``OUTSIDE`` (when any).
    ``scanned``: a ``scan`` already made (the cockpit's, refreshed on its probe interval) instead of a new one.
    ``hidden``: ``build``'s."""
    today = today or date.today()
    owner = config.owner_of()
    if scanned is None:
        scanned = scan(days, today) if transcripts else {"denials": [], "guards": [], "asks": []}
    place = Placer(list(projects_list) + ([only] if only is not None else []))
    place.prime(_folders(scanned))
    targets = [only] if only is not None else [p for p in projects_list if p.root.is_dir()]
    loaded: dict = {}   # each project's DDRs, read once for its build and for the refusals they carry
    out = [build(p, kinds=kinds, days=days, today=today, with_graph=with_graph, transcripts=transcripts,
                 scanned=scanned, placer=place, owner=owner, loaded=loaded, hidden=hidden) for p in targets]
    carried = _carried(list(projects_list) + ([only] if only is not None else []), loaded)
    name = config.name_of()
    rest = [_denial_entry(d, Graph(), today, name) for d in scanned["denials"]
            if d["id"] not in carried and not place(d["cwds"][0] if d["cwds"] else "")]
    rest += [_ask_entry(a, Graph(), today, name) for a in scanned.get("asks") or []
             if not place(a.get("cwd") or "")]
    if only is None:   # a message no registered project takes: listed outside, never lost
        names = {p.name for p in targets}
        cfg_data = _message_cfg()
        rest += [_message_entry(h, Graph(), today, cfg_data) for root, h in owner_messages()
                 if _message_place(root, h, place) not in names and not _names_hidden(h, hidden)]
    rest = rank([e for e in rest if e["kind"] in kinds], Graph(), {}, today, order_stamps())
    for e in rest:
        e["project"] = OUTSIDE
    loose = [r for r in scanned.get("unacked") or [] if not place(r.get("cwd") or "")] if only is None else []
    if rest or loose:
        out.append({"v": V, "project": OUTSIDE, "root": None, "today": today.isoformat(), "days": days, "owner": owner,
                    "name": name, "entries": rest,
                    "counts": {k: sum(1 for e in rest if e["kind"] == k) for k in KINDS}, "bands": bands(rest),
                    "guard_refusals": sum(1 for r in scanned["guards"] if not place(str(r.get("cwd") or ""))),
                    "rules": {}, "notes": [], "unacked": loose})
    return out


LEGEND = ["  a decision: brain decision answer ID <option>; an action done or a permission granted: "
          "brain queue done ID; your own order: brain queue order ID N [--band now|week|later]",
          "  a session's question (ask-): answer it in that session; answered elsewhere: brain queue done ID",
          "  a message to you (msg-): brain msg read ID, then brain msg reply ID or brain msg ack ID",
          "  a message a session sent with no ack back (ack-): its sender asks again; read another way: brain queue "
          "done ID",
          "  brain queue --explain: each entry's score terms; --json: its how, detail, terms and what it holds up"]
TERMS = ("priority", "count", "slip", "milestone", "deadline", "effort", "age", "blocking")


def explain(e: dict) -> str:
    """An entry's score, term by term, with the fact behind each one that counts."""
    t = e.get("terms") or {}
    facts = {"priority": e.get("top") and f"holds up a {e['top']}",
             "count": f"{e['unblocks']} held up",
             "slip": e.get("slip") and f"{e['slip']:g} d per day of waiting on {e['slip_milestone']}",
             "milestone": e.get("nearest") and f"{e['nearest']} p50 {e.get('nearest_p50') or '?'}",
             "deadline": e.get("due") and f"due {e['due']}" + (f" ({e['due_from']})" if e.get("due_from") != e["id"]
                                                                else ""),
             "effort": f"{e.get('minutes')} min", "age": f"{e.get('age_days')} d" if e.get("age_days") is not None
             else "", "blocking": "blocking"}
    parts = [f"{k} {t[k]:g}" + (f" ({facts[k]})" if facts.get(k) else "") for k in TERMS if t.get(k)]
    head = f"score {e.get('score', 0):g} = " + (" + ".join(parts) or "0")
    tail = f"; band {e.get('band')}: {e.get('band_why')}"
    if e.get("order") is not None:
        tail += f"; {config.name_of()}'s order {e['order']}"
    if not e.get("forecast"):
        tail += "; no forecast"
    return head + tail


def render(data: dict, width: int = 118, outside: int = 0, legend: bool = True, why: bool = False) -> list[str]:
    """The text of brain queue: a header, then each band (now, this week, when you can) and its entries in rank
    order; ``why`` (``--explain``): each entry's score terms under it."""
    c = data["counts"]
    total = sum(c.values())
    where = f" ({data['root']})" if data.get("root") else ""
    name = data.get("name") or data.get("owner") or config.NO_OWNER
    b = data.get("bands") or bands(data["entries"])
    lines = [f"{data['project']}{where}: {total} waiting on {name}: {c['decision']} decision(s), {c['action']} "
             f"action(s), {c['permission']} permission(s)"
             + (" | " + ", ".join(f"{BAND_NAMES[k]} {b[k]}" for k in BANDS) if total else "")]
    if total:
        lines.append("  score unblocks  kind  id  age: what (in bands; the owner's order first, then the score)")
    band = None
    for e in data["entries"]:
        if e.get("band") != band:
            band = e.get("band")
            lines.append(f" {BAND_NAMES.get(band, band)} ({b.get(band, 0)}): {BAND_WHY.get(band, '')}")
        tag = e["kind"] + (f":{e['category']}" if e.get("category") else "")
        flags = ((" [blocking]" if e["blocking"] else "") + (f" x{e['count']}" if e.get("count", 1) > 1 else "")
                 + (f" #{e['order']}" if e.get("order") is not None else ""))
        age = f"{e['age_days']} d" if e.get("age_days") is not None else "-"
        text = e["title"] + (f" -> recommended: {e['recommended']}" if e.get("recommended") else "")
        if e["source"] in ("denial", "session"):   # a session's question: which session, live or archived
            text = f"{e['title']} ({e['detail']})"
        lines.append(_cut(f"  {e.get('score', 0):>5g} {e['unblocks']:>3}  {tag:<17} {e['id']}{flags} {age}: "
                          f"{' '.join(text.split())}", width))
        if why:
            lines.append(_cut(f"          {explain(e)}", max(width, 400)))
    if legend and total:
        lines += LEGEND
    rest = []
    if data.get("guard_refusals"):
        rest.append(f"{data['guard_refusals']} guard refusal(s) in the last {data['days']} d (the agent corrects "
                    "them)")
    if data.get("expired"):
        rest.append(f"{data['expired']} denial(s) expired: their session archived or gone")
    if outside:
        rest.append(f"{outside} denial(s) outside any registered project (brain queue --all)")
    if rest:
        lines.append("  not queued: " + "; ".join(rest))
    for t in (data.get("rules") or {}).get("uncovered", []):
        lines.append(f"  warning: the rules name {t!r} as {name}'s, and no category of brain.permissions (NEVER, "
                     "never:) finds it")
    line = priorities.lane_line(data.get("proposals") or [], name)
    if line:
        lines.append(f"  {line}")
    line = gates_line(data.get("gates") or [])
    if line:
        lines.append(line)
    lines += unacked_lines(data.get("unacked") or [], width)
    lines += [f"  note: {n}" for n in data.get("notes", [])]
    return lines


UNACKED_ROWS = 8


def unacked_lines(rows: list[dict], width: int = 118) -> list[str]:
    """'  unacked messages (2, no ack within 30 min or not delivered):' then one line each, the oldest first ([]
    without one)."""
    if not rows:
        return []
    out = [f"  unacked messages ({len(rows)}, no ack within {acks.minutes()} min or not delivered; brain.acks):"]
    out += [_cut(f"    {acks.DONE_PREFIX}{acks.text(r)}", width) for r in rows[:UNACKED_ROWS]]
    if len(rows) > UNACKED_ROWS:
        out.append(f"    and {len(rows) - UNACKED_ROWS} more: brain queue --json")
    return out


# --- add and done ---

def _short_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:6]


def id_scope(project: projects.Project, root: Path, names=()) -> str:
    """What a DDR id ``brain queue add`` derives carries, so that it is unique across the registry
    (wi-brain-guard-ddr-id-scope): a registered project's name (unique across the registry, brain.projectids). When
    that name would be ambiguous, a hyphen-prefix of another of the registry's ``names`` or one of them a prefix of
    it (``lab`` and ``lab-notes``: « lab » asking « Notes: x » and « lab-notes » asking « x » would read alike),
    the name and a short hash of it. A folder outside the registry, whose name two folders may share: its name and
    a short hash of its path (a folder of its own: a worktree hashes apart from its checkout; such a folder is in no
    registry check)."""
    if project.registered:
        name = project.name
        if any(n != name and (n.startswith(name + "-") or name.startswith(n + "-")) for n in names):
            return f"{name}-{_short_hash(name)}"
        return name
    where = os.path.normcase(os.path.normpath(str(Path(root).resolve())))
    return f"{actions.slug(project.name, 24)}-{_short_hash(where)}"


def ddr_id(at: str, *, slug: str = "", title: str = "", scope: str = "") -> str:
    """``ddr-<date>-<slug>``: an explicit ``slug`` as given (the caller names it); else ``ddr-<date>-<scope>-<title>``,
    the title's slug after the ``scope`` (:func:`id_scope`), so that two projects putting the same title on one day
    (the guard's « <owner>'s alone (install): install.ps1 -Apply ») get two ids (on 2026-12-07 two projects' got one).
    The scope is always written, even when the title starts with it. The ids already written are kept as they are."""
    if slug or not scope:
        return f"ddr-{at[:10]}-{actions.slug(slug or title, 48)}"
    return f"ddr-{at[:10]}-{actions.slug(scope, 48)}-{actions.slug(title, 48)}"


def add(root: Path, *, kind: str, title: str, what: str, at: str, context: str = "", blocks: str = "",
        items: list[str] | None = None, specs: list[str] | None = None, blocking: bool = False, due: str = "",
        project: str = "", session: str = "", slug: str = "", command: str = "", cwd: str = "",
        dry_run: bool = False, guard: str = "", minutes: int | None = None,
        scope: str = "") -> tuple[dict, Path | None, str]:
    """An action or a permission put to the owner, as a DDR of that kind (no options). A permission whose text falls
    in an ``OWNER_ONLY`` category is written as an action (never granted by an allow rule): the third value says so.
    Its id (:func:`ddr_id`) carries ``scope``, else ``project``, unless ``slug`` names it.
    ``command`` (and ``cwd``): the exact command the owner's Apply runs (brain queue apply, the cockpit's A).
    ``guard``, the ref of a refusal of the owner, power or third-party guard, fills the title, the question (its exact
    command) and the context from the guards ledger, as an action; and the command and its folder when Apply runs it
    (a brain or install.ps1 command)."""
    if kind not in ("action", "permission"):
        raise QueueError("brain queue add takes --kind action or permission (a decision: brain decision ask)")
    if guard:
        row, req = guard_request(guard)
        kind = "action"
        title = title or guards.request_title(req)
        what = what or req.get("command") or req.get("what", "")
        context = context or str(row.get("reason", ""))
        session = session or str(row.get("session_id") or "")
        if not command and req.get("command") and _APPLY_RE.match(req["command"]):
            command, cwd = req["command"], cwd or req.get("cwd") or ""
    if not title or not what:
        raise QueueError("brain queue add needs --title and --what, or --guard REF")
    if command and not _APPLY_RE.match(command):
        raise QueueError(f"--command {command!r}: the owner's Apply runs a brain or an install.ps1 command only")
    category = owner_only(f"{title} {what} {context}")
    note = ""
    if kind == "permission" and category:
        kind, note = "action", (f"written as an action: {category} is {config.name_of()}'s alone, never granted by "
                                "an allow rule")
    ddr = {"v": 1, "id": ddr_id(at, slug=slug, title=title, scope=scope or project), "kind": kind, "title": title,
           "question": what}
    for k, v in (("context", context), ("blocks", blocks), ("guard", guard)):
        if v:
            ddr[k] = v
    ddr["blocking"] = blocking
    if due:
        ddr["due"] = due
    if minutes:
        ddr["minutes"] = int(minutes)
    for k, v in (("command", " ".join(command.split())), ("cwd", cwd)):
        if v:
            ddr[k] = v
    ddr["status"] = "pending"
    ddr["asked"] = {"at": at, "by": session or decisions.asker(decisions.who()), "via": "cli"}
    links = {k: v for k, v in {"items": items, "specs": specs}.items() if v}
    if project:
        links["project"] = project
    if links:
        ddr["links"] = links
    if dry_run:
        return records.validate("ddr", ddr), None, note
    return ddr, records.write(root, "ddr", ddr), note


def done(root: Path, ref: str, *, at: str, note: str = "", by: str = "") -> str:
    """The owner did an action or granted a permission (``by``: config.json's owner by default). A DDR of kind action
    or permission is answered (the model in charge then checks the effect and acknowledges it); a denial or a guard
    refusal (perm-, guard-) is stamped in the ledger until it is denied again; a session's question (ask-), until it
    is asked again; a message with no ack back (ack-), until it is sent again. Never in a night's session
    (brain.nightmark)."""
    from . import nightmark
    night = nightmark.refusal("brain queue done")
    if night:
        raise QueueError(night)
    by = by or config.owner_of()
    if ref.startswith(MSG_PREFIX):
        mid = ref[len(MSG_PREFIX):]
        raise QueueError(f"{ref} is a message: brain msg read {mid}, then brain msg reply {mid} or brain msg ack {mid} "
                         "(a status line every machine reads: it leaves the queue everywhere)")
    if ref.startswith(LAUNCH_PREFIX):
        raise QueueError(f"{ref} is a step of this machine's launch: once it is done, brain launch --apply reads the "
                         "machine again and takes it off")
    if ref.startswith(("perm-", "guard-", "ask-", acks.DONE_PREFIX)):
        d = paths.ledger_dir()
        d.mkdir(parents=True, exist_ok=True)
        row = {"at": at, "event": "queue-done", "id": ref, "by": by}
        if note:
            row["note"] = note
        timing.append(d / f"queue-{at[:7]}.jsonl", row)
        again = "sent again" if ref.startswith(acks.DONE_PREFIX) else "asked again" if ref.startswith("ask-") \
            else "denied again"
        return f"{ref}: done, stamped in {d.as_posix()}/queue-{at[:7]}.jsonl (back in the queue if {again})"
    if ":" in ref and not ref.startswith("ddr-"):
        nid, _, prop = ref.partition(":")
        raise QueueError(f"{ref} is the prop {prop} of {nid}: the model in charge clears it by a PR once done "
                         f"(brain item set {nid} {prop}=), or closes the item")
    try:
        _, ddr = decisions.find(root, ref)
    except decisions.QueueError as exc:
        raise QueueError(str(exc)) from exc
    if decisions.kind_of(ddr) == "decision":
        raise QueueError(f"{ddr['id']} is a decision: brain decision answer {ddr['id']} <option>")
    text = "done" + (f": {note}" if note else "")
    ddr = decisions.answer(root, ddr["id"], [], other=text, by=by, via="cli", at=at)
    return (f"{ddr['id']}: answered ({text}); the model in charge checks the effect, then brain decision ack "
            f"{ddr['id']} --applied <where>")

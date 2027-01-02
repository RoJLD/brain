"""The cockpit's detail pane and its actions (wi-brain-tui-detail, wi-brain-tui-actions; spec 2026-11-02 cockpit-ux
§4.6, §4.7 and §4.14; UX-3, UX-4 and UX-9). The standard library and brain only: the Textual app
(``brain.tui``) draws what this module returns, and ``brain tui --detail ID`` prints it.

``of(name, row, cp)`` is a row's detail, read at zero token from files already there, as sections of lines:

  queue       a DDR's question, context, options with their consequences, the recommendation and its reason, what
              waits on it; an action's or a permission's ask; an item prop's text; a denied call's occurrences; the
              items and milestones it unblocks; how to answer it;
  frontier    an item (``item``): its full title, status and props, its spec sections (documented_in, specified_by),
              its ADRs (decided_by), its PR, its code and tests, what it waits on, what waits on it and the sessions
              that worked on it;
  agenda      a task's item, as the frontier's, or its milestone (brain.agenda);
  milestones  a milestone's trigger and its items by status;
  sessions    a session's plan step by step, folder, branch, model, context and budget, cost, transcript; the items it
              worked on with their state and PR, and those of the sessions it started, by wave (brain.sessionwork);
  alerts      an alert's level, source, subject, since and full message, and the command for more;
  graphs      a graph layer's or an external graph's counts, freshness, the commands that write and regenerate it,
              and what reads it (brain.graphtab).

Each detail has ``links``: a file at a line (a spec section, an ADR, a DDR, a folder) that ``open_link`` opens in
the editor ($EDITOR, else VS Code's ``code -g``, else the system's opener), a pull request it opens in the browser, or
another item's detail. Opening is a side effect on the desktop only: nothing is written.

And ``actions``, each one or two ``brain`` commands the owner runs from the TUI after a confirmation that shows them
exactly (UX-9: "Lancer après confirmation"):

  answer  a pending decision: ``brain decision answer ID CHOICE... --via tui --by <owner>`` (``--other``, ``--notes``);
  done    an action or a permission DDR, or a denied call: ``brain queue done ID``;
  apply   an action whose text holds the exact command the owner alone runs (in backquotes, or the whole text: ``brain
          ...`` or ``install.ps1 ...``; or install.ps1 named with its parameters, an apply first): that command,
          then ``brain queue done ID`` for a DDR. ``install.ps1 -Apply`` first runs its plan (install.ps1 without
          -Apply, its own dry run), whose output the confirmation shows before Run. The brain's own installer
          (config.json ``engine.installer``, whatever its name) runs the same way from the brain's root, and an
          engine install (``handover``) is run by a window once the cockpit has exited (brain.handover).

``run`` executes them in the project's root, as the owner would type them there, and logs each one as their action in
``<BRAIN_HOME>/ledger/cockpit-<month>.jsonl`` (its command, folder, exit code, duration and the end of its output,
secrets dropped). The actions are the owner's: ``refused()`` says why they do not run in a Claude Code session's shell
(``CLAUDECODE`` set), the TUI shows that reason, and ``run`` checks it again. A permission is granted through its PR
(``brain permissions grant``, wi-brain-tui-permissions), never written from here.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import time
import webbrowser
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import (cockpit, config, decisions, graph, graphtab, paths, plan, queue, resume, secretscan, sessions,
               sessionwork, status, termtext, timing, transcript, update)

LOG = "cockpit"  # <BRAIN_HOME>/ledger/cockpit-<month>.jsonl
OUTPUT_MAX = 4000  # the end of a command's output kept in the log
TIMEOUT_S = 900.0  # a command run here; a brain's installer -Apply has its verify step's limits more (limit)
# The personal brain (its install.ps1; the root of a denial outside every project): $BRAIN_PERSONAL or the installer's
# pointer, else the checkout that holds this package
HERE = paths.personal_root() or Path(__file__).resolve().parents[3]
GUI_EDITORS = ("code", "code-insiders", "codium", "cursor")
LINE_EDITORS = ("vi", "vim", "nvim", "nano", "micro", "emacs")
_TICKS_RE = re.compile(r"`([^`\n]+)`")
# install.ps1 named in a text without backquotes, with its parameters (install.ps1's param block: switches, and the
# four that take a value): "3. .\install.ps1 -Apply. 4. brain permissions" -> .\install.ps1 -Apply
_INSTALL_RE = re.compile(r"(?<![\w\\/.-])(?:\.[\\/])?install\.ps1(?:\s+(?:-(?:Ref|Claude|Python|Extras)\s+[^\s;,)]+"
                         r"|-(?:Apply|ExportMemory|SkipCommand|NoTests)\b))*", re.I)
_RUNNABLE_RE = re.compile(r"^(?:brain|(?:\.[\\/])?install\.ps1)$", re.I)
_SECTION_RE = re.compile(r"^\d+(?:\.\d+)*$")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
_PR_RE = re.compile(r"^\s*([\w.-]+)\s*#(\d+)\s*$")
_PR_URL_RE = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")
_REPO_RE = re.compile(r"github\.com[:/]([\w.-]+)/([\w.-]+?)(?:\.git)?$")
_OWNERS: dict[str, re.Match | None] = {}  # a project root -> its GitHub remote, read once


@dataclass
class Action:
    """One of a row's actions: its commands, as the owner would type them (``steps``, words), in ``cwd``."""
    kind: str  # answer, done, apply
    label: str
    project: str
    ref: str
    cwd: Path | None
    steps: list[list[str]] = field(default_factory=list)  # answer: built from the choice (answer_steps)
    plan: list[str] = field(default_factory=list)
    options: list[dict] = field(default_factory=list)
    multi: bool = False
    note: bool = False  # done: an optional note says what was done
    preview: list[str] | None = None  # apply: the plan run first, its output shown in the confirmation
    handover: bool = False  # an engine install: run by a window once the cockpit exits, then it relaunches (brain.handover)
    line: str = ""  # apply: the command as its DDR wrote it, what a copy takes
    origin: str = ""  # where it comes from when its words do not say it: guard, a refused call (brain.commandblocks)
    gated: bool = False  # apply: a plan that fails keeps Run off (the setup wizards: never an apply after a failed plan)


# --- what a row is ---

def _project(cp, name: str):
    return (getattr(cp, "choices", None) or {}).get(name)


def _store(cp, p) -> resume.Store | None:
    """The project's graph, as the cockpit last read it, else read now; None without one."""
    if p is None:
        return None
    st = (getattr(cp, "stores", None) or {}).get(p.name)
    if st is None:
        try:
            st = status._store(p)
        except (OSError, ValueError):
            return None
    return st


def _flat(text) -> str:
    """``text`` on one line, as it was written: the owner's own words go to a record so."""
    return " ".join(str(text or "").split())


def _seen(text) -> str:
    """``text`` on one line, to be read on a screen (brain.termtext)."""
    return termtext.visible(_flat(text))


def _detail(panel: str, ref: str, title: str) -> dict:
    return {"panel": panel, "id": ref, "title": _seen(title), "sections": [], "links": [], "actions": [],
            "refused": ""}


def _section(d: dict, heading: str, lines) -> None:
    lines = [termtext.visible(str(x)) for x in lines if x not in (None, "")]
    if lines:
        d["sections"].append((heading, lines))


def of(name: str, r: dict, cp=None, *, project=None, store=None) -> dict:
    """A row's detail (``r``: an item of ``cockpit.entries(name, panel)``). ``project`` and ``store`` default to the
    cockpit's (its ``choices`` and the graph it last read)."""
    p = project if project is not None else _project(cp, r.get("project", ""))
    st = store if store is not None else _store(cp, p)
    if name == "queue":
        d = _queue(r, p, st)
    elif name == "frontier":
        d = item(r["id"], p, st, row=r)
    elif name == "agenda":   # a task: its item, or its milestone, as the frontier and the milestones show them
        d = milestone(r["id"], p, st) if r.get("type") == "Milestone" else item(r["id"], p, st)
    elif name == "milestones":
        d = milestone(r["id"], p, st, row=r)
    elif name == "sessions":
        d = session(r, p, st, cp)
    elif name == "alerts":
        d = alert(r)
    elif name in cockpit.PLUGGED:
        d = plugged(name, r)
    elif name == "graphs":
        d = graph_row(r)
    elif name in cockpit.BOARDS:
        d = board_row(name, r)
    else:
        raise KeyError(name)
    d["refused"] = refused()
    return d


def find(panels: dict, ref: str) -> tuple[str, dict] | None:
    """The row ``ref`` names in the panels (an id, a session id or its start, an alert's key, or ``<project>/<id>``,
    which names one row when several projects hold the same id: a graph's ``notes/graph#work``): (panel, row)."""
    for name in ("queue", "frontier", "milestones", "alerts", "sessions", "agenda", "graphs", *cockpit.TABLE_BOARDS,
                 *cockpit.PLUGGED):
        for r in cockpit.entries(name, panels.get(name)):
            if (ref in (r.get("id"), r.get("key")) or (name == "sessions" and r["session_id"].startswith(ref))
                    or (name != "sessions" and ref == cockpit.row_key(name, r))):
                return name, r
    return None


# --- the queue ---

def _ddr(p, ref: str) -> dict | None:
    if p is None:
        return None
    try:
        return decisions.find(p.root, ref)[1]
    except (decisions.QueueError, OSError, ValueError):
        return None


def _titled(st: resume.Store | None, ids) -> list[str]:
    out = []
    for nid in ids or []:
        n = (st.nodes.get(nid) if st else None) or {}
        tag = f" [{n['status']}]" if n.get("status") else ""
        out.append(f"{nid}{tag}: {_flat(n.get('title'))}" if n.get("title") else str(nid))
    return out


def _queue(e: dict, p, st) -> dict:
    d = _detail("queue", e["id"], e.get("title") or e["id"])
    head = _queue_head(e)
    ddr = _ddr(p, e["id"]) if e.get("source") == "ddr" else None
    if ddr:
        _queue_ddr(d, e, p, st, ddr, head)
    else:
        _queue_ask(d, e, st, head)
    if e.get("band"):
        _queue_band(d, e)
    _section(d, f"Unblocks ({e.get('unblocks', 0)})", _titled(st, e.get("unblocked")))
    d["links"] += [{"label": f"the item {nid}", "kind": "item", "id": nid, "project": e["project"]}
                   for nid in (e.get("unblocked") or [])[:12]]
    how = [e.get("how")]
    if e.get("source") == "denial" and e["kind"] == "permission":
        how.append(f"the narrow rules proposed: brain permissions grant {e['id']} (a PR, never a direct write)")
    _section(d, "How", how)
    d["actions"] = queue_actions(e, p, ddr)
    d["source"] = e.get("source") or ""
    return d


def _queue_head(e: dict) -> list[str]:
    """A queue row's first line: its kind, project, age, whether it blocks and when it is due."""
    tag = e["kind"] + (f":{e['category']}" if e.get("category") else "")
    age = f" ({e['age_days']} d)" if e.get("age_days") is not None else ""
    return [f"{tag} in {e['project']}, since {e.get('since') or '-'}{age}"
            + (", blocking" if e.get("blocking") else "") + (f", due {e['due']}" if e.get("due") else "")]


def _queue_ddr(d: dict, e: dict, p, st, ddr: dict, head: list[str]) -> None:
    """A DDR's sections (who asked, its question, context, options, answer and links) and its links."""
    asked = ddr.get("asked") or {}
    head.append(f"asked {str(asked.get('at') or '')[:16].replace('T', ' ')} by {asked.get('by') or '?'}"
                f" via {asked.get('via') or '?'}")
    d["title"] = _seen(ddr.get("title")) or d["title"]
    _section(d, e["id"], head)
    _section(d, "Question" if decisions.kind_of(ddr) == "decision" else "What", [_flat(ddr.get("question"))])
    _section(d, "Context", [_flat(ddr.get("context"))])
    _section(d, "Blocks", [_flat(ddr.get("blocks"))])
    _section(d, "Command", [ddr.get("command", "") + (f" (in {ddr['cwd']})" if ddr.get("cwd") else "")])
    if ddr.get("command"):
        d["command"] = {"line": ddr["command"], "cwd": str(p.root / ddr["cwd"] if ddr.get("cwd") else p.root)}
    if decisions.kind_of(ddr) == "decision":
        _queue_ddr_options(d, ddr)
    _queue_ddr_answer(d, ddr)
    _queue_ddr_links(d, e, p, st, ddr)


def option_text(o: dict, mark: str = "") -> str:
    """An option on one line: its label, ``mark``, its consequences."""
    return termtext.visible(o["label"]) + mark + (f": {_seen(o['consequences'])}" if o.get("consequences") else "")


def _queue_ddr_options(d: dict, ddr: dict) -> None:
    """A decision's options, numbered, the recommended one marked, each with its consequences, then why."""
    rec = (ddr.get("recommendation") or {}).get("option")
    opts = [f"{i}. {option_text(o, ' (recommended)' if o['label'] == rec else '')}"
            for i, o in enumerate(ddr.get("options") or [], 1)]
    opts.append("Other: free text" + ("; several choices possible" if ddr.get("multi_select") else ""))
    _section(d, "Options", opts)
    _section(d, "Why the recommendation", [_flat((ddr.get("recommendation") or {}).get("why"))])


def _queue_ddr_answer(d: dict, ddr: dict) -> None:
    """A DDR's answer once it has one: what, by whom, via what and when, its notes and where it was applied."""
    ans = ddr.get("answer") or {}
    if ans:
        _section(d, f"Answer ({ddr.get('status')})", [
            f"{decisions._answer_text(ddr)}, by {ans.get('by') or '?'} via {ans.get('via') or '?'} on "
            f"{str(ans.get('at') or '')[:10]}", f"notes: {_flat(ans['notes'])}" if ans.get("notes") else "",
            f"applied in {', '.join((ddr.get('applied') or {}).get('in') or [])}" if ddr.get("applied") else ""])


def _queue_ddr_links(d: dict, e: dict, p, st, ddr: dict) -> None:
    """What a DDR links (items, specs, ADRs) as a section, and as links: its file, its specs' and ADRs' places."""
    links = ddr.get("links") or {}
    _section(d, "Linked", [f"items: {', '.join(links['items'])}" if links.get("items") else "",
                           f"specs: {', '.join(links['specs'])}" if links.get("specs") else "",
                           f"ADRs: {', '.join(links['adrs'])}" if links.get("adrs") else ""])
    f = p.root / "records" / "ddr" / f"{e['id']}.yaml"
    if f.is_file():
        d["links"].append({"label": f"the DDR {f.name}", "kind": "file", "path": str(f), "line": None})
    for s in links.get("specs") or []:
        d["links"] += _spec_links(s, p, st)
    for a in links.get("adrs") or []:
        d["links"] += _node_links(a, p, st, "ADR")


def _queue_ask(d: dict, e: dict, st, head: list[str]) -> None:
    """A row that is not a DDR: an item prop's text, a denied call's occurrences, or an ask's question."""
    _section(d, e["id"], head)
    src = e.get("source") or ""
    if src.startswith("prop:"):
        _section(d, f"The prop {src[5:]} of {e.get('item')}", [_flat(e.get("title"))])
        _section(d, "The item", _titled(st, [e.get("item")]))
    elif src == "denial":
        _section(d, "The call", [e.get("title"), e.get("detail"),
                                 f"{e.get('count', 1)} time(s), last {e.get('last') or '-'}",
                                 f"sessions: {', '.join(e.get('sessions') or []) or '-'}",
                                 f"folders: {', '.join(e.get('folders') or []) or '-'}"])
    else:
        _section(d, "Question", [e.get("title"), e.get("detail")])


def _queue_band(d: dict, e: dict) -> None:
    """The row's band and why, and what its waiting holds (each held item's priority, milestone and slip)."""
    held = [f"{h['id']} {h.get('priority') or '-'}" + (f" · {h['milestone']} p50 {h.get('p50') or '?'} · "
                                                        f"+{h['slip']:g} d per day of waiting" if h.get("milestone")
                                                        else "") for h in e.get("held") or [] if h.get("priority")
            or h.get("milestone")]
    _section(d, f"Band: {queue.BAND_NAMES.get(e['band'], e['band'])} ({e.get('band_why')})",
             [queue.explain(e), *held])


def ddr(ref: str, p, st=None) -> dict | None:
    """Any DDR of the project by its id (or a part only it has), pending or not: the detail its queue entry would
    have, with its answer when there is one; None when the project has none."""
    found = _ddr(p, ref)
    if found is None:
        return None
    e = {"id": found["id"], "kind": decisions.kind_of(found), "source": "ddr", "project": p.name,
         "title": found.get("title") or "", "since": str((found.get("asked") or {}).get("at") or "")[:10],
         "blocking": bool(found.get("blocking")), "due": found.get("due"), "unblocks": 0, "unblocked": []}
    d = _queue(e, p, st)
    d["refused"] = refused()
    return d


def commands(*texts) -> list[list[str]]:
    """The commands the owner alone runs that ``texts`` name, as words (quotes taken off): each backquoted span, or a
    text that is all a command, whose first word is ``brain`` or ``install.ps1``; else each install.ps1 named with
    its parameters. An apply (``install.ps1 -Apply``, ``--write``) comes first."""
    out: list[list[str]] = []
    for text in texts:
        text = str(text or "").strip()
        if not text:
            continue
        spans = _TICKS_RE.findall(text) or [text.split(";")[0].splitlines()[0]]
        if not any(split(s)[:1] and _RUNNABLE_RE.match(split(s)[0]) for s in spans):
            spans = [m.group(0) for m in _INSTALL_RE.finditer(text)]
        for span in spans:
            words = split(span)
            if words and _RUNNABLE_RE.match(words[0]) and words not in out:
                out.append(words)
    return sorted(out, key=lambda w: not any(x.lower() in ("-apply", "--write") for x in w))


def preview(words: list[str]) -> list[str] | None:
    """The plan of an apply, run before its confirmation: install.ps1 without -Apply (its own dry run); None for
    any other command (the confirmation shows the command itself)."""
    if re.split(r"[\\/]", words[0])[-1].lower() == "install.ps1" and any(w.lower() == "-apply" for w in words):
        return [w for w in words if w.lower() != "-apply"]
    return None


def split(text: str) -> list[str]:
    """A command's words, quoted ones kept whole ("a b" or 'a b'); backslashes kept (Windows paths)."""
    return [w[1:-1] if len(w) > 1 and w[0] == w[-1] and w[0] in "\"'" else w
            for w in re.findall(r"\"[^\"]*\"|'[^']*'|\S+", text)]


def typed(words: list[str]) -> str:
    """A command as the owner would type it: a word with a space or a quote quoted."""
    return " ".join(f'"{w}"' if not w or re.search(r"[\s\"'`;&|<>]", w) else w for w in words)


def shown(words: list[str]) -> str:
    """:func:`typed`, to be read on a screen: a character a terminal acts on written as its code."""
    return termtext.visible(typed(words))


def _brain(root, *words: str) -> list[str]:
    return ["brain", "--root", str(root), *words]


def queue_actions(e: dict, p, ddr: dict | None = None, via: str = "brain tui") -> list[Action]:
    """A queue entry's actions: answer a decision, mark an action or a permission done, apply an action's command
    (its ``command`` field, else the one its text names; ``via`` goes in the done note)."""
    root = p.root if p is not None else None
    if root is None and not str(e["id"]).startswith("perm-"):
        return []
    root_or_here = root if root is not None else HERE
    out: list[Action] = []
    kind = e["kind"]
    if ddr is not None and ddr.get("status") != "pending":
        return out  # answered already: the model in charge applies it
    if ddr is not None and decisions.kind_of(ddr) == "decision":
        out.append(Action("answer", "Answer", e["project"], e["id"], root, options=list(ddr.get("options") or []),
                          multi=bool(ddr.get("multi_select")),
                          plan=[f"records {config.name_of()}'s answer in "
                                f"{root / 'records' / 'ddr' / (e['id'] + '.yaml')}",
                                "the model in charge applies it, then brain decision ack"]))
        return out
    if ddr is not None or str(e["id"]).startswith("perm-"):
        out.append(Action("done", "Done", e["project"], e["id"], root_or_here,
                          steps=[_brain(root_or_here, "queue", "done", e["id"])], note=True,
                          plan=["a DDR: answered (done), the model in charge checks the effect and acks it" if ddr
                                else "a denied call: stamped in the ledger until it is denied again"]))
    if kind == "action" and root is not None:
        texts = ((ddr.get("question"), ddr.get("context"), ddr.get("blocks")) if ddr else (e.get("title"),))
        given = [split(ddr["command"])] if ddr and ddr.get("command") else []  # its exact command first
        where = root / ddr["cwd"] if ddr and ddr.get("cwd") else root  # an absolute cwd replaces the root
        for words in (given or commands(*texts))[:1]:
            steps = [words]
            if ddr is not None:
                steps.append(_brain(root, "queue", "done", e["id"], "--note", f"applied in {via}: {typed(words)}"))
            plan_of = preview(words)  # an install.ps1 -Apply: its plan first, then run by a window (INST-2)
            out.append(Action("apply", "Apply", e["project"], e["id"], where, steps=steps, preview=plan_of,
                              handover=plan_of is not None, line=(ddr or {}).get("command") or "",
                              origin="guard" if e.get("source") in ("denial", "guard") else "",
                              plan=[*(["a guard refused this call to a session, which wrote its command: read it whole"]
                                      if ddr and ddr.get("guard") else []),
                                    f"runs {shown(words)} in {termtext.visible(str(where))}, as {config.name_of()}",
                                    "then marks the entry done" if ddr is not None else
                                    "then the model clears the item's prop by a PR",
                                    *(["in a new window once the cockpit has closed (an install cannot replace the "
                                       "files the cockpit holds), which then relaunches brain tui"]
                                      if plan_of is not None else [])]))
    return out


def answer_steps(a: Action, choices: list[str], other: str = "", notes: str = "") -> list[list[str]]:
    """The command an answer runs: the options by label (by number when a label starts with -), the free text and
    the notes; ValueError without a choice or a free text, or with several choices for a single-choice question."""
    labels = [o["label"] for o in a.options]
    picked = [c for c in choices if c in labels]
    if not picked and not other.strip():
        raise ValueError("pick an option, or write the other answer")
    if len(picked) > 1 and not a.multi:
        raise ValueError(f"{a.ref} takes one choice")
    words = _brain(a.cwd, "decision", "answer", a.ref,
                   *(str(labels.index(c) + 1) if c.startswith("-") else c for c in picked))
    if other.strip():
        words += ["--other", _flat(other)]
    if notes.strip():
        words += ["--notes", _flat(notes)]
    return [words + ["--via", "tui", "--by", config.owner_of()]]


def done_steps(a: Action, note: str = "") -> list[list[str]]:
    return [s + (["--note", _flat(note)] if note.strip() and a.kind == "done" else []) for s in a.steps]


# --- items, milestones, sessions, alerts ---

def _anchor(anchor: str) -> tuple[str, str]:
    path, _, frag = str(anchor or "").partition("#")
    return path, frag


def _slugs(text: str) -> tuple[str, str]:
    """A heading's anchors: GitHub's (words kept, accents too, punctuation dropped) and the engine's ASCII one."""
    low = text.strip().lower()
    return re.sub(r"[^\w\- ]", "", low).replace(" ", "-"), re.sub(r"[^a-z0-9]+", "-", low).strip("-")


def anchor_line(path: Path, frag: str) -> int | None:
    """The line of the heading an anchor names: a section number (3.6), a heading's slug (or its start), ``top``."""
    if not frag or frag == "top":
        return 1
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    heads = [(i, m.group(2)) for i, line in enumerate(lines, 1) for m in [_HEADING_RE.match(line)] if m]
    if _SECTION_RE.match(frag):
        return next((i for i, text in heads if re.match(rf"^§?{re.escape(frag)}(?:[.\s]|$)", text)), None)
    want = frag.lower()
    for i, text in heads:
        if want in _slugs(text):
            return i
    return next((i for i, text in heads if len(want) >= 12 and any(s.startswith(want) for s in _slugs(text))), None)


def _file_of(rel: str, p, repo: str = "") -> Path | None:
    """A path of the project's repos: under its root, else under a sibling folder named after the repo."""
    if p is None or not rel:
        return None
    for base in (p.root, p.root.parent / repo if repo else None):
        if base is not None and (base / rel).exists():
            return base / rel
    return None


def _node_links(nid: str, p, st, what: str) -> list[dict]:
    """A node's anchor as its file at its heading; a Doc's section number (``doc:repo:path::4.6``) first, since
    GitHub's anchor drops its dots."""
    n = (st.nodes.get(nid) if st else None) or {}
    rel, frag = _anchor(n.get("anchor") or "")
    f = _file_of(rel, p)
    if f is None:
        return []
    section = nid.rpartition("::")[2] if "::" in nid else ""
    line = anchor_line(f, section) if _SECTION_RE.match(section) else None
    label = (f"{what} {rel}" + (f" §{section}" if section else "")) if n.get("type") == "Doc" else f"{what} {nid}"
    return [{"label": label, "kind": "file", "path": str(f), "line": line or anchor_line(f, frag)}]


def _spec_links(ref: str, p, st) -> list[dict]:
    """A spec reference (``spec-x``, ``spec-x 4.14``, a Doc node id) as its file at its section."""
    nid, _, section = str(ref).partition(" ")
    n = (st.nodes.get(nid) if st else None) or {}
    rel, frag = _anchor(n.get("anchor") or "")
    f = _file_of(rel, p)
    if f is None:
        return []
    frag = section.strip().lstrip("§") or frag
    return [{"label": f"spec {nid}" + (f" §{frag}" if frag and frag != "top" else ""), "kind": "file",
             "path": str(f), "line": anchor_line(f, frag)}]


def _edges(st, nid: str, kind: str, out: bool = True) -> list[str]:
    if st is None:
        return []
    return sorted({str(e["to"] if out else e["from"]) for e in st.edges
                   if e.get("type") == kind and str(e["from"] if out else e["to"]) == nid})


def pr_url(pr: str, p) -> str:
    """A ``pr`` prop as a URL: a URL as is; ``brain #85``: that repo of the project root's GitHub owner."""
    text = str(pr or "").strip()
    m = _PR_URL_RE.search(text)
    if m:
        return m.group(0)
    m = _PR_RE.match(text.split(",")[0].split(";")[0])
    if not m or p is None:
        return ""
    if str(p.root) not in _OWNERS:
        try:
            remote = subprocess.run(["git", "-C", str(p.root), "remote", "get-url", "origin"], capture_output=True,
                                    text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            remote = ""
        _OWNERS[str(p.root)] = _REPO_RE.search(remote)
    owner = _OWNERS[str(p.root)]
    return f"https://github.com/{owner.group(1)}/{m.group(1)}/pull/{m.group(2)}" if owner else ""


def item(nid: str, p, st, row: dict | None = None) -> dict:
    """An item's detail: its props, spec sections, ADRs, PR, code and tests, what it waits on, what waits on it."""
    n = (st.nodes.get(nid) if st else None) or {}
    d = _detail("frontier", nid, n.get("title") or (row or {}).get("title") or nid)
    props = dict(n.get("props") or {})
    ms = [m for m in _edges(st, nid, "part_of") if (st.nodes.get(m) or {}).get("type") == "Milestone"]
    head = [f"{n.get('type') or 'item'} {n.get('status') or '?'}, priority "
            f"{props.get('priority') or (props.get('priority_proposed', '-') + '?')}"
            + (f", milestone {', '.join(ms)}" if ms else
               f", milestone {props['milestone_proposed']}?" if props.get("milestone_proposed") else "")]
    if row and row.get("unblocks") is not None:
        head.append(f"unblocks {row['unblocks']}" + (f", idea {row['since']}" if row.get("since") else ""))
    _section(d, nid, head)
    _section(d, "Props", [f"{k}: {_flat(v)}" for k, v in props.items()])
    specs = _edges(st, nid, "specified_by")
    documented = _edges(st, nid, "documented_in")
    docs = [x for x in documented if "docs/specs/" in x]
    _section(d, "Spec", _titled(st, specs) + [f"{x.split(':', 2)[-1].replace('::', ' §')}" for x in docs])
    others = [x for x in documented if x not in docs]
    _section(d, "Docs", [f"{x.split(':', 2)[-1].replace('::', ' §')}" for x in others])
    adrs = _edges(st, nid, "decided_by")
    _section(d, "ADRs (decided_by)", _titled(st, adrs))
    pr = props.get("pr")
    _section(d, "PR", [_flat(pr)])
    _section(d, "Evidence", [graph.one_line(props.get("evidence"))])   # what proves it without a PR (brain item close)
    code = _edges(st, nid, "implemented_by")
    tests = _edges(st, nid, "tested_by")
    _section(d, "Code and tests", [*code, *tests])
    _section(d, "Waits on (depends_on, gated_by)", _titled(st, _edges(st, nid, "depends_on")
                                                       + _edges(st, nid, "gated_by")))
    down = sorted(cockpit.downstream(st).get(nid, ())) if st else []
    _section(d, "Waiting on it", _titled(st, [x for x in down if x not in ms]))
    _section(d, "Sessions", sessionwork.item_lines(nid))
    for s in specs:
        d["links"] += _spec_links(s, p, st)
    for x in docs + others:
        d["links"] += _node_links(x, p, st, "section")
    for a in adrs:
        d["links"] += _node_links(a, p, st, "ADR")
    url = pr_url(pr, p) if pr else ""
    if url:
        d["links"].append({"label": f"PR {_seen(pr)}", "kind": "url", "url": url})
    for c in code:
        parts = c.split(":", 2)
        f = _file_of(parts[2], p, parts[1]) if len(parts) == 3 else None
        if f is not None:
            d["links"].append({"label": f"code {parts[2]}", "kind": "file", "path": str(f), "line": None})
    return d


def milestone(mid: str, p, st, row: dict | None = None) -> dict:
    n = (st.nodes.get(mid) if st else None) or {}
    d = _detail("milestones", mid, n.get("title") or (row or {}).get("title") or mid)
    if row:
        _section(d, mid, [f"{row.get('done', 0)} of {row.get('items', 0)} item(s) done, "
                          f"{cockpit.bar(row.get('done', 0), row.get('items', 0))}"])
    _section(d, "Trigger", [_flat((n.get("props") or {}).get("trigger"))])
    items = st.milestone_items(mid) if st else []
    by: dict[str, list[str]] = {}
    for i in items:
        by.setdefault(st.status(i) or "?", []).append(i)
    for s in ("doing", "blocked", "todo", "done", "dropped"):
        if by.get(s):
            _section(d, f"{s} ({len(by[s])})", _titled(st, by.pop(s)))
    for s, ids in by.items():
        _section(d, f"{s} ({len(ids)})", _titled(st, ids))
    project = (row or {}).get("project") or (p.name if p is not None else "")
    d["links"] += [{"label": f"the item {i}", "kind": "item", "id": i, "project": project}
                   for i in items if st.status(i) in resume.WORK_OPEN][:12]
    return d


def _item_home(nid: str, p, st, cp) -> tuple[str, resume.Store | None]:
    """(the project, its graph) that holds an item: the row's own, else one the cockpit has read; ('', None)."""
    if st is not None and nid in st.nodes:
        return (p.name if p is not None else ""), st
    return next(((name, s) for name, s in (getattr(cp, "stores", None) or {}).items() if nid in s.nodes), ("", None))


def _item_line(nid: str, st) -> str:
    """An item as a session's detail shows it: its id, status, priority, title and what closed it."""
    n = (st.nodes.get(nid) if st else None) or {}
    if not n:
        return f"{nid} (not in a graph read here)"
    proof = graph.proof(n.get("props"))
    return _titled(st, [nid])[0] + (f"; {proof}" if proof else "")


def _session_items(d: dict, r: dict, p, st, cp) -> None:
    """The items the session worked on, by role, the DDRs its report names; for a session that started others, the items
    they worked on, by wave; a link to each item's own detail."""
    rep = sessionwork.current(sessions.read_report(r["session_id"]), str(r.get("host_id") or ""))
    for s in {id(s): s for s in (st, *(getattr(cp, "stores", None) or {}).values()) if s is not None}.values():
        rep = sessionwork.with_graph(rep, sessions.snapshot(r["session_id"]), s.nodes)
    homes = {i: _item_home(i, p, st, cp) for i in rep.get("items") or []}
    own = sessionwork.worked(rep)
    _section(d, f"Items worked on ({len(own)})", [f"{role}: {_item_line(i, homes[i][1])}" for i, role in own])
    left = [i for i in rep.get("items") or [] if i not in dict(own)]
    if isinstance(rep.get("roles"), dict):
        _section(d, "Items only mentioned", [f"{len(left)}, named by brain sessions show {r['session_id']} --json"]
                 if left else [])
    else:   # an older engine's report, which keeps no role
        _section(d, "Items named", [_item_line(i, homes[i][1]) for i in left])
    _section(d, "DDRs", rep.get("ddrs") or [])
    kids = sessionwork.family_of(r["session_id"]) if r.get("kids") else []
    homes.update({k["item"]: _item_home(k["item"], p, st, cp) for k in kids})
    for wave, rows in sessionwork.by_wave(kids, homes):
        _section(d, f"Its sessions' items, {wave}",
                 [f"{x['name']}, {x['role']}: {_item_line(x['item'], homes[x['item']][1])}" for x in rows])
    ids = dict.fromkeys([*(i for i, _ in own), *(k["item"] for k in kids)])
    d["links"] += [{"label": f"the item {i}", "kind": "item", "id": i, "project": homes[i][0]}
                   for i in ids if homes[i][1] is not None]


def _transcript(sid: str) -> Path | None:
    root = paths.projects_dir()
    return next(iter(sorted(root.glob(f"*/{sid}.jsonl"))), None) if root.is_dir() else None


def session(r: dict, p=None, st=None, cp=None) -> dict:
    """A session's detail; the items it worked on read in ``st``, else in a graph the cockpit ``cp`` has read."""
    d = _detail("sessions", r["session_id"], r.get("title") or r.get("branch") or r["session_id"])
    _section(d, r["session_id"], [f"{r['state']}, {r['project']}, last write {cockpit.ago(r.get('age_s', 0))} ago"
                                  f" ({r.get('last_write') or '-'})"])
    cost = f", ${r['cost_usd']:.2f} at API prices" if isinstance(r.get("cost_usd"), (int, float)) else ""
    _section(d, "Ids", [f"app: {r.get('host_id') or '-'} (SendMessage, the app's session tools)",
                        f"transcript: {r['session_id']} (the ledger, the records, brain sessions)",
                        f"name: {r.get('name') or '-'}; role {r.get('role') or 'solo'}"
                        + (f", parent {r['parent_name']}" if r.get("parent_name") else "")
                        + (f", children {cockpit.kids_text(r)} live" if r.get("kids") else ""),
                        f"brain sessions show {r.get('host_id') or r['session_id']}: its family and report"])
    _section(d, "Where", [f"folder: {r.get('folder') or '-'}", f"branch: {r.get('branch') or '-'}"])
    _section(d, "Model", [f"{cockpit.model_text(r)}, effort {r.get('effort') or '-'}; context "
                          f"{cockpit.context_text(r)} ({cockpit.ctx_text(r)} of its budget), output "
                          f"{cockpit.tokens(r.get('output_tokens'))}{cost}"])
    hook = plan.read(r["session_id"])
    f = _transcript(r["session_id"])
    steps = hook["steps"] if hook else (plan.Replay().steps(f) if f else [])
    mark = {"completed": "[x]", "in_progress": "[>]", "pending": "[ ]"}
    _section(d, f"Plan ({plan.label(steps) or 'none'}; from {'the hook' if hook else 'the transcript'})",
             [f"{mark.get(s['status'], '[ ]')} {i}. {s['content']}" for i, s in enumerate(steps, 1)])
    _session_items(d, r, p, st, cp)
    _section(d, "Transcript", [str(f) if f else "not on this machine"])
    if r.get("folder") and Path(r["folder"]).is_dir():
        d["links"].append({"label": "the session's folder", "kind": "file", "path": r["folder"], "line": None})
    if f:
        d["links"].append({"label": "the transcript", "kind": "file", "path": str(f), "line": None})
    return d


def plugged(name: str, r: dict) -> dict:
    """A plugged panel's row (brain.plugin_panels): its fields as its plugin gave them, and where they come from."""
    p = cockpit.PLUGGED[name]
    d = _detail(name, r.get("id", ""), cockpit.title(name))
    _section(d, r.get("id", ""), [f"{k}: {_flat(v)}" for k, v in r.items() if k not in ("id", "project")])
    _section(d, "From", [cockpit.HELP[name]["from"], f"brain {p.project} --help: the plugin's own commands"])
    return d


def graph_row(r: dict) -> dict:
    """A row of the Graphs tab (brain.graphtab): its counts, freshness, writers, regenerators and readers."""
    title, sections = graphtab.detail(r)
    d = _detail("graphs", r.get("id", ""), title)
    for heading, body in sections:
        _section(d, heading, body)
    return d


def board_row(name: str, r: dict) -> dict:
    """A board's row or node (brain.boards): the sections its module gives (a table's ``detail``, a node's own)."""
    b = cockpit.BOARDS[name]
    sections = r["detail"] if isinstance(r.get("detail"), list) else b.detail(r) if getattr(b, "detail", None) else []
    d = _detail(name, r.get("id") or r.get("key", ""), str(r.get("title") or r.get("label") or r.get("id") or ""))
    for heading, body in sections:
        _section(d, heading, body)
    _section(d, "From", [b.help["detail"].replace("{owner}", config.name_of())])
    return d


def alert(r: dict) -> dict:
    d = _detail("alerts", r.get("key", ""), r.get("message") or r.get("key", ""))
    _section(d, r.get("key", ""), [f"{r.get('level', '?')} in {r.get('project', '?')}, since "
                                   f"{str(r.get('since') or '-')[:16].replace('T', ' ')}"])
    _section(d, "Source", [f"{r.get('source') or '-'}" + (f", subject {r['subject']}" if r.get("subject") else "")])
    _section(d, "Message", [_flat(r.get("message"))])
    _section(d, "How", [f"brain alerts --project {r.get('project')}: every open alert and its history"])
    return d


# --- the text ---

def lookup(cp, ref: str) -> dict | None:
    """``brain tui --detail ID``: the row of the panels ``ref`` names, else a DDR or a graph node of a project in
    scope (an item or a milestone off the frontier, an answered DDR), else a session off the panel, an archived one
    included; None when nothing has that id."""
    found = find(cp.snapshot()["panels"], ref)
    if found is not None:
        return of(*found, cp)
    for p in cp.found:
        st = _store(cp, p)
        got = ddr(ref, p, st)
        if got is not None:
            return got
        n = (st.nodes.get(ref) if st else None) or {}
        if n.get("type") == "Milestone":
            return milestone(ref, p, st)
        if n:
            return item(ref, p, st)
    return _off_panel(cp, ref)


def _off_panel(cp, ref: str) -> dict | None:
    """The detail of a session by its app id or its name: its row of the panel, else (archived, or older than the
    panel's window) read from its own files; None when it names none, or several."""
    tree = sessions.load(briefs=False)
    hits = tree.resolve(ref)
    r = sessions.row(tree, hits[0]) if len(hits) == 1 else {}
    if not r.get("session"):
        return None
    listed = find(cp.snapshot()["panels"], r["session"])
    if listed is not None:
        return of(*listed, cp)
    last = sessions.last_seen(tree.nodes[hits[0]]) / 1000
    d = session({**r, "session_id": r["session"], "project": "off the panel", "age_s": max(0.0, time.time() - last),
                 "last_write": transcript.iso(datetime.fromtimestamp(last, timezone.utc)),
                 "folder": sessions.snapshot(r["session"]).get("folder")}, cp=cp)
    d["refused"] = refused()
    return d


def as_json(d: dict) -> str:
    from . import commandblocks
    return json.dumps({**d, "actions": [{**a.__dict__, "cwd": str(a.cwd or "")} for a in d["actions"]],
                       "blocks": commandblocks.as_data(commandblocks.of(d))},
                      ensure_ascii=False, indent=1, default=str)


def lines(d: dict, width: int = cockpit.WIDTH) -> list[str]:
    """A detail as text (``brain tui --detail ID``), each line wrapped at ``width`` (0: not wrapped)."""
    from . import cockpitwords, commandblocks
    blocks = commandblocks.of(d)
    out = [f"{d['title']}"]
    for heading, body in commandblocks.sections(d, blocks):
        out += ["", cockpitwords.head(heading)]
        for x in body:
            out += (textwrap.wrap(x, width, initial_indent="  ", subsequent_indent="    ") or ["  "]) if width else [
                f"  {x}"]
    out += commandblocks.text_lines(blocks)
    if d["links"]:
        out += ["", "Open (o in the TUI)"]
        out += ["  " + link_text(x) for x in d["links"]]
    acts = [a for a in d["actions"] if not commandblocks.why_not(a)]
    if acts:
        out += ["", "Actions (in the TUI, after a confirmation)" + (f": refused here, {d['refused']}"
                                                                     if d.get("refused") else "")]
        for a in acts:
            cmd = ("; then ".join(shown(s) for s in a.steps) if a.steps else
                   shown(_brain(a.cwd, "decision", "answer", a.ref, "<option>...", "--via", "tui", "--by",
                                config.owner_of())))
            out.append(f"  {a.label}: {cmd}" + (f" (its plan first: {shown(a.preview)})" if a.preview else ""))
    return out


def link_text(x: dict) -> str:
    if x["kind"] == "url":
        said = f"{x['label']}: {x['url']}"
    elif x["kind"] == "item":
        said = f"{x['label']} (its detail)"
    else:
        said = f"{x['label']}: {x['path']}" + (f":{x['line']}" if x.get("line") else "")
    return termtext.visible(said)


# --- opening and running ---

def opener(x: dict, env: dict | None = None) -> tuple[list[str] | None, bool]:
    """The command that opens a file link, and whether it runs in the terminal (the TUI suspends while it does):
    $EDITOR (VS Code's ``-g path:line``, vi's or nano's ``+line``), else ``code -g``, else None (the system's
    opener)."""
    env = os.environ if env is None else env
    where = x["path"] + (f":{x['line']}" if x.get("line") else "")
    editor = split(env.get("EDITOR") or "")
    if editor:
        name = Path(editor[0]).stem.lower()
        if name in GUI_EDITORS:
            return editor + ["-g", where], False
        return editor + ([f"+{x['line']}"] if x.get("line") and name in LINE_EDITORS else []) + [x["path"]], True
    code = shutil.which("code")
    return ([code, "-g", where] if code else None), False


def open_link(x: dict) -> str:
    """Open a link on the desktop: a file in the editor, a URL in the browser. What was opened, or why not."""
    if x["kind"] == "url":
        webbrowser.open(x["url"])
        return f"opened {x['url']}"
    if x["kind"] != "file":
        return ""
    cmd, terminal = opener(x)
    try:
        if cmd and terminal:
            subprocess.run(cmd)  # in the terminal: the TUI suspends around it
        elif cmd:
            subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif hasattr(os, "startfile"):
            os.startfile(x["path"])  # noqa: S606 - the system's opener for a file the cockpit names
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", x["path"]],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as exc:
        return f"could not open {x['path']}: {exc}"
    return f"opened {x['path']}" + (f" at line {x['line']}" if x.get("line") else "")


def refused(env: dict | None = None) -> str:
    """Why the actions do not run here ('' when they do): a Claude Code session's shell sets CLAUDECODE
    (brain.gestures.lock_marker). Under config.json guards.gestures_session_markers (off by default), any agent marker
    (brain.gestures.MARKER_NAMES: CLAUDECODE, CLAUDE_CODE_ENTRYPOINT, the brain's own agents' BRAIN_AGENT_SESSION, the
    variables Claude Code sets for each session), so that a session that clears one still has another; the owner
    guard refuses clearing them under guards.gestures_wide. A night's session is refused by its own marker
    (brain.nightmark), whatever that setting says."""
    from . import gestures, nightmark
    var = gestures.lock_marker(os.environ if env is None else env)
    return (f"the actions are {config.name_of()}'s: not from a Claude Code session's shell ({var} is set)"
            if var else nightmark.refusal("the owner's action", env))


def script_argv(script: Path, args: list[str]) -> list[str]:
    """The process that runs a script: PowerShell for a .ps1, sh for a .sh, else the file itself."""
    if script.suffix.lower() == ".ps1":
        shell = "powershell" if os.name == "nt" else "pwsh"
        return [shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script), *args]
    return ["sh", str(script), *args] if script.suffix.lower() == ".sh" else [str(script), *args]


def argv(words: list[str], cwd: Path | None) -> list[str]:
    """The process a command's words start: brain with this interpreter (the TUI's own brain), else the script
    :func:`script_of` finds, PowerShell running a .ps1."""
    if words[0] == "brain":
        return [sys.executable, "-m", "brain", *words[1:]]
    return script_argv(script_of(words[0], cwd), words[1:])


def script_of(head: str, cwd: Path | None) -> Path:
    """The installer a command's first word names: the brain's declared one (config.json engine.installer, from the
    brain's root ``cwd``), else install.ps1 from the project's root (else the personal brain's); ValueError for
    anything else."""
    declared = update.installer(cwd) if cwd else None
    if declared and (cwd / head).resolve() == declared.resolve():
        return declared
    if _RUNNABLE_RE.match(head):
        script = next((f for f in ((cwd / "install.ps1") if cwd else None, HERE / "install.ps1")
                       if f is not None and f.is_file()), None)
        if script is None:
            raise ValueError("install.ps1 not found in the project's root nor in the personal brain")
        return script
    raise ValueError(f"{head}: the cockpit runs brain, install.ps1 and the brain's declared installer only")


def limit(words: list[str], cwd: Path | None) -> float:
    """The seconds :func:`run` gives a command: TIMEOUT_S, and for the ``-Apply`` of a brain's installer, which ends
    with brain release verify (install.ps1's Update-Proof), the limits of that command's own checks more
    (brain.releasestatus.checks: a brain's tests may take an hour), less the tests' with ``-NoTests``. Checks that
    cannot be read leave TIMEOUT_S: the owner said y, the command runs."""
    try:
        root = _verified(words, cwd)
        if root is None:
            return TIMEOUT_S
        from . import releasestatus
        tests = "-notests" not in {w.lower() for w in words}
        return TIMEOUT_S + sum(seconds for *_, seconds in releasestatus.checks(root, tests=tests))
    except Exception:  # noqa: BLE001  (a config, a path or a check that raises: never the Apply's failure)
        return TIMEOUT_S


def _verified(words: list[str], cwd: Path | None) -> Path | None:
    """The brain a command ends by verifying, None when it verifies none: only a brain's installer does (its own, the
    personal brain's install.ps1, the engine's), with -Apply and without -SkipCommand. Found as the installer finds it:
    -Personal, else the brain it is the own installer of (:func:`_owner`: such a script passes its brain as -Personal;
    the engine's, declared directly, passes none), $BRAIN_PERSONAL, the pointer, the folder it runs in; the first that
    holds a config.json, its main checkout when that is a worktree."""
    flags = {w.lower() for w in words[1:]}
    if words[0] == "brain" or "-apply" not in flags or "-skipcommand" in flags:
        return None
    script, here = script_of(words[0], cwd).resolve(), cwd or Path.cwd()
    engine = script.parent.name == "installer" and (script.parents[1] / "src" / "brain" / "__init__.py").is_file()
    own = None if engine else _owner(script) or (HERE if (HERE / "install.ps1").resolve() == script else None)
    declared = update.installer(here)
    if own is None and not engine:
        if not (declared and declared.resolve() == script):
            return None   # a project's own script
        own = config.load(here).root   # kept outside the brain that declares it
    named = _value(words, "-personal")
    env = os.environ.get("BRAIN_PERSONAL")
    roots = [here / Path(named).expanduser()] if named else \
        [own, here / Path(env).expanduser() if env else None, paths.pointer_root(), here]
    root = next((r for r in roots if r is not None and (r / "config.json").is_file()), None)
    if root is None:
        return None   # no personal brain, or a -Personal the installer refuses
    from . import actions
    common = actions.git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return Path(common).parent if common else root


def _owner(script: Path) -> Path | None:
    """The brain ``script`` is the own installer of: the folder above it whose config.json names it (engine.installer;
    install.ps1 beside it when that names none), None for a project's. Read from these files alone: config.load reads
    $BRAIN_CONFIG, $CLAUDE_BRAIN_DIR and $BRAIN_PERSONAL first, another brain's than the folder's."""
    for folder in script.parents:
        file = folder / config.FILE
        engine = config._read(file).data.get("engine") if file.is_file() else None
        name = (engine.get("installer") or "install.ps1") if isinstance(engine, dict) else None
        if isinstance(name, str) and (folder / name).resolve() == script:
            return folder
    return None


def _value(words: list[str], name: str) -> str:
    """The value PowerShell gives the parameter ``name`` (lower case): ``-Personal X`` or ``-Personal:X``, else ''."""
    for word, after in zip(words, [*words[1:], ""]):
        if word.lower() == name:
            return after
        if word.lower().startswith(name + ":"):
            return word[len(name) + 1:] or after
    return ""


def log(row: dict) -> Path:
    d = paths.ledger_dir()
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"{LOG}-{row['at'][:7]}.jsonl"
    timing.append(f, row)
    return f


TTY_NOTE = "run in a terminal of its own: its output is not kept"


def run(a: Action, steps: list[list[str]], runner=None, env: dict | None = None, tty: bool = False) -> list[dict]:
    """Run an action's steps in order (the next one only when the last exited 0), each logged as the owner's action;
    each step's {command, exit, seconds, output}. Refused in a Claude Code session's shell (``env``: os.environ).
    ``runner``: in subprocess.run's place (brain.runstream's reads the output as it comes). ``tty``: the action's own
    first step keeps this terminal, for a question or a password, and what it prints is neither read nor logged."""
    why = refused(env)
    if why:
        raise PermissionError(why)
    runner = runner or subprocess.run
    pkg = str(Path(__file__).resolve().parents[1])  # the child imports this brain, installed or not
    child = {**os.environ, "PYTHONIOENCODING": "utf-8",
             "PYTHONPATH": os.pathsep.join(x for x in (pkg, os.environ.get("PYTHONPATH")) if x)}
    out = []
    for i, words in enumerate(steps):
        own = tty and not i
        start, t0 = transcript.iso(datetime.now(timezone.utc)), time.monotonic()
        try:
            how = {} if own else {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace",
                                  "stdin": subprocess.DEVNULL, "timeout": limit(words, a.cwd)}
            proc = runner(argv(words, a.cwd), cwd=str(a.cwd) if a.cwd else None, env=child, **how)
            code = proc.returncode
            text = TTY_NOTE if own else ((proc.stdout or "") + (proc.stderr or "")).strip()
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            code, text = None, f"{type(exc).__name__}: {exc}"
        text, _ = secretscan.clean_text(text)
        res = {"command": shown(words), "exit": code, "seconds": round(time.monotonic() - t0, 2), "output": text}
        log({"at": start, "event": "tui-action", "action": a.kind, "by": config.owner_of(), "via": "tui",
             "project": a.project,
             "id": a.ref, "command": res["command"], "cwd": str(a.cwd or ""), "exit": code,
             "seconds": res["seconds"], "output": text[-OUTPUT_MAX:]})
        out.append(res)
        if code != 0:
            break
    return out


def summary(results: list[dict]) -> str:
    """One line per step: its exit and the end of its output."""
    return "\n".join(f"{'ok' if r['exit'] == 0 else 'failed (exit ' + str(r['exit']) + ')'}: {r['command']}"
                     + (f"\n{_tail(r['output'])}" if r["output"] else "") for r in results)


def _tail(text: str, n: int = 6) -> str:
    return "\n".join(text.splitlines()[-n:])


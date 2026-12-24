"""The owner's weekly review (wi-brain-life-review, spec-brain-career-life 5.7: GTD's « reflect » step): what is stuck
or late among the owner's tasks, read at zero token on top of the agenda over seven days (brain.agenda), writing
nothing. ``brain agenda --review`` prints it.

**What it lists.**

- **the inbox**: the notes that wait in the notes home's ``inbox/`` (brain.knowledge), by name;
- **overdue**: the tasks whose due day is past, as ``brain agenda --week`` lists them;
- **goals with no next action**: a goal is an open milestone that is the owner's (brain.tasks ``is_task``). It has a
  next action when one open work item part of it, through its sub-milestones, can move: it waits on no one, is not
  blocked and, not started, is behind no item that is not done. One planned for later counts. The items read are those
  of the goal's own project, the ones a session is not shown (brain.agenda ``split``) included: such an item makes no
  goal look stuck;
- **waiting for more than seven days**: a task whose ``waiting_for`` said the same in the commit its store was at then
  (git, first parents). The younger ones are counted. Where git cannot tell (:func:`waits_on`: no repository, a store
  git ignores or that has moved since, a shallow clone, a version that does not parse; a wait not committed yet), each
  is listed with its age said unknown, never taken for a recent one;
- **the icebox's turn**, once a month: the tasks put aside (status ``deferred``) are listed by a review made in the
  first seven days of a month, so that a weekly one meets them once; the rest of the time they are counted.

The week ahead is counted, for ``brain agenda --week`` to list.

**Who sees what (LIFE-3).** The projects are the agenda's: an agent's session reads no project of the personal sphere
but its own. The inbox is the owner's: a session reads it from a project of that sphere only.

**What an agent may do with it.** Propose, on the owner's yes: one pull request, :data:`PROPOSALS` proposals at most, so
that reading them stays a review. It never ticks a task, moves a date or drops anything (``brain task`` refuses itself
in an agent's session). The review only says so: it starts nothing.
"""

from __future__ import annotations

import contextlib
import fnmatch
import os
import stat
import subprocess
from collections.abc import Iterable
from datetime import date, timedelta
from pathlib import Path

import yaml

from . import agenda, config, gestures, graph, knowledge, projects, resume, scopes, tasks

V = 1
WAIT_DAYS = 7       # a wait older than this is listed
TURN_DAYS = 7       # the icebox's monthly turn: the first days of a month, one weekly review among them
PROPOSALS = 5       # what an agent may propose at once
NAMED = 5           # the inbox's notes a line names
DEFERRED = "deferred"
AHEAD = ("due", "scheduled", "next")
GIT_TIMEOUT = 60


# --- how long a task has waited -------------------------------------------------------------------------------------

def _git(cwd: Path, *args: str) -> str | None:
    """git's output, '' when a search found nothing (exit 1 and no error), None when it failed."""
    try:
        r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=GIT_TIMEOUT, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode:
        return "" if r.returncode == 1 and not r.stderr.strip() else None
    return r.stdout


def _tracked(store: Path, commit: str) -> bool:
    """Whether ``commit`` holds the store's nodes: not when git ignores the store, nor before it was moved there."""
    return bool(_git(store, "ls-tree", "--name-only", commit, "--", "nodes"))


def waits_on(store: Path, day: date) -> dict[str, str] | None:
    """{id: its ``waiting_for``} as ``store`` was committed at the end of ``day`` (first parents, local time): empty when
    the repository's whole history is later, None when git cannot tell: no repository, a shallow clone, a store that
    commit does not hold (ignored, moved since), a version that does not parse, an error."""
    commit = _git(store, "log", "--first-parent", "-1", "--no-show-signature",
                  f"--before={day.isoformat()}T23:59:59", "--format=%H", "HEAD", "--")
    if commit is None or not _tracked(store, commit.strip() or "HEAD"):
        return None
    sha = commit.strip()
    if not sha:
        return {} if (_git(store, "rev-parse", "--is-shallow-repository") or "").strip() == "false" else None
    return _held_at(store, sha)


def _held_at(store: Path, sha: str) -> dict[str, str] | None:
    """{id: its ``waiting_for``} in the store as ``sha`` holds it, None when git or a file of it cannot be read."""
    # the flags: whatever the user's git configuration says of colours and paths
    found = _git(store, "grep", "--no-color", "--no-full-name", "-l", "-z", "-e", "waiting_for", sha, "--", "nodes")
    if found is None:
        return None
    out: dict[str, str] = {}
    for name in filter(None, found.split("\0")):   # « <sha>:nodes/x.yaml », relative to the store
        text = _git(store, "show", f"{sha}:./{name.partition(':')[2]}")
        waits = None if text is None else _waits(text)
        if waits is None:
            return None
        out.update(waits)
    return out


def _waits(text: str) -> dict[str, str] | None:
    """{id: its ``waiting_for``} of one node file, None for a version that does not parse (PyYAML raises a plain
    ValueError on a day of no calendar)."""
    try:
        nodes = graph.load_yaml(text)
    except (yaml.YAMLError, ValueError):
        return None
    found = [n for n in nodes if isinstance(n, dict) and n.get("id")] if isinstance(nodes, list) else []
    return {str(n["id"]): agenda._text(agenda._props(n).get("waiting_for")) for n in found}


def _waiting(read: agenda.Read) -> list[dict]:
    """The tasks and goals that wait on someone, each with ``old``: True beyond :data:`WAIT_DAYS`, False for a younger
    wait, None when git cannot tell. A goal with no date has no row on the agenda: it is here all the same."""
    rows = {r["id"]: r for r in read.rows}
    mine = [rows.get(str(n["id"])) or agenda._row(n, "waiting", None, read.first)
            for n in agenda.open_tasks(read.store.nodes.values(), read.cat, read.project.lifecycle)
            if agenda._text(agenda._props(n).get("waiting_for"))]
    if not mine:
        return []
    # each id with what its own store said then and says in its last commit, the last store's as the graph
    said: dict[str, tuple[dict[str, str] | None, dict[str, str] | None]] = {}
    for store in read.project.stores:
        if (store / "nodes").is_dir():
            both = waits_on(store, read.first - timedelta(days=WAIT_DAYS + 1)), _held_at(store, "HEAD")
            said.update(dict.fromkeys(graph.node_index(store), both))
    out = [{**r, "old": _old(*said.get(r["id"], (None, None)), r)} for r in mine]
    return sorted(out, key=lambda r: (r["day"] or "9999", r["priority"] or "P9", r["id"]))


def _old(then: dict[str, str] | None, now: dict[str, str] | None, r: dict) -> bool | None:
    """True when the store said the same ``then``; False when only its last commit does; None when git cannot tell, a
    wait no commit holds (brain task writes and commits nothing) included: it may be as old as the file."""
    if then is None or now is None:
        return None
    if then.get(r["id"]) == r["waiting_for"]:
        return True
    return False if now.get(r["id"]) == r["waiting_for"] else None


# --- one project ----------------------------------------------------------------------------------------------------

def _goals(read: agenda.Read) -> list[dict]:
    """The open goals none of whose open items can move, each with how many it holds (``open_items``)."""
    st, out = resume.Store({**read.store.nodes, **read.hidden}, read.store.edges), []
    for g in agenda.open_tasks(read.store.nodes.values(), read.cat, read.project.lifecycle):
        if g.get("type") != "Milestone":
            continue
        mine = [st.nodes[i] for i in st.milestone_items(g["id"]) if st.status(i) in tasks.OPEN]
        held = agenda._held(mine, st, read.elsewhere)
        if all(agenda._stopped(n, n["id"] in held) for n in mine):
            bucket, day = agenda.place(g, read.first, read.first)
            out.append({**agenda._row(g, bucket or "later", day, read.first), "open_items": len(mine)})
    return sorted(out, key=lambda r: (r["day"] or "9999", r["priority"] or "P9", r["id"]))


def _iced(read: agenda.Read) -> list[dict]:
    """The owner's tasks and goals put aside."""
    found = [n for n in read.store.nodes.values() if n.get("status") == DEFERRED
             and tasks.is_task(n, read.cat, read.project.lifecycle)]
    return [agenda._row(n, "later", None, read.first) for n in sorted(found, key=lambda n: str(n["id"]))]


def part(read: agenda.Read) -> dict:
    """What the review adds to a project of the agenda."""
    return {"goals": _goals(read), "waiting": _waiting(read), "icebox": _iced(read)}


# --- the inbox ------------------------------------------------------------------------------------------------------

def _reads_inbox(root: Path | None) -> bool:
    """The owner's own terminal, or a session whose project is in the personal sphere for certain: a scope tree that is
    not read grants nothing."""
    if not gestures.agent_session():
        return True
    from . import workspace
    here = workspace.session_project(Path.cwd())
    return here is not None and scopes.in_personal(scopes.load(root), here.name)


def inbox(root: Path | None) -> dict:
    """The notes home's inbox: ``{state, notes}``. ``state``: ``read`` (a notes home with no inbox folder holds no
    note), ``none`` (the brain has no notes home), ``away`` (not on this machine), ``unread`` (the folder, or one inside
    it, cannot be read) or ``unseen`` (an agent's session of another sphere, whatever there is)."""
    if not _reads_inbox(root):
        return {"state": "unseen", "notes": []}
    home = knowledge.home(config.load(root))
    if home is None or not home.is_dir():
        return {"state": "none" if home is None else "away", "notes": []}
    try:
        return {"state": "read", "notes": sorted(_notes(home / "inbox"))}
    except OSError:
        return {"state": "unread", "notes": []}


def _notes(box: Path) -> list[str]:
    """The notes under ``box``, no symbolic link among them; OSError when a folder of it cannot be read, or lists what
    it does not let see."""
    def stop(exc: OSError) -> None:   # os.walk passes over what it cannot list, as Path.rglob does
        if not isinstance(exc, FileNotFoundError):
            raise exc
    out = []
    for f in [Path(at) / name for at, _, names in os.walk(box, onerror=stop) for name in fnmatch.filter(names, "*.md")]:
        with contextlib.suppress(FileNotFoundError):   # sorted since it was listed
            out += [f.relative_to(box).as_posix()] if stat.S_ISREG(f.lstat().st_mode) else []
    return out


# --- the review -----------------------------------------------------------------------------------------------------

def collect(projs: Iterable[projects.Project], root: Path | None = None, first: date | None = None) -> dict:
    """The review of ``projs`` on ``first`` (today): the agenda's document over seven days, each project with its
    ``goals`` (no next action), its ``waiting`` rows (``old``) and its ``icebox``, then the ``inbox`` and whether the
    icebox has its ``turn``."""
    first = first or agenda.today()
    doc = agenda.collect(projs, root, agenda.WEEK, first=first, more=part)
    doc["projects"] = [{"goals": [], "waiting": [], "icebox": [], **p} for p in doc["projects"]]   # one not read too
    return {**doc, "review": V, "inbox": inbox(root), "turn": first.day <= TURN_DAYS}


def _parts(p: dict, turn: bool) -> list[tuple[str, str, list[dict]]]:
    """(its count's words, its heading, its rows) of what the review lists of a project, the empty ones left out."""
    waiting, late = p.get("waiting", []), f"waiting for more than {WAIT_DAYS} days"
    found = [("overdue", "overdue", [r for r in p["rows"] if r["bucket"] == "overdue"]),
             ("goal(s) with no next action", "goals with no next action", p.get("goals", [])),
             (late, late, [r for r in waiting if r["old"]]),
             ("waiting since an unknown day", "waiting since an unknown day (not committed, or no history to read)",
              [r for r in waiting if r["old"] is None]),
             ("in the icebox", "in the icebox, its turn this month (thaw, keep or drop)",
              p.get("icebox", []) if turn else [])]
    return [x for x in found if x[2]]


def _line(r: dict, width: int) -> str:
    if "open_items" in r:
        n = r["open_items"]
        why = f"its {n} open item(s) wait or are blocked" if n else "no open item"
        r = {**r, "title": f"{r['title']} ({why})"}
    return agenda._line({**r, "day": r["day"] or "no date"}, "    ", width)


def _project_lines(p: dict, turn: bool, width: int) -> list[str]:
    """One project's part, [] when it has nothing to say."""
    out = []
    for _, heading, rows in _parts(p, turn):
        out += [f"  {heading}:", *(_line(r, width) for r in rows)]
    young = sum(r["old"] is False for r in p.get("waiting", []))
    iced = 0 if turn else len(p.get("icebox", []))
    also = [f"{young} waiting for {WAIT_DAYS} days or less"] if young else []
    also += [f"{iced} in the icebox (its turn: the first {TURN_DAYS} days of a month)"] if iced else []
    out += [f"  not listed: {', '.join(also)}"] if also else []
    out += agenda.gaps(p)
    if not out and not p["error"]:
        return []
    return ["", f"{p['sphere']} / {p['project']}:{' ' + p['error'] if p['error'] else ''}", *out]


def _inbox_line(box: dict) -> str:
    notes = box["notes"]
    more = f" and {len(notes) - NAMED} more" if len(notes) > NAMED else ""
    said = {"unseen": f"{config.name_of()}'s, not read in this session", "none": "this brain has no notes home",
            "away": "the notes home is not on this machine", "unread": "it cannot be read, its notes are unknown",
            "read": f"{len(notes)} note(s) to sort: {', '.join(notes[:NAMED])}{more}" if notes else "empty"}
    return f"inbox: {said[box['state']]}"


def lines(doc: dict, width: int = agenda.WIDTH) -> list[str]:
    """The text ``brain agenda --review`` prints: the totals, the inbox, each project with something to say, then the
    week ahead."""
    ps, away = doc["projects"], _away(doc["projects"])
    out = [f"review {doc['from']}: {_total(ps, doc['turn'])}", _inbox_line(doc["inbox"])]
    for p in (p for s in agenda.spheres(doc) for p in s["projects"] if p["project"] not in sum(away.values(), [])):
        out += _project_lines(p, doc["turn"], width)
    ahead = agenda.said(agenda.counts(r for p in ps for r in p["rows"]), AHEAD)
    out += ["", f"the week to {doc['to']}: {ahead or 'nothing due or scheduled, no next action'} (brain agenda --week)"]
    if any(p.get("goals") for p in ps):
        out.append(f"an agent proposes next actions for these goals only when you ask it to: {PROPOSALS} at most, in "
                   "one pull request")
    return out + [f"{why}: {', '.join(names)}" for why, names in away.items()]


def _away(ps: list[dict]) -> dict[str, list[str]]:
    """{why: the projects} not here at all or with no graph to read, among several: named on the last lines."""
    found = {why: [p["project"] for p in ps if p["error"] == why and not p["left_out"]] for why in agenda.AWAY}
    return {why: names for why, names in found.items() if names and len(ps) > 1}


def _total(ps: list[dict], turn: bool) -> str:
    """What the review lists, counted; and how many projects it could not read, so that nothing found is not taken for
    nothing there."""
    total: dict[str, int] = {}
    for words, _, rows in (x for p in ps for x in _parts(p, turn)):
        total[words] = total.get(words, 0) + len(rows)
    found = ", ".join(f"{n} {words}" for words, n in total.items()) or "nothing late or stuck"
    unread = sum(bool(p["error"]) for p in ps)
    return found + (f"; {unread} project(s) not read" if unread else "")

"""The owner's weekly review (wi-brain-life-review, spec-brain-career-life 5.7: GTD's « reflect » step): what is stuck
or late among the owner's tasks, read at zero token on top of the agenda over seven days (brain.agenda), writing
nothing. ``brain agenda --review`` prints it.

**What it lists.**

- **the inbox**: the notes that wait in the notes home's ``inbox/`` (brain.knowledge), by name;
- **overdue**: the tasks whose due day is past, as ``brain agenda --week`` lists them;
- **goals with no next action**: a goal is an open milestone that is the owner's (brain.tasks ``is_task``). It has a
  next action when one open work item part of it, through its sub-milestones, can move: it waits on no one, is not
  blocked and, not started, is behind no item that is not done. One planned for later counts. The items read are those
  of the goal's own project;
- **waiting for more than seven days**: a task whose ``waiting_for`` said the same in the commit its store was at then
  (git, first parents). The younger ones are counted. Where git cannot tell (no repository, a shallow clone), each is
  listed with its age said unknown, never taken for a recent one;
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

import subprocess
from collections.abc import Iterable
from datetime import date, timedelta
from pathlib import Path

import yaml

from . import agenda, config, gestures, graph, knowledge, projects, scopes, tasks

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


def waits_on(store: Path, day: date) -> dict[str, str] | None:
    """{id: its ``waiting_for``} as ``store`` was committed at the end of ``day`` (first parents, local time): empty
    when its history starts later, None when git cannot tell (no repository, a shallow clone, an error)."""
    commit = _git(store, "log", "--first-parent", "-1", f"--before={day.isoformat()}T23:59:59", "--format=%H",
                  "HEAD", "--")
    if commit is None:
        return None
    sha = commit.strip()
    if not sha:
        return {} if (_git(store, "rev-parse", "--is-shallow-repository") or "").strip() == "false" else None
    found = _git(store, "grep", "-l", "-z", "-e", "waiting_for", sha, "--", "nodes")
    if found is None:
        return None
    out: dict[str, str] = {}
    for name in filter(None, found.split("\0")):   # « <sha>:nodes/x.yaml », relative to the store
        text = _git(store, "show", f"{sha}:./{name.partition(':')[2]}")
        if text is None:
            return None
        out.update(_waits(text))
    return out


def _waits(text: str) -> dict[str, str]:
    """{id: its ``waiting_for``} of one node file; {} for a version that does not parse."""
    try:
        nodes = graph.load_yaml(text)
    except yaml.YAMLError:
        return {}
    found = [n for n in nodes if isinstance(n, dict) and n.get("id")] if isinstance(nodes, list) else []
    return {str(n["id"]): agenda._text(agenda._props(n).get("waiting_for")) for n in found}


def _waiting(read: agenda.Read) -> list[dict]:
    """The rows that wait on someone, each with ``old``: True beyond :data:`WAIT_DAYS`, False for a younger wait, None
    when git cannot tell."""
    mine = [r for r in read.rows if r["waiting_for"]]
    if not mine:
        return []
    then, blind = {}, False
    for store in read.project.stores:
        if (store / "nodes").is_dir():
            found = waits_on(store, read.first - timedelta(days=WAIT_DAYS + 1))
            blind = blind or found is None
            then.update(found or {})
    return [{**r, "old": True if then.get(r["id"]) == r["waiting_for"] else None if blind else False} for r in mine]


# --- one project ----------------------------------------------------------------------------------------------------

def _goals(read: agenda.Read) -> list[dict]:
    """The open goals none of whose open items can move, each with how many it holds (``open_items``)."""
    st, out = read.store, []
    for g in agenda.open_tasks(st.nodes.values(), read.cat, read.project.lifecycle):
        if g.get("type") != "Milestone" or g.get("status") == DEFERRED:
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
    if not gestures.agent_session():
        return True
    from . import workspace
    here = workspace.session_project(Path.cwd())
    return here is not None and here.name in scopes.personal_sphere(root).names


def inbox(root: Path | None) -> dict:
    """The notes home's inbox: ``{state, notes}``. ``state``: ``read``, ``none`` (the brain has no notes home),
    ``away`` (not on this machine) or ``unseen`` (an agent's session of another sphere, whatever there is)."""
    if not _reads_inbox(root):
        return {"state": "unseen", "notes": []}
    home = knowledge.home(config.load(root))
    if home is None or not home.is_dir():
        return {"state": "none" if home is None else "away", "notes": []}
    box = home / "inbox"
    return {"state": "read", "notes": sorted(f.relative_to(box).as_posix() for f in box.rglob("*.md")
                                             if f.is_file() and not f.is_symlink())}


# --- the review -----------------------------------------------------------------------------------------------------

def collect(projs: Iterable[projects.Project], root: Path | None = None, first: date | None = None) -> dict:
    """The review of ``projs`` on ``first`` (today): the agenda's document over seven days, each project with its
    ``goals`` (no next action), its ``waiting`` rows (``old``) and its ``icebox``, then the ``inbox`` and whether the
    icebox has its ``turn``."""
    first = first or agenda.today()
    doc = agenda.collect(projs, root, agenda.WEEK, first=first, more=part)
    return {**doc, "review": V, "inbox": inbox(root), "turn": first.day <= TURN_DAYS}


def _parts(p: dict, turn: bool) -> list[tuple[str, str, list[dict]]]:
    """(its count's words, its heading, its rows) of what the review lists of a project, the empty ones left out."""
    waiting, late = p.get("waiting", []), f"waiting for more than {WAIT_DAYS} days"
    found = [("overdue", "overdue", [r for r in p["rows"] if r["bucket"] == "overdue"]),
             ("goal(s) with no next action", "goals with no next action", p.get("goals", [])),
             (late, late, [r for r in waiting if r["old"]]),
             ("waiting since an unknown day", "waiting since an unknown day (no git history to read)",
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
            "away": "the notes home is not on this machine",
            "read": f"{len(notes)} note(s) to sort: {', '.join(notes[:NAMED])}{more}" if notes else "empty"}
    return f"inbox: {said[box['state']]}"


def lines(doc: dict, width: int = agenda.WIDTH) -> list[str]:
    """The text ``brain agenda --review`` prints: the totals, the inbox, each project with something to say, then the
    week ahead."""
    ps, turn = doc["projects"], doc["turn"]
    total: dict[str, int] = {}
    for p in ps:
        for words, _, rows in _parts(p, turn):
            total[words] = total.get(words, 0) + len(rows)
    found = ", ".join(f"{n} {words}" for words, n in total.items())
    out = [f"review {doc['from']}: {found or 'nothing late or stuck'}", _inbox_line(doc["inbox"])]
    away = {why: [p["project"] for p in ps if len(ps) > 1 and p["error"] == why and not p["left_out"]]
            for why in agenda.AWAY}
    for p in (p for s in agenda.spheres(doc) for p in s["projects"]):
        if not any(p["project"] in names for names in away.values()):
            out += _project_lines(p, turn, width)
    ahead = agenda.said(agenda.counts(r for p in ps for r in p["rows"]), AHEAD)
    out += ["", f"the week to {doc['to']}: {ahead or 'nothing due or scheduled, no next action'} (brain agenda --week)"]
    if any(p.get("goals") for p in ps):
        out.append(f"an agent proposes next actions for these goals only when you ask it to: {PROPOSALS} at most, in "
                   "one pull request")
    return out + [f"{why}: {', '.join(names)}" for why, names in away.items() if names]

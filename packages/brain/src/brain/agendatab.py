"""The cockpit's Agenda tab (wi-brain-life-agenda, spec-brain-career-life 5.6): one row per open task of the scope's
projects, by sphere, from brain.agenda. The standard library and brain only: brain.cockpit reads the rows when a graph
file or the day changes and at each probe, brain.tui draws them, brain.detail shows a row's item.

By default the tab lists what ``brain today`` lists (overdue, due, scheduled, the next actions); its filters show the
rest (``bucket``) or one sphere (``sphere``). A filter hides rows, never counts: the heading, the tab's count and the
scope selector's count every sphere (SCOPE-1). The selector's counts (:func:`label`) are the tasks overdue or due today.
"""

from __future__ import annotations

from . import agenda

ALL = "all"
SHOWN = "listed"   # the filter's default: the buckets the commands list
COLUMNS = ("When", "Sphere", "Project", "Day", "P", "Area", "Title", "Id")
EXTRA_COLUMNS = ("Context", "Waiting for", "Every", "Due", "Scheduled", "Start")
SORTS = ("when", "day", "sphere", "area", "priority", "project")
FILTERS = {"bucket": (SHOWN, ALL, *agenda.BUCKETS), "sphere": (ALL,)}   # a sphere: any the panel holds
SORT_COLUMNS = {"When": "when", "Day": "day", "Sphere": "sphere", "Area": "area", "P": "priority", "Project": "project"}
STYLES = {"overdue": "bold red", "due": "yellow", "scheduled": "cyan", "waiting": "dim", "held": "dim", "later": "dim"}
CARD_TASKS = 3


def _priority(r: dict) -> str:
    return r["priority"] if r["priority"] in agenda.PRIORITIES else "P9"


SORT_KEYS = {"when": agenda.order,
             "day": lambda r: (r["day"] or "9999", agenda.order(r)),
             "sphere": lambda r: (r["sphere"], agenda.order(r)),
             "area": lambda r: (not r["area"], r["area"], agenda.order(r)),
             "priority": lambda r: (_priority(r), agenda.order(r)),
             "project": lambda r: (r["project"], agenda.order(r))}


def panel(doc: dict) -> dict:
    """The panel's data from brain.agenda's document: each row with its sphere."""
    return {**doc, "projects": [{**p, "rows": [{**r, "sphere": p["sphere"]} for r in p["rows"]]}
                                for p in doc["projects"]]}


def rows(data: dict | None) -> list[dict]:
    return [r for p in (data or {}).get("projects") or [] for r in p.get("rows") or []]


def keep(r: dict, v: dict) -> bool:
    """Whether a view's filters keep a row."""
    listed = r["bucket"] in agenda.LISTED if v["bucket"] == SHOWN else v["bucket"] in (ALL, r["bucket"])
    return listed and v["sphere"] in (ALL, r["sphere"])


def haystack(r: dict) -> str:
    return " ".join([*(r[k] for k in ("bucket", "sphere", "project", "day", "priority", "area", "title", "id",
                                      "waiting_for")), *r["context"]]).lower()


def cells(r: dict) -> tuple[str, ...]:
    """A row's cells: ``COLUMNS``, then ``EXTRA_COLUMNS``."""
    late = f" ({r['late_days']} d late)" if r["late_days"] else ""
    return (r["bucket"], r["sphere"], r["project"], (r["day"] or "-") + late, r["priority"] or "-", r["area"] or "-",
            r["title"], r["id"], " ".join(r["context"]) or "-",
            *(r[k] or "-" for k in ("waiting_for", "every", "due", "scheduled", "start")))


def due(data: dict | None) -> int:
    """The tasks overdue or due today, every sphere."""
    return sum(r["bucket"] in agenda.DUE for r in rows(data))


def heading(data: dict | None, title: str) -> str:
    """The title with its counts, then each sphere's due ones when the scope holds several; a store not read is said."""
    if not data:
        return f"{title}: not read yet"
    text = f"{title} ({agenda.said(agenda.counts(rows(data)), agenda.BUCKETS) or 'no task'})"
    groups = [s for s in agenda.spheres(data) if any(s["counts"].values())]
    if len(groups) > 1:
        text += " · " + ", ".join(f"{s['sphere']}: {sum(s['counts'][b] for b in agenda.DUE)} due" for s in groups)
    return text + "".join(f" · {x}" for x in notes(data))


def notes(data: dict) -> list[str]:
    """What the rows do not show: the projects whose store is not read or holds no graph here, the tasks with a date outside the grammar, and
    how much of the personal sphere an agent's session is not shown."""
    bad = [p["project"] for p in data["projects"] if p["error"] and p["error"] not in agenda.AWAY]
    blind = [p["project"] for p in data["projects"] if p["missing"]]
    odd = [i for p in data["projects"] for i in p["unread"]]
    stores = sum(p["left_out"] for p in data["projects"])
    hidden = sum(p["tasks_left_out"] for p in data["projects"])
    return ([f"not read: {', '.join(bad)}"] if bad else []) + (
        [f"no graph here, tasks unknown: {', '.join(blind)}"] if blind else []) + ([f"dates not read: {', '.join(odd)}"] if odd else []) + (
        [agenda.left_out(data["left_out"])] if data["left_out"] else []) + (
        [agenda.left_out(stores, "store(s)")] if stores else []) + (
        [agenda.left_out(hidden, "task(s)")] if hidden else [])


def card(data: dict | None) -> list[str]:
    """The overview's card: the first tasks overdue, due or scheduled, then what is next."""
    found = rows(data)
    dated = sorted((r for r in found if r["bucket"] in agenda.LISTED[:3]), key=agenda.order)
    rest = agenda.said(agenda.counts(found), ("next", "waiting"))
    return [f"{r['bucket']}: {r['title']}" for r in dated[:CARD_TASKS]] + ([rest] if rest else [])


def label(text: str, n: int | None, more: bool = False) -> str:
    """An option of the scope selector with its count (« demo · 3 due »), the text alone when nothing is due. ``more``:
    a project could not be counted (« 3+ due »)."""
    return f"{text} · {n or 0}{'+' if more else ''} due" if n or more else text

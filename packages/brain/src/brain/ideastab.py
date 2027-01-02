"""The cockpit's Ideas tab (wi-brain-ideation-board, docs/ideas.md): one row per idea of the scope's projects, from
brain.ideas ``collect``. The standard library and brain only: brain.cockpit reads the rows when a graph file or the day
changes and at each probe, brain.tui draws them, brain.detail shows an idea in full.

By default the tab lists the ideas still to decide, those put away included; its ``status`` filter shows those that
wait for a word (``to triage``: the open ones, and the put-away ones whose day came) or one status. A filter hides
rows, never counts: the heading and the tab's count hold every idea of the scope."""

from __future__ import annotations

from . import ideas

ALL = "all"
SHOWN, TRIAGE = "to decide", "to triage"   # the filter's default, and what the tab and its card count
AGAIN = "look again"   # the word of a put-away idea whose day came, in place of its status
COLUMNS = ("Status", "Project", "Said by", "Created", "Title", "Question", "Id")
EXTRA_COLUMNS = ("Words", "Outcome", "Theme", "Module", "Feature", "Source")
SORTS = ("status", "created", "project", "by")
FILTERS = {"status": (SHOWN, ALL, TRIAGE, *ideas.STATUSES)}
SORT_COLUMNS = {"Status": "status", "Created": "created", "Project": "project", "Said by": "by"}
STYLES = {AGAIN: "yellow", "active": "green", "deferred": "dim", "promoted": "dim", "superseded": "dim",
          "validated": "dim", "dropped": "dim"}
CARD_IDEAS = 3


def triage(r: dict) -> bool:
    return r["status"] == "open" or r["due"]


def order(r: dict) -> tuple:
    """Those to look at again, then by status; the oldest first."""
    return (not r["due"], ideas._rank(r["status"]), r["created"] or "9999", r["id"])


SORT_KEYS = {"status": order,
             "created": lambda r: (r["created"] or "9999", order(r)),
             "project": lambda r: (r["of"], order(r)),
             "by": lambda r: (r["by"].lower(), order(r))}


def panel(doc: dict) -> dict:
    """The panel's data from brain.ideas' document. ``of``: the project an idea is for; the cockpit's own ``project`` is
    the one that lists it."""
    return {**doc, "projects": [{**p, "rows": [{**r, "of": r["project"]} for r in p["rows"]]} for p in doc["projects"]]}


def rows(data: dict | None) -> list[dict]:
    return [r for p in (data or {}).get("projects") or [] for r in p.get("rows") or []]


def keep(r: dict, v: dict) -> bool:
    """Whether the view's filter keeps a row; a status these commands do not know is never hidden by default."""
    want = v["status"]
    if want == SHOWN:
        return r["status"] not in ideas.DECIDED
    return triage(r) if want == TRIAGE else want in (ALL, r["status"])


def haystack(r: dict) -> str:
    return " ".join(r[k] for k in ("status", "of", "project", "by", "created", "title", "idea", "open", "theme",
                                   "module", "feature", "source", "id")).lower()


def cells(r: dict) -> tuple[str, ...]:
    """A row's cells: ``COLUMNS``, then ``EXTRA_COLUMNS``."""
    said = (AGAIN if r["due"] else r["status"], r["of"], r["by"], r["created"], r["title"], r["open"], r["id"],
            r["idea"], ideas.outcome(r), r["theme"], r["module"], r["feature"], r["source"])
    return tuple(" ".join(x.split()) or "-" for x in said)


def waiting(data: dict | None) -> int:
    """The ideas to triage, of every project of the scope."""
    return sum(triage(r) for r in rows(data))


def heading(data: dict | None, title: str) -> str:
    """The title with its counts by status, then what was not read."""
    if not data:
        return f"{title}: not read yet"
    found = rows(data)
    told = [f"{n} {s}" for s, n in ideas.count(found).items()]
    again = sum(r["due"] for r in found)
    told += [f"{again} to look at again"] if again else []
    return f"{title} ({', '.join(told) or 'no idea'})" + "".join(f" · {x}" for x in ideas.gaps(data, 3))


def card(data: dict | None) -> list[str]:
    """The overview's card: the first ideas to triage, then how many are thought through or put away."""
    found = rows(data)
    first = sorted((r for r in found if triage(r)), key=order)[:CARD_IDEAS]
    counts = ideas.count([r for r in found if not triage(r) and r["status"] in ideas.LIVE])
    rest = ", ".join(f"{n} {s}" for s, n in counts.items())
    return [f"{AGAIN if r['due'] else r['status']}: {r['title']}" for r in first] + ([rest] if rest else [])


def detail(r: dict) -> list[tuple[str, list[str]]]:
    """An idea in full: (heading, lines), an empty line left out."""
    who = ", ".join(x for x in (r["by"], r["created"], r["source"]) if x)
    at, nid = f"brain --project {r['project']} idea", r["id"]
    ways = [f"{at} promote {nid} --new wi-... | --to ID", f"{at} merge {nid} --into ID", f"{at} defer {nid} --why ...",
            f"{at} drop {nid} --why ..."] if r["status"] in ideas.LIVE else []
    return [(nid, [f"{AGAIN + ', ' if r['due'] else ''}{r['status']}, for {r['of']}"]),
            ("In their words" + (f" ({who})" if who else ""), r["idea"].splitlines()),
            ("Question", r["open"].splitlines()), ("Outcome", [ideas.outcome(r)]),
            ("Belongs to", [f"{k}: {r[k]}" for k in ideas.LINKS if r[k]]), ("Decide", ways)]

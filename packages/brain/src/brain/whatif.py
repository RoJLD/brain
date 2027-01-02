"""What a change of plan would move (wi-brain-tui-trajectories, its what-if and its scenarios): the forecast's model
simulated twice over the **same futures**, as it is and with the changes, and each milestone's difference. Zero token,
nothing written: a what-if changes no item, and is never saved as a forecast.

A change is one short text:

  wi-demo-x=P0       the item takes that priority (P0 to P3)
  wi-demo-x*0.5      its estimate is multiplied (0.1 to 10)
  drop wi-demo-x     it is left out: what waits on it no longer does; drop ms-demo-y leaves out its open items
  capacity*1.5       each day's work hours are multiplied (0.1 to 10)
  lanes+1            sessions more (or less, lanes-1) in parallel, with their hours

**The same futures.** Each item draws from a stream of its own (its id and the future's number), so moving one item leaves
every other draw as it was and the difference is the change's, not the dice's. The plan as it is runs over those futures
too: its p50 may differ a little from the last ``brain forecast``, whose items share one stream.

**What it does not say.** The forecast's limits hold (docs: brain forecast): a difference of less than a day is within its
noise at 300 futures, and an uncalibrated forecast gives an uncalibrated difference. A milestone with an undated item has
no range, so no difference: null, with why.
"""

from __future__ import annotations

import copy
import re

from . import forecast

V = 1
RUNS = 300
PRIORITIES = ("P0", "P1", "P2", "P3")
GRAMMAR = "ITEM=P0, ITEM*0.5, drop ITEM (or a milestone), capacity*1.5, lanes+1"
_FACTOR = (0.1, 10.0)
_RULES = (("priority", re.compile(r"^(\S+?)\s*=\s*(P[0-3])$", re.I)),
          ("capacity", re.compile(r"^(capacity)\s*\*\s*(\d+(?:\.\d+)?)$", re.I)),
          ("hours", re.compile(r"^(\S+?)\s*\*\s*(\d+(?:\.\d+)?)$")),
          ("lanes", re.compile(r"^(lanes)\s*([+-]\s*\d+)$", re.I)),
          ("drop", re.compile(r"^drop\s+(\S+)()$", re.I)))


class ChangeError(ValueError):
    """A change that says nothing the model can do."""


def split(text: str) -> list[str]:
    """The changes of one line: separated by commas or semicolons."""
    return [x.strip() for x in re.split(r"[,;\n]", text or "") if x.strip()]


def parse(change: str) -> tuple[str, str, str]:
    """(what, on what, the value) of a change; ChangeError on any other text."""
    for what, rx in _RULES:
        m = rx.match(change.strip())
        if m:
            value = m.group(2).replace(" ", "")
            if what in ("capacity", "hours") and not _FACTOR[0] <= float(value) <= _FACTOR[1]:
                raise ChangeError(f"{change!r}: a factor from {_FACTOR[0]:g} to {_FACTOR[1]:g}")
            return what, m.group(1), value.upper() if what == "priority" else value
    raise ChangeError(f"{change!r}: one of {GRAMMAR}")


def _item(model: dict, ref: str, change: str) -> dict:
    """The open item ``ref`` names: its id, or its id without ``wi-`` or the project's name."""
    project = model.get("project") or ""
    for i in model["items"]:
        if ref in (i["id"], i["id"].removeprefix("wi-"), i["id"].removeprefix("wi-").removeprefix(f"{project}-")):
            return i
    raise ChangeError(f"{change!r}: {ref} is no open item the forecast reads")


def changed(model: dict, changes: list[str]) -> dict:
    """A copy of ``model`` with the changes applied, in their order."""
    out = copy.deepcopy(model)
    for c in changes:
        what, ref, value = parse(c)
        if what == "priority":
            _item(out, ref, c).update(priority=value, proposed=False)
        elif what == "hours":
            row = _item(out, ref, c)
            for k in ("hours", "usd"):
                row[k] = {q: x * float(value) if isinstance(x, (int, float)) else x for q, x in row[k].items()} \
                    if row.get(k) else row.get(k)
        elif what == "capacity":
            for d in out["capacity"]["days"]:
                d["hours"] *= float(value)
        elif what == "lanes":
            for d in out["capacity"]["days"]:
                lanes = max(1, d["lanes"] + int(value)) if d["lanes"] else d["lanes"]
                d["hours"] *= lanes / d["lanes"] if d["lanes"] else 1
                d["lanes"] = lanes
        else:
            _drop(out, ref, c)
    return out


def _drop(model: dict, ref: str, change: str) -> None:
    ms = next((m for m in model["milestones"] if ref in (m["id"], m["id"].removeprefix("ms-"))), None)
    gone = set(ms["members"]) & {i["id"] for i in model["items"]} if ms else {_item(model, ref, change)["id"]}
    model["items"] = [i for i in model["items"] if i["id"] not in gone]
    for i in model["items"]:
        i["deps"] = [d for d in i["deps"] if d not in gone]
    for m in model["milestones"]:
        m["members"] = [x for x in m["members"] if x not in gone]


def compare(model: dict, changes: list[str], runs: int = RUNS, seed: int = forecast.SEED) -> dict:
    """``{v, project, runs, seed, changes, milestones: [{id, title, p50, p80, new_p50, new_p80, d50, d80, shown, new_shown,
    why}], backlog: the same}``: days from now, a difference negative when it comes sooner; the milestones the changes move
    the most first."""
    if not changes:
        raise ChangeError(f"no change: {GRAMMAR}")
    now = forecast.run({**changed(model, []), "draws": "item"}, runs, seed)
    then = forecast.run({**changed(model, changes), "draws": "item"}, runs, seed)
    after = {m["id"]: m for m in then["milestones"]}
    rows = [_row(m, after.get(m["id"]) or {}) for m in now["milestones"] if m["open"]]
    rows.sort(key=lambda r: (r["d50"] is None, -abs(r["d50"] or 0), r["id"]))
    return {"v": V, "project": model["project"], "runs": runs, "seed": seed, "changes": list(changes), "milestones": rows,
            "backlog": _row({"id": "backlog", "title": "the whole backlog", **now["backlog"]}, then["backlog"])}


def _row(old: dict, new: dict) -> dict:
    a, b = old.get("days") or {}, new.get("days") or {}
    done = not a or (not b and not new.get("open", 1))

    def diff(k: str):
        if a.get(k) is None:
            return None
        return round((0.0 if done else b[k]) - a[k], 1) if done or b.get(k) is not None else None
    why = "" if a else "undated: an item of it has no estimate or waits on something undated"
    if a and done:
        why = "nothing left open in it"
    return {"id": old["id"], "title": old.get("title", ""), "p50": a.get("p50"), "p80": a.get("p80"),
            "new_p50": b.get("p50"), "new_p80": b.get("p80"), "d50": diff("p50"), "d80": diff("p80"),
            "shown": old.get("shown", ""), "new_shown": new.get("shown", ""), "why": why}


def delta(x: float | None) -> str:
    """``3.2 d sooner``, ``1 d later``, ``no change``, ``-`` when it is not known."""
    if x is None:
        return "-"
    return "no change" if x == 0 else f"{abs(x):g} d {'sooner' if x < 0 else 'later'}"


def lines(res: dict, width: int = 118) -> list[str]:
    """The comparison in text."""
    out = [f"{res['project']}: {'; '.join(res['changes'])} ({res['runs']} futures, the same draws with and without)"]
    rows = [*res["milestones"], res["backlog"]]
    wide = min(44, max(len(r["id"]) for r in rows))
    out.append(f"  {'milestone'.ljust(wide)}  {'p50':<16}  {'p80':<16}  now, then with the change")
    for r in rows:
        said = f"{r['shown']} -> {r['new_shown'] or '-'}" + (f"; {r['why']}" if r["why"] else "")
        out.append(f"  {r['id'][:wide].ljust(wide)}  {delta(r['d50']):<16}  {delta(r['d80']):<16}  {said}"[:width])
    return out


def scenario(saved: dict | None, project: str, name: str) -> list[str]:
    """A saved scenario's changes (the cockpit's ``S``); ChangeError when there is none of that name."""
    found = ((saved or {}).get(project) or {}).get(name)
    if not found:
        raise ChangeError(f"{project} has no scenario {name!r}")
    return list(found)

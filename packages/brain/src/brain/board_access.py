"""The Settings tab's Rules and Requests views (wi-brain-tui-permissions): the permission rules in force with the level that
sets each, and the requests that wait for one, as ``brain permissions show`` and ``brain permissions requests`` compute them
(brain.permissions), never decided again here. Read-only: a rule is granted by ``brain permissions``."""

from __future__ import annotations

from . import boards, permissions


def _contexts(cp) -> list[tuple[str, object]]:
    """(name, project) the rules are read for: each project of the scope."""
    return [(p.name, p) for p in cp.found]


def read_rules(cp) -> dict:
    """{projects: [{project, machine, rows: [{id, rule, effect, level, scope, where, why, by, date, duration, overridden,
    shadowed_by}], files}], notes}: a rule's id is its text."""
    model = permissions.load(cp.root)
    out, notes = [], []
    for name, _ in _contexts(cp):
        doc = permissions.show(model, permissions.context(model, name))
        rows = []
        for e in doc["rules"]:
            s = e["sources"][0]
            rows.append({"id": e["rule"], "rule": e["rule"], "effect": e["verdict"], "level": s["level"],
                         "scope": s["scope"], "where": s["where"], "why": s.get("why", ""), "by": s.get("by", ""),
                         "date": str(s.get("date", "")), "duration": s["duration"], "overridden": [
                             f"{x['verdict']} by {x['level']} {x['scope']} ({x['where']})" for x in e["overridden"]],
                         "sources": [f"{x['level']} {x['scope']}: {x['where']}" for x in e["sources"]],
                         "shadowed_by": e["shadowed_by"]})
        missing = [f"{f['file']}: {sum(map(len, f['missing'].values())) if isinstance(f['missing'], dict) else len(f['missing'])}"
                   " rule(s) not written there (brain permissions sync)" for f in doc["files"] if f["missing"] and (
                       any(f["missing"].values()) if isinstance(f["missing"], dict) else True)]
        notes += [x for x in missing if x not in notes] + [str(x) for x in doc.get("errors") or [] if str(x) not in notes]
        out.append({"project": name, "machine": doc["machine"], "rows": rows})
    return {"projects": out, "notes": notes}


def read_requests(cp) -> dict:
    """{projects: [{project, rows}]}: brain.permissions' requests, with the denied calls the last probe scanned."""
    model = permissions.load(cp.root)
    return {"projects": [{"project": n, "rows": permissions.requests(
        model, only=p, scanned=cp.scanned, transcripts=cp.scanned is not None)} for n, p in _contexts(cp)]}


def _count(d: dict, key: str, values: tuple) -> str:
    rows = [r for g in d["projects"] for r in g["rows"]]
    return ", ".join([str(len(rows)), *(f"{n} {v}" for v in values if (n := sum(r[key] == v for r in rows)))])


_EFFECT = {"deny": "bold red", "ask": "yellow", "allow": "green"}
BOARDS = (
    boards.Table(
        "rules", {"en": "Permission rules", "fr": "Règles de permission"}, read_rules, "probe",
        ("Project", "Effect", "Level", "Scope", "Rule", "Why"),
        lambda r: tuple(map(boards.cell, (r["project"], r["effect"], r["level"], r["scope"], r["rule"], r["why"], r["where"],
                                          r["by"], r["date"], r["duration"],
                                          ", ".join(r["shadowed_by"])))),
        {"effect": lambda r: (("deny", "ask", "allow").index(r["effect"]) if r["effect"] in _EFFECT else 9, r["rule"]),
         "level": lambda r: (r["level"], r["scope"], r["rule"]), "rule": lambda r: r["rule"],
         "date": lambda r: tuple(-ord(c) for c in r["date"]) or (0,)},
        {"what": "The permission rules in force for each project on this machine, sessions' own rules apart: the effect (deny "
                 "wins over ask, ask over allow), the level and the scope that set it, the rule, why. C adds the file, who, "
                 "when, how long and the rules that shadow an allow. Nothing is granted here.",
         "from": "permissions.yaml and the engine's base list (brain.permissions.show)",
         "read": "at each probe, while this view is shown", "detail": "brain permissions show [--project P]"},
        "No permission rule in {scope}", "Why", extra=("File", "By", "Date", "Duration", "Shadowed by"),
        filters={"effect": (boards.ALL, "deny", "ask", "allow"), "level": (boards.ALL,)}, opened=("level",),
        sort_columns={"Effect": "effect", "Level": "level", "Rule": "rule", "Date": "date"},
        heading=lambda d: _count(d, "effect", ("deny", "ask", "allow")), styles=_EFFECT, style_column="Effect",
        detail=lambda r: [["Rule", [r["rule"], f"{r['effect']}, {r['duration']}"]], ["Why", [r["why"]]],
                          ["Set by", r["sources"]], ["Overrides", r["overridden"]], ["Shadowed by", r["shadowed_by"]],
                          ["Granted", [" ".join(x for x in (r["by"], r["date"]) if x)]]]),
    boards.Table(
        "requests", {"en": "Permission requests", "fr": "Demandes de permission"}, read_requests, "probe",
        ("Project", "Status", "Unblocks", "Age", "Scope", "Items", "Reason"),
        lambda r: tuple(map(boards.cell, (r["project"], r["status"], r["unblocks"],
                                          f"{r['age_days']} d" if r["age_days"] is not None else r["since"], r["scope"],
                                          r["items"], r["reason"], r["milestones"], r["sessions"], r["duration"], r["id"]))),
        {"unblocks": lambda r: (-r["unblocks"], r["since"] or "9999", r["id"]), "age": lambda r: (r["since"] or "9999", r["id"]),
         "status": lambda r: (("pending", "granted", "expired").index(r["status"]), -r["unblocks"], r["id"]),
         "project": lambda r: (r["project"] or "~", -r["unblocks"])},
        {"what": "Every permission asked for: pending, granted or expired, what it unblocks, its age, its scope, the items "
                 "that wait, why. Enter: the denied call, the narrow rules proposed, the sessions that asked, how to grant it.",
         "from": "brain.permissions.requests: the queue's permission entries and the granted rules' provenance",
         "read": "at each probe, while this view is shown", "detail": "brain permissions requests"},
        "No permission request in {scope}", "Reason", extra=("Milestones", "Sessions", "Duration", "Id"),
        filters={"status": (boards.ALL, "pending", "granted", "expired")},
        sort_columns={"Unblocks": "unblocks", "Age": "age", "Status": "status", "Project": "project"},
        heading=lambda d: _count(d, "status", ("pending", "granted", "expired")),
        styles={"pending": "yellow", "granted": "green", "expired": "dim"}, style_column="Status",
        detail=lambda r: [["Request", [r["id"], r["reason"]]], ["Denied call", [r["evidence"]]],
                          ["Unblocks", r["items"] + r["milestones"]], ["Rules proposed", [str(x) for x in r["proposals"]]],
                          ["Asked by", r["sessions"]], ["Duration", [r["duration"]]], ["How", [r["how"]]]]),
)

"""What was learned and what is tested: the Lessons tab (wi-brain-tui-lessons, LL-4) and the Health tab's Tests view
(wi-brain-tui-tests-view), read from each project's graph. Nothing is recomputed: brain.lessons' rows and friction, the
Test nodes and the coverage summary ``brain coverage`` writes. ``brain lesson`` and ``brain tests`` print the same
records.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import boards, graph, lessons, perf, testcov, transcript

SEVERITY = lessons.SEVERITIES


# --- lessons ---

def _detail(r: dict, retros: dict) -> list:
    """A lesson's detail: what it is, what came of it, and where it was learned."""
    led = [x["id"] + f" [{x['status']}]" + (f" {proof}" if (proof := graph.proof(x)) else "")
           + (f", done {x['done']}" if x["done"] else "") for x in r["led_to"]]
    line = [(r["learned"], "learned"), (r["fixed_on"], "fixed"), (r["last_caught"], "last caught by its check"),
            (r["last_seen"] if r["last_seen"] != r["learned"] else "", "seen again")]
    return [["Lesson", [r["title"], f"{r['status']}, seen {r['seen']}, severity {r['severity'] or '-'}"
                        + (", RECURRED since its fix" if r["recurred_since_fix"] else "")]],
            ["Trigger", [r["trigger"]]], ["Anti-pattern", [r["anti_pattern"]]], ["Check", [r["check"]]],
            ["Rule", [r["rule"]]], ["Enforced by", r["enforced_by"]], ["Why not a script", [r["why_not_script"]]],
            ["Led to", led], ["Learned from", [x + (f": {retros[x]}" if x in retros else "") for x in r["learned_from"]]],
            ["Timeline", [f"{d} {what}" for d, what in sorted(line) if d]], ["Source", [r["source"]]]]


def read_lessons(cp) -> dict:
    """{projects: [{project, rows, friction}], notes}: each project's lessons, the retro line of what each was learned
    from, and its friction per ISO week."""
    out, notes = [], []
    for p in cp.found:
        try:
            store = lessons.store_of(p)
            rows, friction = lessons.rows(store), lessons.friction(store)
        except lessons.LessonError:   # a project without a graph store has no lesson
            continue
        except Exception as exc:  # noqa: BLE001 - one broken store leaves the others' lessons on screen
            notes.append(f"{p.name}: not read: {type(exc).__name__}: {exc}")
            continue
        nodes = cp.stores[p.name].nodes if p.name in cp.stores else {}
        for r in rows:
            r["retros"] = {x: " ".join(str(retro).split()) for x in r["learned_from"]
                           if (retro := ((nodes.get(x) or {}).get("props") or {}).get("retro"))}
        out.append({"project": p.name, "rows": rows, "friction": friction})
    return {"projects": out, "notes": notes}


def lessons_heading(d: dict) -> str:
    """The counts by status, the recurrences, then the friction per reviewed item: its last weeks as a curve."""
    rows = [r for g in d["projects"] for r in g["rows"]]
    by = Counter(r["status"] for r in rows)
    weeks: dict[str, list] = {}
    for g in d["projects"]:
        for w in g["friction"]:
            got = weeks.setdefault(w["week"], [0, 0])
            got[0], got[1] = got[0] + w["points"], got[1] + w["items"]
    means = [weeks[k][0] / weeks[k][1] for k in sorted(weeks)][-12:]
    words = [str(len(rows))] + [f"{by[s]} {s}" for s in lessons.STATUSES if by[s]]
    again = sum(r["recurred_since_fix"] for r in rows)
    words += [f"{again} recurred since the fix"] if again else []
    words += [f"friction {means[-1]:.1f} per retro {boards.spark(means)}"] if means else []
    return ", ".join(words)


def _fix(r: dict) -> list[str]:
    return r["enforced_by"] or [x["id"] for x in r["led_to"]]


def _lesson_cells(r: dict) -> tuple:
    return tuple(map(boards.cell, (r["project"], r["status"], r["seen"], r["last_seen"], r["severity"],
                                   "yes" if r["recurred_since_fix"] else "", r["id"], r["title"], _fix(r), r["signal"],
                                   r["caught"], r["source"])))


def _severity(r: dict) -> int:
    return SEVERITY.index(r["severity"]) if r["severity"] in SEVERITY else len(SEVERITY)


def _reverse(day: str) -> tuple:
    return tuple(-ord(c) for c in day) or (0,)


def read_lineage(cp) -> dict:
    """Each lesson over what came of it: the item it led to, that item's proof, its recurrence."""
    doc = read_lessons(cp)
    out = []
    for g in doc["projects"]:
        nodes = []
        for r in sorted(g["rows"], key=lambda r: (not r["recurred_since_fix"], _severity(r), _reverse(r["last_seen"]))):
            key, kids = f"{g['project']}:{r['id']}", []
            for x in r["led_to"]:
                proof = graph.proof(x)
                kids.append(boards.node(f"{key}/{x['id']}", "item", f"{x['id']} [{x['status'] or '?'}]", [
                    boards.node(f"{key}/{x['id']}/proof", "proof", f"{proof}" + (f", done {x['done']}" if x["done"] else ""))
                ] if proof else [], id=x["id"], project=g["project"],
                    open={"panel": "frontier", "row": {"id": x["id"], "project": g["project"]}}))
            kids += [boards.node(f"{key}/by/{x}", "check", f"enforced by {x}", id=x) for x in r["enforced_by"]]
            if r["recurred_since_fix"]:
                kids.append(boards.node(f"{key}/again", "recurrence", f"seen again on {r['last_seen']}, after its fix of "
                                        f"{r['fixed_on'] or '?'}", style="bad"))
            nodes.append(boards.node(key, "lesson", f"{r['id']} [{r['status']}] x{r['seen']}  {r['title']}", kids, id=r["id"],
                                     project=g["project"], style="bad" if r["recurred_since_fix"] else "",
                                     tags=["recurred"] if r["recurred_since_fix"] else [], detail=_detail(r, r["retros"])))
        out.append({"project": g["project"], "trees": {"lineage": nodes}})
    return {"projects": out, "notes": doc["notes"], "lessons": sum(len(g["rows"]) for g in doc["projects"])}


# --- tests ---

def tests_of(st, store: Path | None) -> dict:
    """One project's tests by module: ``rows`` ({id, repo, path, framework, category, cases, covers, features, items,
    measured}), ``untested`` (the features of status have that no test node is tied to) and ``repos`` (each measured repo's
    percent, commit and day, from its coverage summary)."""
    by_test: dict[str, set[str]] = {}
    for e in st.edges:
        if e.get("type") == "tested_by" and str(e.get("to")).startswith("test:"):
            by_test.setdefault(e["to"], set()).add(e["from"])
    summaries = {}
    for f in sorted((store / testcov.FOLDER).glob("*.json")) if store else ():
        try:
            summaries[f.stem] = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    rows = []
    for n in st.of_type("Test"):
        p = n.get("props") or {}
        if not p.get("framework"):   # a folder's node counts its modules, which have their own
            continue
        refs = by_test.get(n["id"], set())
        repo, _, path = n["id"].removeprefix("test:").partition(":")
        ran = (summaries.get(repo) or {}).get("test_modules")
        rows.append({"id": n["id"], "repo": repo, "path": path, "framework": str(p["framework"]),
                     "category": _category(path), "cases": p.get("cases") if isinstance(p.get("cases"), int) else None,
                     "covers": sorted(map(str, p["covers"])) if isinstance(p.get("covers"), list) else [],
                     "features": sorted(r for r in refs if (st.nodes.get(r) or {}).get("type") == "Feature"),
                     "items": sorted(r for r in refs if (st.nodes.get(r) or {}).get("type") == "WorkItem"),
                     "measured": None if ran is None else path in ran})
    tested = set().union(*by_test.values()) if by_test else set()
    untested = [{"id": n["id"], "title": " ".join(str(n.get("title") or "").split())}
                for n in st.of_type("Feature") if n.get("status") == "have" and n["id"] not in tested]
    return {"rows": rows, "untested": untested, "repos": {k: {
        "percent": v.get("percent"), "commit": str(v.get("commit") or "")[:12], "measured": str(v.get("measured") or "")}
        for k, v in summaries.items()}}


CATEGORIES = ("unit", "integration", "end to end", "performance", "contract")


def _category(path: str) -> str:
    """A test module's category from its own path; ``unit`` when nothing says more."""
    words = path.lower().replace("-", "_").replace("/", "_").replace(".", "_").split("_")
    for name, said in (("end to end", {"e2e", "playwright", "cypress"}), ("integration", {"integration", "docker", "live"}),
                       ("performance", {"perf", "bench", "benchmark", "load"}), ("contract", {"contract", "contracts",
                                                                                            "schema", "compat"})):
        if said & set(words):
            return name
    return "unit"


def read_tests(cp) -> dict:
    """{projects: [{project, rows, untested, repos}]}; each row with the last recorded run of its suite."""
    now = datetime.now(timezone.utc)
    try:
        runs, _ = perf.load(since=now - timedelta(days=30))
    except Exception:  # noqa: BLE001 - no ledger, no last run; the tests are still there
        runs = []
    last: dict[str, dict] = {}
    for r in sorted((r for r in runs if "test" in r.task.lower()), key=lambda r: r.end):
        last[r.project] = {"at": transcript.iso(r.end), "ok": r.ok, "task": r.task}
    out = []
    for p in cp.found:
        st = cp.stores.get(p.name)
        if st is None:
            continue
        doc = tests_of(st, next(iter(p.stores), None))
        for r in doc["rows"]:
            r["percent"] = (doc["repos"].get(r["repo"]) or {}).get("percent")
        out.append({"project": p.name, "last_run": last.get(p.name), **doc})
    return {"projects": out}


def tests_heading(d: dict) -> str:
    rows = [r for g in d["projects"] for r in g["rows"]]
    words = [f"{len(rows)} modules"]
    cases = sum(r["cases"] or 0 for r in rows)
    words += [f"{cases} cases"] if cases else []
    for g in d["projects"]:
        for repo, c in g["repos"].items():
            if c["percent"] is not None:
                words.append(f"{repo} {c['percent']:g} % covered on {c['measured'][:10] or '?'}")
        if g.get("last_run"):
            run = g["last_run"]
            words.append(f"{g['project']} last run {run['at'][:10]} {'ok' if run['ok'] else 'FAILED'}")
    untested = sum(len(g["untested"]) for g in d["projects"])
    words += [f"{untested} features without a test"] if untested else []
    return ", ".join(words)


def _tests_cells(r: dict) -> tuple:
    return tuple(map(boards.cell, (r["project"], r["category"], r["repo"], r["cases"], len(r["covers"]), len(r["features"]),
                                   {True: "yes", False: "no", None: "-"}[r["measured"]], r["path"], r["framework"],
                                   r["features"])))


def _tests_detail(r: dict) -> list:
    return [["Test module", [f"{r['repo']}: {r['path']}", f"{r['framework'] or 'unknown framework'}, "
                             f"{boards.cell(r['cases'])} cases, {r['category']}"]],
            ["Features it covers", r["features"]], ["Code it names", r["covers"]], ["Items", r["items"]],
            ["Coverage", [{True: "the last measured run ran it", False: "the last measured run did not run it: what it covers "
                           "is not counted", None: "not measured (brain coverage)"}[r["measured"]]]]]


_LESSON_STYLES = {"regressed": "bold red", "open": "yellow", "resolved": "green", "enforced": "green", "archived": "dim"}
BOARDS = (
    boards.Table(
        "lessons", {"en": "Lessons", "fr": "Leçons"}, read_lessons, "graph",
        ("Project", "Status", "Seen", "Last", "Severity", "Again", "Id", "Title"), _lesson_cells,
        {"recurred": lambda r: (not r["recurred_since_fix"], _severity(r), -r["seen"]),
         "seen": lambda r: (-r["seen"], _severity(r)), "last": lambda r: _reverse(r["last_seen"]),
         "severity": lambda r: (_severity(r), -r["seen"]), "status": lambda r: (r["status"], _severity(r))},
        {"what": "What was learned: each lesson's status, how many times it was seen, when last, its severity, whether it "
                 "recurred since its fix (Again), and, among the columns C offers, its fix, its signal, how often its check "
                 "caught it and its source. The title says the friction per retro, by week: it should fall. v shows each "
                 "lesson over what it led to (item, PR, recurrence).",
         "from": "each project's graph (brain.lessons)", "read": "when a graph file changes, while this tab is shown",
         "detail": "brain lesson; brain lesson --follow (the lineage and the friction)"},
        "No lesson in {scope} (brain lesson add writes one)", "Title", extra=("Fix", "Signal", "Caught", "Source"),
        filters={"status": (boards.ALL, *lessons.STATUSES), "severity": (boards.ALL, *SEVERITY),
                 "recurred": (boards.ALL, "yes")},
        keep={"recurred": lambda r, v: r["recurred_since_fix"]},
        sort_columns={"Status": "status", "Seen": "seen", "Last": "last", "Severity": "severity", "Again": "recurred"},
        heading=lessons_heading, detail=lambda r: _detail(r, r.get("retros") or {}), styles=_LESSON_STYLES,
        style_column="Status"),
    boards.Tree(
        "lineage", {"en": "Lessons", "fr": "Leçons"}, read_lineage, "graph",
        {"what": "Each lesson over what came of it: the item it led to, that item's PR, the check that enforces it, and its "
                 "recurrence after the fix (in red, first). Keys: f the lessons that recurred, ←/→ fold, Enter the detail.",
         "from": "each project's graph (brain.lessons: led_to, enforced_by, last_seen)",
         "read": "when a graph file changes, while this view is shown", "detail": "brain lesson --follow"},
        "No lesson in {scope}", axes={"lineage": "lesson > item > PR > recurrence"}, only=("recurred",),
        heading=lambda d: str(d.get("lessons", 0))),
    boards.Table(
        "tests", {"en": "Tests", "fr": "Tests"}, read_tests, "graph",
        ("Project", "Category", "Repo", "Cases", "Code", "Features", "Ran", "Module"), _tests_cells,
        {"features": lambda r: (len(r["features"]), r["repo"], r["path"]), "cases": lambda r: -(r["cases"] or 0),
         "category": lambda r: (CATEGORIES.index(r["category"]), r["path"]), "module": lambda r: (r["repo"], r["path"])},
        {"what": "The tests by module: category (read from the module's path), cases, how many pieces of code and features it is "
                 "linked to, and whether the last measured run ran it (Ran). The title says each repo's coverage and its "
                 "day, the last recorded test run, and how many features of status have no test holds: the risk. The modules "
                 "that cover no feature come first.",
         "from": "the graph (Test nodes, tested_by edges), <store>/coverage/<repo>.json (brain coverage) and the "
                 "execution-time ledger", "read": "when a graph file changes, while this view is shown",
         "detail": "brain tests [--untested]; brain coverage; brain test"},
        "No Test node in {scope} (brain sync writes them)", "Module", extra=("Framework", "Feature ids"),
        filters={"category": (boards.ALL, *CATEGORIES), "feature": (boards.ALL, "none"), "measured": (boards.ALL, "no")},
        keep={"feature": lambda r, v: not r["features"], "measured": lambda r, v: r["measured"] is False},
        sort_columns={"Cases": "cases", "Category": "category", "Features": "features", "Module": "module"},
        heading=tests_heading, detail=_tests_detail),
)

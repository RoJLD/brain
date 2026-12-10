"""research_graph.fragments: a decision log's fragments, read by sync and the coverage check as logs of their own."""

from pathlib import Path

import networkx as nx

from research_graph import fragments, sync, validate

HEAD = "---\nformat: 1\nkind: adr\nat: {at}\n---\n\n"


def _log(tmp_path: Path) -> Path:
    notes = tmp_path / "notes"
    (notes / "decisions").mkdir(parents=True)
    (notes / "decisions.md").write_text("# Decisions\n\n## 2026-12-09 — Old\n\nx\n", encoding="utf-8")
    (notes / "decisions" / "README.md").write_text("# not a fragment\n", encoding="utf-8")
    (notes / "decisions" / "adr-2026-12-10-b.md").write_text(
        HEAD.format(at="2026-12-10T10:00:02Z") + "## 2026-12-10 — B\n", encoding="utf-8")
    (notes / "decisions" / "adr-2026-12-10-a.md").write_text(
        HEAD.format(at="2026-12-10T10:00:01Z") + "## 2026-12-10 — A\n", encoding="utf-8")
    return notes / "decisions.md"


def test_fragments_in_order_readme_skipped(tmp_path):
    log = _log(tmp_path)
    got = fragments.fragments(log)
    assert [f.id for f in got] == ["adr-2026-12-10-a", "adr-2026-12-10-b"]   # by (date, at), not by name
    assert got[0].heading == ("2026-12-10", "A") and got[0].heading_line == 7
    assert fragments.problems(log, "adr") == []
    assert fragments.fragments(tmp_path / "notes" / "journal.md") == []   # no folder: no fragment


def test_a_continuation_follows_its_entry(tmp_path):
    a = fragments.from_text(Path("journal-2026-12-10-a.md"), "---\nformat: 1\nkind: journal\nat: 1\n---\n## 2026-12-10 — A\n")
    b = fragments.from_text(Path("journal-2026-12-10-b.md"), "---\nformat: 1\nkind: journal\nat: 2\n---\n## 2026-12-10 — B\n")
    c = fragments.from_text(Path("journal-2026-12-10-a.cont-1.md"),
                            "---\nformat: 1\nkind: journal\nat: 3\ncontinues: journal-2026-12-10-a\n---\n- more\n")
    assert [f.id for f in fragments.order([c, b, a])] == [a.id, c.id, b.id]
    assert c.day == "2026-12-10" and c.heading is None


def test_sync_and_coverage_read_the_fragments(tmp_path):
    _log(tmp_path)
    g = nx.DiGraph()
    g.add_node("adr-2026-12-09-old", type="ADR", anchor="notes/decisions.md#2026-12-09-old")
    stubs = sync.decision_stubs(g, tmp_path)
    assert [(s["id"], s["anchor"]) for s in stubs] == [
        ("adr-2026-12-10-a", "notes/decisions/adr-2026-12-10-a.md#2026-12-10-a"),
        ("adr-2026-12-10-b", "notes/decisions/adr-2026-12-10-b.md#2026-12-10-b")]
    assert len(validate.missing_decision_nodes(g, tmp_path)) == 2
    for s in stubs:
        g.add_node(s["id"], type=s["type"], anchor=s["anchor"])
    assert validate.missing_decision_nodes(g, tmp_path) == []
    assert validate.anchor_errors(g, tmp_path) == []

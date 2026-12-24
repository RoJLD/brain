"""wi-brain-spec-build-path: the context of a brainstorm, token-free (brain.speccontext): the lessons, the met
Revisit-if triggers, the backlog's neighbours, the features, the vision parts that are data (a missing one said as a gap) and the
decisions in force; written by brain brief into a brainstorm's brief. An invented project: a bakery's planning."""

import json

import pytest

from brain import brief, collisions, config, projects, resume, speccontext

SCHEMA = ("node_types: [WorkItem, Milestone, Feature, ADR, Spec, Lesson, DDR]\n"
          "edge_types: [part_of, depends_on, decided_by, supersedes, specified_by, delivers, led_to, learned_from, "
          "enforced_by]\nstatuses: [todo, doing, blocked, done, dropped, pending, reached, active, superseded, have, "
          "partial, planned, open, archived]\n")


def n(nid, ntype, status, title, **props):
    anchor = props.pop("anchor", None)
    return {"id": nid, "type": ntype, "status": status, "title": title, **({"anchor": anchor} if anchor else {}),
            "props": props}


def e(a, b, kind):
    return {"from": a, "to": b, "type": kind}


NODES = [
    n("wi-oven-brainstorm", "WorkItem", "todo", "Brainstorm: the sourdough oven schedule", module="B2", priority="P2",
      related="wi-named", reads="wi-old-oven's notes"),
    n("wi-named", "WorkItem", "todo", "Buy flour", priority="P3"),
    n("wi-sibling", "WorkItem", "doing", "Bread labels", priority="P1"),
    n("wi-close", "WorkItem", "todo", "Oven schedule for the sourdough batches", priority_proposed="P2"),
    n("wi-far", "WorkItem", "todo", "Repaint the shop window"),
    n("wi-old-oven", "WorkItem", "done", "First oven installed", done="2026-10-02"),
    n("wi-dropped", "WorkItem", "dropped", "Sourdough oven schedule by hand"),
    n("feat-oven-timer", "Feature", "have", "A timer on the oven schedule"),
    n("feat-sourdough-plan", "Feature", "planned", "Sourdough schedule planned a week ahead"),
    n("feat-till", "Feature", "have", "The till"),
    n("les-oven-late", "Lesson", "open", "An oven schedule made without the sourdough's rise", seen="2",
      trigger="t", anti_pattern="a", check="c"),
    n("les-gone", "Lesson", "archived", "An oven schedule lesson no longer true", trigger="t", anti_pattern="a",
      check="c"),
    n("adr-2026-10-01-one-oven", "ADR", "active", "One oven for the sourdough schedule"),
    n("adr-2026-10-05-two-ovens", "ADR", "active", "Two ovens: the sourdough schedule reversed"),
    n("adr-2026-09-01-no-oven", "ADR", "superseded", "No oven, sourdough bought on schedule"),
    n("adr-2026-10-09-paint", "ADR", "active", "The shop window is blue"),
    n("spec-oven", "Spec", "active", "The oven", anchor="docs/specs/oven-brainstorm.md#top"),
    n("ms-bread", "Milestone", "pending", "Bread", trigger="a loaf sold every day"),
    n("era-open", "Milestone", "pending", "Opening", kind="era"),
]
EDGES = [e("wi-oven-brainstorm", "spec-oven", "specified_by"), e("wi-sibling", "spec-oven", "specified_by"),
         e("wi-oven-brainstorm", "adr-2026-10-05-two-ovens", "decided_by"), e("wi-close", "wi-named", "depends_on"),
         e("adr-2026-10-05-two-ovens", "adr-2026-09-01-no-oven", "supersedes"),
         e("wi-named", "feat-sourdough-plan", "delivers"), e("wi-close", "ms-bread", "part_of"),
         e("ms-bread", "era-open", "part_of")]
DECISIONS = """# Decisions

## 2026-10-01 — One oven for the sourdough schedule (ADR)

**Decision.** One oven.
**Revisit if:** wi-old-oven is done.
"""
SPEC = "# The oven\n\n## 1. Lessons applied, backlog convergences\n\nx\n\n## 2. Build path\n\ny\n"


@pytest.fixture
def bakery(tmp_path, monkeypatch):
    root = tmp_path / "bakery"
    s = root / "notes" / "graph"
    (s / "nodes").mkdir(parents=True)
    (s / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    lessons_ = [x for x in NODES if x["type"] == "Lesson"]
    (s / "nodes" / "lessons.yaml").write_text(json.dumps(lessons_), encoding="utf-8")   # JSON is YAML
    (s / "nodes" / "work.yaml").write_text(json.dumps([x for x in NODES if x not in lessons_]), encoding="utf-8")
    (s / "edges.yaml").write_text(json.dumps(EDGES), encoding="utf-8")
    ovens = {"id": "B2", "name": "ovens", "brick": "B", "phase": "MVP", "status": "tree",
             "source": [{"ref": "The baker's book", "date": "2026-10-01"}]}
    (s / "modules.yaml").write_text(json.dumps([ovens]), encoding="utf-8")
    (root / "notes" / "decisions.md").write_text(DECISIONS, encoding="utf-8")
    (root / "docs" / "specs").mkdir(parents=True)
    (root / "docs" / "specs" / "oven-brainstorm.md").write_text(SPEC, encoding="utf-8")
    (root / "projects.yaml").write_text("bakery: {root: .}\n", encoding="utf-8")
    (root / config.FILE).write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(root / "projects.yaml"))
    monkeypatch.setenv("BRAIN_CONFIG", str(root / config.FILE))
    return projects.get("bakery")


def parts(project, ref):
    """{the part's first word: its lines}."""
    return {name.split(" ")[0]: rows for name, rows in speccontext.build(project, ref, today="2026-11-01").parts}


def ids(rows):
    return [r[2:].split(" ")[0].rstrip(":") for r in rows]


def test_an_item_s_context_has_each_part(bakery):
    got = parts(bakery, "wi-oven-brainstorm")
    assert list(got) == ["lessons", "backlog", "features", "vision", "decisions", "its"]
    lessons_ = "\n".join(got["lessons"])
    assert "- les-oven-late [open, seen 2]" in lessons_ and "les-gone" not in lessons_
    assert "adr-2026-10-01-one-oven" in lessons_ and "met node: wi-old-oven (WorkItem) done 2026-10-02" in lessons_
    assert "- adr-2026-10-05-two-ovens reversed adr-2026-09-01-no-oven" in lessons_
    # linked first (its props name it), then the same spec's, then the closest in words; the done ones last
    assert ids(got["backlog"]) == ["wi-named", "wi-sibling", "wi-close", "wi-old-oven"]
    named, sibling, close, old = got["backlog"]
    assert named.endswith("(linked)") and sibling.endswith("(same spec)") and "[doing, P1]" in sibling
    assert "[todo, P2?, ms-bread]" in close and close.endswith("; after wi-named)") and "shares " in close
    assert "[done]" in old
    assert ids(got["features"]) == ["feat-oven-timer", "feat-sourdough-plan"]   # what exists first
    assert "[planned]" in got["features"][1] and "delivered by wi-named" in got["features"][1]


def test_the_vision_shows_what_is_data_and_says_what_is_not(bakery):
    vision = "\n".join(parts(bakery, "wi-oven-brainstorm")["vision"])
    assert "- ms-bread (in era-open): 1 of them; its trigger: a loaf sold every day" in vision
    assert "- its module: B2 ovens (brick B, phase MVP, status tree)" in vision and "The baker's book" in vision
    assert "- gap: bakery has no vision block" in vision and "- gap: no target and no North Star metric" in vision
    (bakery.stores[0] / "modules.yaml").unlink()
    assert "- gap: no module registry for this store" in "\n".join(parts(bakery, "wi-oven-brainstorm")["vision"])


def test_the_decisions_in_force_and_the_missing_sections_of_its_spec(bakery):
    got = parts(bakery, "wi-oven-brainstorm")
    assert ids(got["decisions"]) == ["adr-2026-10-05-two-ovens", "adr-2026-10-01-one-oven"]   # none far
    assert got["decisions"][0].endswith("(decides it)")
    assert got["its"][0].endswith(", ".join(speccontext.SECTIONS)) and len(speccontext.SECTIONS) == 4
    assert got["its"][1:] == ["- spec-oven: no section for Vision fit"]   # advice, on this line alone


def test_words_give_a_context_too(bakery):
    ctx = speccontext.build(bakery, "sourdough oven schedule", today="2026-11-01")
    text = "\n".join(ctx.lines())
    assert text.startswith("context of « sourdough oven schedule »") and "- wi-close [" in text
    assert "wi-named [" not in text and "wi-far" not in text   # nothing links words to an item
    assert "the module of 1 of its 2 open neighbours: B2" in text
    nothing = speccontext.build(bakery, "quantum cryptography", today="2026-11-01").lines()
    assert "- nothing found" in nothing


def test_the_whole_stays_under_its_lines_whatever_the_store_holds(bakery):
    many = [n(f"wi-oven-{i}", "WorkItem", "todo", f"Sourdough oven schedule {i}") for i in range(400)]
    many += [n(f"feat-oven-{i}", "Feature", "have", f"Sourdough oven schedule {i}") for i in range(400)]
    (bakery.stores[0] / "nodes" / "more.yaml").write_text(json.dumps(many), encoding="utf-8")
    lines = speccontext.build(bakery, "wi-oven-brainstorm", today="2026-11-01").lines()
    assert len(lines) < 200
    ctx = speccontext.Context("x", [("part", [f"- {i}" for i in range(500)])])
    assert len(ctx.lines()) == speccontext.LINES and "more line(s) cut" in ctx.lines()[-1]


def test_a_wide_spec_brings_nobody_closer(bakery):
    """A spec that a whole domain shares: its items come in by their words or not at all."""
    more = [n(f"wi-shop-{i}", "WorkItem", "todo", f"Shelf number {i}") for i in range(speccontext.WIDE_SPEC)]
    (bakery.stores[0] / "nodes" / "more.yaml").write_text(json.dumps(more), encoding="utf-8")
    (bakery.stores[0] / "edges").mkdir()
    (bakery.stores[0] / "edges" / "more.yaml").write_text(
        json.dumps([e(x["id"], "spec-oven", "specified_by") for x in more]), encoding="utf-8")
    backlog = parts(bakery, "wi-oven-brainstorm")["backlog"]
    assert ids(backlog) == ["wi-named", "wi-close", "wi-old-oven"]


def test_a_part_that_cannot_be_read_takes_no_other_down(bakery, monkeypatch):
    from brain import revisit

    def boom(*a, **k):
        raise ValueError("broken log")
    monkeypatch.setattr(revisit, "report", boom)
    got = parts(bakery, "wi-oven-brainstorm")
    assert "- not read (ValueError: broken log)" in got["lessons"] and "les-oven-late" in "\n".join(got["lessons"])
    assert got["backlog"] and got["decisions"]


# --- the second look's findings ---

def _add(bakery, nodes=(), edges=(), store=None):
    s = store or bakery.stores[0]
    (s / "nodes" / "more.yaml").write_text(json.dumps(list(nodes)), encoding="utf-8")
    (s / "edges").mkdir(exist_ok=True)
    (s / "edges" / "more.yaml").write_text(json.dumps(list(edges)), encoding="utf-8")


def test_a_decision_a_later_one_supersedes_is_not_in_force_though_its_node_reads_active(bakery):
    """brain adr new --reverses writes the edge and leaves the old node active: the edge alone says it."""
    _add(bakery, [n("adr-2026-11-01-three-ovens", "ADR", "active", "Three ovens for the sourdough schedule")],
         [e("adr-2026-11-01-three-ovens", "adr-2026-10-05-two-ovens", "supersedes"), {"from": "x", "type": "supersedes"}])
    got = parts(bakery, "wi-oven-brainstorm")
    assert ids(got["decisions"]) == ["adr-2026-10-01-one-oven", "adr-2026-11-01-three-ovens"]
    assert "- adr-2026-11-01-three-ovens reversed adr-2026-10-05-two-ovens" in "\n".join(got["lessons"])


def test_a_decision_the_item_names_comes_right_after_those_that_decide_it(bakery):
    _add(bakery, [n("wi-ruled-brainstorm", "WorkItem", "todo", "Brainstorm: the sourdough oven schedule, ruled",
                    rule="adr-2026-10-09-paint")],
         [e("wi-ruled-brainstorm", "adr-2026-10-05-two-ovens", "decided_by")])
    got = parts(bakery, "wi-ruled-brainstorm")["decisions"]
    assert ids(got)[:2] == ["adr-2026-10-05-two-ovens", "adr-2026-10-09-paint"] and got[1].endswith("(linked)")


def test_an_item_of_a_second_store_is_found_and_an_unknown_id_is_said(bakery):
    shop = bakery.root / "shop"
    (shop / "nodes").mkdir(parents=True)
    (shop / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    _add(bakery, [n("wi-shelf-brainstorm", "WorkItem", "todo", "Brainstorm: the shelves")], store=shop)
    bakery.stores.append(shop)
    assert speccontext.build(bakery, "wi-shelf-brainstorm").subject.startswith("wi-shelf-brainstorm: Brainstorm")
    assert speccontext.build(bakery, "wi-nowhere").subject == "« wi-nowhere » (no node of that id here: read as words)"


def test_a_pending_wave_is_named_beside_the_gap(bakery):
    _add(bakery, [n("wave-s1", "Milestone", "pending", "Wave", kind="wave", seq=1),
                  n("wi-lone-brainstorm", "WorkItem", "todo", "Brainstorm: signage")],
         [e("wi-lone-brainstorm", "wave-s1", "part_of"), e("wave-s1", "era-open", "part_of")])
    vision = parts(bakery, "wi-lone-brainstorm")["vision"]
    assert vision[0] == "- wave-s1 (in era-open): 1 of them"
    assert vision[1].startswith("- gap: no pending milestone but a wave or an era holds it")


def test_a_module_is_said_as_it_is_placed(bakery):
    _add(bakery, [n("wi-out-brainstorm", "WorkItem", "todo", "Brainstorm: signage", module="none",
                    module_reason="the shop's own habits"),
                  n("wi-bare-brainstorm", "WorkItem", "todo", "Brainstorm: sourdough oven schedule again"),
                  n("wi-placed", "WorkItem", "todo", "Sourdough oven schedule on paper", module="B2")])
    assert "- outside the module tree: the shop's own habits" in parts(bakery, "wi-out-brainstorm")["vision"]
    vision = "\n".join(parts(bakery, "wi-bare-brainstorm")["vision"])
    assert "- the module of 2 of its 3 open neighbours: B2 ovens" in vision   # wi-placed and wi-oven-brainstorm


def test_a_word_only_its_own_title_holds_takes_no_place(bakery):
    own = " ".join(f"unheard{i}" for i in range(speccontext.SUBJECT_WORDS + 4))
    _add(bakery, [n("wi-long-brainstorm", "WorkItem", "todo", f"Brainstorm: {own} sourdough schedule")])
    assert "wi-close" in ids(parts(bakery, "wi-long-brainstorm")["backlog"])


def test_a_title_yaml_reads_as_a_number_and_a_broken_file(bakery, capsys, monkeypatch):
    _add(bakery, [n("wi-year", "WorkItem", "todo", 2026)])
    assert ids(parts(bakery, "wi-oven-brainstorm")["backlog"])[0] == "wi-named"
    monkeypatch.chdir(bakery.root)
    (bakery.stores[0] / "nodes" / "broken.yaml").write_text('- {id: "wi-x\n', encoding="utf-8")
    assert speccontext.main(["wi-oven-brainstorm"]) == 1
    err = capsys.readouterr().err
    assert err.startswith("speccontext: ") and len(err.splitlines()) == 1


def test_a_project_without_a_store_is_an_error_not_an_empty_context(tmp_path):
    with pytest.raises(ValueError, match="empty has no graph store here"):
        speccontext.build(projects.Project(name="empty", root=tmp_path), "sourdough")


def test_the_memory_s_titles_on_the_subject(bakery):
    from brain import lint
    index = lint.memory_index(bakery.root)
    index.parent.mkdir(parents=True)
    index.write_text("# Memory\n\n- [The sourdough schedule](x.md) — an hour late\n- [The till](y.md) — sticks\n",
                     encoding="utf-8")
    lessons_ = parts(bakery, "wi-oven-brainstorm")["lessons"]
    assert [x for x in lessons_ if x.startswith("- memory: ")] == [
        "- memory: [The sourdough schedule](x.md) — an hour late"]


@pytest.mark.parametrize("nid, title, yes", [
    ("wi-x", "Brainstorm: the shop", True), ("wi-x", "« Brainstorm » on ovens", True),
    ("wi-x-brainstorm", "Ovens", True), ("wi-x", 2026, False),
    ("wi-x", "Write down the brainstorm's answers", False), ("wi-x", "Brainstorming tools", False)])
def test_what_a_brainstorm_is(nid, title, yes):
    assert speccontext.is_brainstorm({"id": nid, "type": "WorkItem", "title": title}) is yes


def the_brief(project, nid):
    return brief.build(project, nid, coordinator="local_x", collisions_report=collisions.Report(["bakery"], ""))


def test_the_brief_of_a_brainstorm_holds_its_context_and_another_brief_does_not(bakery):
    b = the_brief(bakery, "wi-oven-brainstorm")
    text = brief.render(b)
    title = "## The context of the brainstorm (python -m brain.speccontext wi-oven-brainstorm --project bakery)"
    assert title in text and "**backlog (its neighbours: the work already filed)**" in text and "- wi-close [" in text
    assert text.index("## Its subgraph") < text.index(title) < text.index("## How to start")
    other = the_brief(bakery, "wi-close")
    assert other.context == [] and "The context of the brainstorm" not in brief.render(other)


def test_a_context_that_fails_never_stops_the_brief(bakery, monkeypatch):
    def boom(*a, **k):
        raise ValueError("no luck")
    monkeypatch.setattr(speccontext, "build", boom)
    assert the_brief(bakery, "wi-oven-brainstorm").context == [
        "- not read (ValueError: no luck): python -m brain.speccontext wi-oven-brainstorm --project bakery"]


def test_the_command_reads_an_item_or_words(bakery, capsys, monkeypatch):
    monkeypatch.chdir(bakery.root)
    assert speccontext.main(["wi-oven-brainstorm"]) == 0
    assert capsys.readouterr().out.startswith("context of wi-oven-brainstorm: Brainstorm: the sourdough oven")
    assert speccontext.main(["--project", "bakery", "sourdough", "schedule"]) == 0
    assert "context of « sourdough schedule »" in capsys.readouterr().out


def test_nothing_is_written(bakery):
    before = {f: f.read_bytes() for f in bakery.root.rglob("*") if f.is_file()}
    speccontext.build(bakery, "wi-oven-brainstorm")
    assert {f: f.read_bytes() for f in bakery.root.rglob("*") if f.is_file()} == before


def test_the_same_store_gives_the_same_lines(bakery):
    st = resume.Store.load(bakery.stores[0])
    one = speccontext.build(bakery, "wi-oven-brainstorm", st, bakery.stores[0], today="2026-11-01").lines()
    assert one == speccontext.build(bakery, "wi-oven-brainstorm", today="2026-11-01").lines()

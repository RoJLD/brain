import pytest
import yaml

from brain import cli, decisions, graph, milestones, resume

ORPHANS = ["wi-orph-dep", "wi-orph-none", "wi-orph-prop", "wi-orph-prop2", "wi-orph-spec", "wi-orph-theme",
           "wi-orph-tie"]


@pytest.fixture
def ms_store(store):
    """The store fixture with two pending milestones, a reached one, items in them and orphans of every kind."""
    schema = store / "schema.yaml"
    schema.write_text(schema.read_text(encoding="utf-8").replace("WorkItem: [todo, doing,", "WorkItem: [todo, doing, "
                                                                 "blocked,"), encoding="utf-8")
    nodes = store / "nodes" / "work.yaml"
    nodes.write_text(nodes.read_text(encoding="utf-8") + (
        "- {id: spec-y, type: Spec, status: active, title: \"Spec Y\"}\n"
        "- {id: ms-a, type: Milestone, status: pending, title: \"A\", props: {trigger: \"a\"}}\n"
        "- {id: ms-b, type: Milestone, status: pending, title: \"B\", props: {trigger: \"b\"}}\n"
        "- {id: ms-old, type: Milestone, status: reached, title: \"Old\", props: {trigger: \"o\"}}\n"
        "- {id: wi-in-a1, type: WorkItem, status: todo, title: \"In A\", props: {theme: \"3.1\"}}\n"
        "- {id: wi-in-a2, type: WorkItem, status: done, title: \"In A, done\"}\n"
        "- {id: wi-in-b1, type: WorkItem, status: todo, title: \"In B\", props: {theme: \"3.2\"}}\n"
        "- {id: wi-in-old, type: WorkItem, status: done, title: \"In Old\", props: {theme: \"3.2\"}}\n"
        "- {id: wi-gone, type: WorkItem, status: dropped, title: \"Dropped, in B\"}\n"
        "- {id: wi-orph-spec, type: WorkItem, status: todo, title: \"Spec X\"}\n"
        "- {id: wi-orph-dep, type: WorkItem, status: blocked, title: \"After B1\"}\n"
        "- {id: wi-orph-theme, type: WorkItem, status: todo, title: \"Theme\", props: {theme: \"3.2, 3.9\"}}\n"
        "- {id: wi-orph-none, type: WorkItem, status: doing, title: \"Nothing\"}\n"
        "- {id: wi-orph-prop, type: WorkItem, status: todo,\n"
        "   title: \"Waits on a new milestone\",\n"
        "   props: {priority_proposed: P2, milestone_proposed: ms-new}}\n"
        "- {id: wi-orph-prop2, type: WorkItem, status: todo, title: \"Proposed B\",\n"
        "   props: {milestone_proposed: ms-b}}\n"
        "- {id: wi-orph-tie, type: WorkItem, status: todo, title: \"Tie\"}\n"
        "- {id: wi-loose-done, type: WorkItem, status: done, title: \"Done, no milestone\"}\n"), encoding="utf-8")
    edges = store / "edges" / "work.yaml"
    edges.write_text(edges.read_text(encoding="utf-8") + (
        "- {from: wi-one, to: ms-a, type: part_of}\n"
        "- {from: wi-two, to: ms-b, type: part_of}\n"
        "- {from: wi-in-a1, to: ms-a, type: part_of}\n"
        "- {from: wi-in-a1, to: spec-x, type: specified_by}\n"
        "- {from: wi-in-a2, to: ms-a, type: part_of}\n"
        "- {from: wi-in-a2, to: spec-x, type: specified_by}\n"
        "- {from: wi-in-b1, to: ms-b, type: part_of}\n"
        "- {from: wi-in-b1, to: spec-x, type: specified_by}\n"
        "- {from: wi-in-old, to: ms-old, type: part_of}\n"
        "- {from: wi-gone, to: ms-b, type: part_of}\n"
        "- {from: wi-gone, to: spec-x, type: specified_by}\n"
        "- {from: wi-gone, to: spec-y, type: specified_by}\n"
        "- {from: wi-orph-spec, to: spec-x, type: specified_by}\n"
        "- {from: wi-orph-dep, to: wi-in-b1, type: depends_on}\n"
        "- {from: wi-orph-prop2, to: spec-x, type: specified_by}\n"
        "- {from: wi-orph-tie, to: spec-y, type: specified_by}\n"
        "- {from: wi-one, to: spec-y, type: specified_by}\n"
        "- {from: wi-two, to: spec-y, type: specified_by}\n"
        "- {from: wi-two, to: wi-orph-tie, type: depends_on}\n"), encoding="utf-8")
    return store


def _nodes(store):
    return {n["id"]: n for n in yaml.safe_load((store / "nodes" / "work.yaml").read_text(encoding="utf-8"))}


def _edges(store):
    return yaml.safe_load((store / "edges" / "work.yaml").read_text(encoding="utf-8"))


def test_orphans_and_signals_in_order(ms_store):
    ix = milestones.index(ms_store)
    assert ix.orphans() == ORPHANS  # done items, items in a milestone and dropped ones are not orphans
    got = {o: ix.suggest(o) for o in ORPHANS}
    # spec-x: wi-one (ms-a), wi-in-a1 and wi-in-a2 (ms-a), wi-in-b1 (ms-b); the dropped wi-gone does not count
    assert got["wi-orph-spec"] == milestones.Suggestion("ms-a", "spec", "spec spec-x: 3 of 5 item(s) in ms-a")
    assert got["wi-orph-dep"] == milestones.Suggestion("ms-b", "depends_on", "depends_on: 1 of 1 neighbour(s) in ms-b")
    # theme 3.2 with no spec: wi-in-old (a reached milestone: not a candidate); wi-in-b1's 3.2 is spec-x's
    assert got["wi-orph-theme"] is None
    assert got["wi-orph-none"] is None
    # spec-y ties ms-a (wi-one) and ms-b (wi-two); wi-two is also a depends_on neighbour: ms-b
    assert got["wi-orph-tie"].milestone == "ms-b" and got["wi-orph-tie"].signal == "spec"


def test_a_section_number_is_a_theme_of_its_own_spec_only(ms_store):
    """wi-brain-milestone-at-creation: 3.2 of one spec is not 3.2 of another; a word is one theme everywhere."""
    def add(nid, theme, spec="", milestone=""):
        graph.add_item(ms_store, nid, nid, props={"theme": theme}, spec=spec, milestone=milestone)
    graph.add_item(ms_store, "spec-z", "Spec Z", node_type="Spec", status="active")
    add("wi-z", "3.2, observability", "spec-z", "ms-a")
    add("wi-bare1", "3.2", milestone="ms-b")
    add("wi-bare2", "3.2")
    add("wi-word", "observability", "spec-y")
    ix = milestones.index(ms_store)
    assert ix.theme_keys("wi-z") == [("spec-z", "3.2"), ("", "observability")]
    assert ix.theme_keys("wi-bare2") == [("", "3.2")] and ix.by_theme[("spec-z", "3.2")] == {"wi-z"}
    # the others with 3.2 and no spec: wi-bare1 (ms-b), wi-in-old, wi-orph-theme; never spec-x's or spec-z's
    assert ix.suggest("wi-bare2") == milestones.Suggestion("ms-b", "theme", "theme 3.2: 1 of 3 item(s) in ms-b")
    assert ix.by_theme[("", "observability")] == {"wi-z", "wi-word"}   # a word: whatever the spec
    graph.add_item(ms_store, "spec-w", "Spec W", node_type="Spec", status="active")
    for n, ms in (("1", "ms-a"), ("2", "ms-b"), ("3", "")):   # its spec ties ms-a and ms-b: the section decides
        add(f"wi-w{n}", "4.1b" if n != "1" else "2", "spec-w", ms)
    assert milestones.index(ms_store).suggest("wi-w3").milestone == "ms-b"
    assert milestones.index(ms_store).suggest("wi-w3").reason.startswith("spec spec-w: ")
    for text, section in (("3.11", True), ("5", True), ("4.1b", True), ("3 bis", True), ("spec-x 3.1", False),
                          ("3d", False), ("graph", False)):
        assert bool(milestones.SECTION.fullmatch(text)) == section, text


def test_orphan_rows_keep_existing_proposals(ms_store):
    rows = {r.id: r for r in milestones.suggest(ms_store)}
    assert rows["wi-orph-prop"].line() == ("wi-orph-prop [todo]: ms-new? (proposed; not a milestone yet: "
                                           "brain milestone add)")
    assert rows["wi-orph-prop2"].line() == ("wi-orph-prop2 [todo]: ms-b? (proposed; the signals say ms-a? "
                                            "(spec spec-x: 3 of 5 item(s) in ms-a))")
    assert rows["wi-orph-spec"].line() == "wi-orph-spec [todo]: ms-a? (new: spec spec-x: 3 of 5 item(s) in ms-a)"
    assert rows["wi-orph-none"].line().endswith("no signal (brain milestone add, or apply --set wi-orph-none=MS)")


def test_suggest_write_stores_new_proposals_only(ms_store):
    before = _nodes(ms_store)
    milestones.suggest(ms_store, only=["wi-orph-spec", "wi-orph-prop", "wi-orph-none"], write=True)
    after = _nodes(ms_store)
    assert after["wi-orph-spec"]["props"] == {"milestone_proposed": "ms-a",
                                              "milestone_reason": "spec spec-x: 3 of 5 item(s) in ms-a"}
    assert after["wi-orph-prop"] == before["wi-orph-prop"]  # an existing proposal is never overwritten
    assert after["wi-orph-none"] == before["wi-orph-none"]  # no signal, nothing written
    assert {k: v for k, v in after.items() if k != "wi-orph-spec"} == \
        {k: v for k, v in before.items() if k != "wi-orph-spec"}
    with pytest.raises(graph.GraphError, match="unknown ids: wi-nope"):
        milestones.suggest(ms_store, only=["wi-nope"])


def test_apply_plans_then_writes_validated_edges(ms_store):
    nodes_text = (ms_store / "nodes" / "work.yaml").read_text(encoding="utf-8")
    plan = milestones.apply(ms_store)
    assert [c.line() for c in plan] == ["wi-orph-prop2: ms-b? -> ms-b"]  # ms-new does not exist yet
    assert (ms_store / "nodes" / "work.yaml").read_text(encoding="utf-8") == nodes_text  # no --write, no change
    changes = milestones.apply(ms_store, overrides={"wi-orph-none": "ms-a", "wi-orph-prop2": "ms-a"}, write=True,
                               today="2026-11-02")
    assert [c.line() for c in changes] == ["wi-orph-none: -? -> ms-a (Ada's value)",
                                           "wi-orph-prop2: ms-b? -> ms-a (Ada's value)"]
    assert _edges(ms_store)[-2:] == [{"from": "wi-orph-none", "to": "ms-a", "type": "part_of"},
                                     {"from": "wi-orph-prop2", "to": "ms-a", "type": "part_of"}]
    text = (ms_store / "edges" / "work.yaml").read_text(encoding="utf-8")
    assert "# 2026-11-02: brain milestone apply (validated by Ada)" in text
    nodes = _nodes(ms_store)
    assert "props" not in nodes["wi-orph-prop2"]  # the proposal is cleared once the edge is written
    assert nodes["wi-orph-prop"]["props"]["milestone_proposed"] == "ms-new"
    assert milestones.waiting(ms_store) == ["wi-orph-prop: ms-new?"]
    assert milestones.index(ms_store).orphans() == ["wi-orph-dep", "wi-orph-prop", "wi-orph-spec", "wi-orph-theme",
                                                    "wi-orph-tie"]


def test_apply_only_skip_and_refusals(ms_store):
    graph.set_item(ms_store, "wi-orph-spec", ["milestone_proposed=ms-a"])
    assert [c.id for c in milestones.apply(ms_store, only=["wi-orph-spec"])] == ["wi-orph-spec"]
    assert [c.id for c in milestones.apply(ms_store, skip=["wi-orph-spec"])] == ["wi-orph-prop2"]
    with pytest.raises(graph.GraphError, match="unknown ids"):
        milestones.apply(ms_store, only=["wi-nope"])
    with pytest.raises(graph.GraphError, match="not a milestone"):
        milestones.apply(ms_store, overrides={"wi-orph-none": "ms-new"})
    graph.link(ms_store, "wi-orph-spec", "part_of", "ms-a")  # attached by hand meanwhile: only the prop is cleared
    change = milestones.apply(ms_store, only=["wi-orph-spec"], write=True)[0]
    assert change.linked and change.line().endswith("(already linked: proposal cleared)")
    assert sum(1 for e in _edges(ms_store) if (e["from"], e["to"]) == ("wi-orph-spec", "ms-a")) == 1
    assert "props" not in _nodes(ms_store)["wi-orph-spec"]


def test_orphan_lines_group_by_proposal(ms_store, monkeypatch):
    lines = milestones.orphan_lines(ms_store)
    assert lines[0] == ("warning: 7 open item(s) attached to no milestone, outside the roadmap "
                        "(brain milestone suggest)")
    assert lines[1] == ("  proposed, waiting on Ada (then brain milestone apply --write): ms-b? wi-orph-prop2; "
                        "ms-new? (not a milestone yet: brain milestone add) wi-orph-prop")
    assert lines[2] == ("  no proposal (brain milestone suggest --write): wi-orph-dep, wi-orph-none, wi-orph-spec, "
                        "wi-orph-theme, wi-orph-tie")
    monkeypatch.setattr(milestones, "LIST_MAX", 2)
    assert milestones.orphan_lines(ms_store)[2].endswith(": wi-orph-dep, wi-orph-none and 3 more")
    section = resume._milestones(resume.Store.load(ms_store))
    assert "Outside every milestone: 7 open item(s), 2 with a proposal waiting on Ada (`brain milestone " \
           "suggest`)." in section.lines


def test_orphan_lines_silent_without_milestones(store):
    text = (store / "nodes" / "work.yaml").read_text(encoding="utf-8")  # the fixture's only milestone, ms-x, removed
    (store / "nodes" / "work.yaml").write_text(text[:text.index("- {id: ms-x,")] + text[text.index("# --- items"):],
                                               encoding="utf-8")
    assert milestones.index(store).orphans() == ["wi-one", "wi-two"]
    assert milestones.orphan_lines(store) == []


def test_add_asks_then_creates_once_the_owner_chose_it(ms_store):
    root = ms_store.parents[1]
    ddr, kept = milestones.ask(root, ms_store, "ms-new", title="New one", trigger="x runs: y", why="none fits",
                               items=["wi-orph-prop", "wi-orph-none", "wi-orph-prop2"], at="2026-11-02T10:00:00Z",
                               project="demo")
    assert ddr["id"] == "ddr-2026-11-02-new-milestone-ms-new" and ddr["title"] == "New milestone ms-new?"
    labels = [o["label"] for o in ddr["options"]]
    assert labels == ["Create ms-new", "Use ms-a", "No milestone"]
    assert ddr["options"][0]["consequences"] == ("«New one», reached when: x runs: y; part_of it: wi-orph-prop, "
                                                 "wi-orph-none, wi-orph-prop2")
    assert kept == ["wi-orph-prop2 (ms-b?)"]  # its own proposal stays
    nodes = _nodes(ms_store)
    assert nodes["wi-orph-none"]["props"] == {"milestone_proposed": "ms-new",
                                              "milestone_reason": "new milestone, ddr-2026-11-02-new-milestone-ms-new"}
    assert nodes["wi-orph-prop2"]["props"] == {"milestone_proposed": "ms-b"}
    assert milestones.milestone_ddr(root, "ms-new")["id"] == ddr["id"]
    assert milestones.ddr_note(root, "ms-new") == f"{ddr['id']} [pending]"

    with pytest.raises(milestones.Pending) as waiting:
        milestones.create(root, ms_store, "ms-new", ddr, title="New one", trigger="x runs: y", items=[])
    assert not waiting.value.answered and "waits on Ada" in str(waiting.value)

    ddr = decisions.answer(root, ddr["id"], ["2"], at="2026-11-02T11:00:00Z")
    with pytest.raises(milestones.Pending, match="not the creation") as refused:
        milestones.create(root, ms_store, "ms-new", ddr, title="New one", trigger="x runs: y", items=[])
    assert refused.value.answered
    assert "ms-new" not in _nodes(ms_store)

    ddr = decisions.answer(root, ddr["id"], ["Create"], at="2026-11-03T09:00:00Z", again=True)
    changes = milestones.create(root, ms_store, "ms-new", ddr, title="New one", trigger="x runs: y", items=[],
                                parent="ms-a", today="2026-11-03")
    assert [c.id for c in changes] == ["wi-orph-prop", "wi-orph-none", "wi-orph-prop2"]  # the DDR's items
    nodes = _nodes(ms_store)
    assert nodes["ms-new"] == {"id": "ms-new", "type": "Milestone", "status": "pending", "title": "New one",
                               "props": {"trigger": "x runs: y",
                                         "decided": "Ada, 2026-11-03 (ddr-2026-11-02-new-milestone-ms-new)"}}
    assert nodes["wi-orph-prop"]["props"] == {"priority_proposed": "P2"}
    edges = _edges(ms_store)
    assert {"from": "ms-new", "to": "ms-a", "type": "part_of"} in edges
    assert edges[-3:] == [{"from": i, "to": "ms-new", "type": "part_of"}
                          for i in ("wi-orph-prop", "wi-orph-none", "wi-orph-prop2")]
    # run again: the milestone and its edges exist, nothing is duplicated
    again = milestones.create(root, ms_store, "ms-new", ddr, title="New one", trigger="x runs: y", items=[])
    assert all(c.linked for c in again) and len(_edges(ms_store)) == len(edges)


def test_add_finds_a_ddr_asked_by_hand(ms_store):
    root = ms_store.parents[1]
    ddr, _ = decisions.ask(root, title="Q6 — New milestone ms-new?", question="?", why="w", at="2026-11-02T10:00:00Z",
                           options=["Créer ms-new: x", "Élargir ms-b: y"], items=["wi-orph-prop"], slug="tiers")
    assert milestones.milestone_ddr(root, "ms-new")["id"] == "ddr-2026-11-02-tiers"
    assert milestones.milestone_ddr(root, "ms-ne") is None and milestones.milestone_ddr(root, "ms-b") is None
    ddr = decisions.answer(root, ddr["id"], ["1"], at="2026-11-02T11:00:00Z")
    changes = milestones.create(root, ms_store, "ms-new", ddr, title="New", trigger="t", items=[])
    assert [c.id for c in changes] == ["wi-orph-prop"]


def test_cli_milestone_commands(ms_store, monkeypatch, capsys):
    root = ms_store.parents[1]
    base = ["--root", str(root), "milestone"]
    assert cli.main(base + ["suggest"]) == 0
    out = capsys.readouterr().out
    assert "wi-orph-spec [todo]: ms-a? (new: spec spec-x" in out
    assert "suggest: 7 open item(s) attached to no milestone, 2 proposed already, 3 new suggestion(s) " \
           "(not written: --write)" in out
    assert cli.main(base + ["suggest", "--only", "wi-orph-spec,wi-orph-dep", "--write"]) == 0
    assert _nodes(ms_store)["wi-orph-dep"]["props"]["milestone_proposed"] == "ms-b"
    assert cli.main(base + ["apply", "--skip", "wi-orph-prop2"]) == 0
    out = capsys.readouterr().out
    assert "wi-orph-dep: ms-b? -> ms-b\nwi-orph-spec: ms-a? -> ms-a\napply: 2 change(s) (not written" in out
    assert "left as proposals (milestone not created yet: brain milestone add): wi-orph-prop: ms-new?" in out
    assert cli.main(base + ["apply", "--set", "wi-orph-none=ms-a", "--only", "wi-orph-dep", "--write"]) == 0
    assert {"from": "wi-orph-none", "to": "ms-a", "type": "part_of"} in _edges(ms_store)
    assert cli.main(base + ["apply", "--set", "wi-orph-none=ms-nope"]) == 1
    assert cli.main(base + ["add", "ms-a", "--title", "t", "--trigger", "t"]) == 1  # exists already
    assert cli.main(base + ["add", "ms-new", "--title", "t", "--trigger", "t"]) == 1  # --why needed to ask
    assert cli.main(base + ["add", "ms-new", "--title", "New", "--trigger", "t", "--item", "wi-orph-prop",
                            "--why", "none fits", "--at", "2026-11-02T10:00:00Z"]) == 0
    assert "asked ddr-2026-11-02-new-milestone-ms-new" in capsys.readouterr().out
    assert (root / "notes" / "decision_queue.md").is_file()
    assert cli.main(base + ["add", "ms-new", "--title", "New", "--trigger", "t"]) == 0
    assert "waits on Ada" in capsys.readouterr().out
    decisions.answer(root, "new-milestone-ms-new", ["1"], at="2026-11-02T11:00:00Z")
    assert cli.main(base + ["add", "ms-new", "--title", "New", "--trigger", "t"]) == 0
    assert "add: ms-new in the graph, 1 item(s) part of it" in capsys.readouterr().out
    assert _nodes(ms_store)["ms-new"]["type"] == "Milestone"


def test_item_add_writes_the_proposal_and_check_flags_orphans(ms_store, monkeypatch, capsys):
    root = ms_store.parents[1]
    assert cli.main(["--root", str(root), "item", "add", "wi-fresh", "--title", "Fresh", "--spec", "spec-x"]) == 0
    out = capsys.readouterr().out
    assert "milestone: none given; proposed ms-a? (spec spec-x: 3 of 6 item(s) in ms-a); not validated: Ada " \
           "validates it with brain milestone apply --only wi-fresh --write (another: --set wi-fresh=MS)" in out
    props = _nodes(ms_store)["wi-fresh"]["props"]
    assert (props["milestone_proposed"], props["milestone_reason"]) == ("ms-a", "spec spec-x: 3 of 6 item(s) in ms-a")
    assert not [e for e in _edges(ms_store) if e["from"] == "wi-fresh" and e["type"] == "part_of"]   # never alone
    assert cli.main(["--root", str(root), "item", "add", "wi-lone", "--title", "Lone"]) == 0
    assert "no signal suggests one" in capsys.readouterr().out
    assert "milestone_proposed" not in _nodes(ms_store)["wi-lone"]["props"]
    assert cli.main(["--root", str(root), "item", "add", "wi-placed", "--title", "P", "--milestone", "ms-a"]) == 0
    assert "milestone:" not in capsys.readouterr().out
    monkeypatch.setattr(graph, "research_graph", lambda *a: 0)
    assert cli.main(["--root", str(root), "check"]) == 0  # a warning, not an error
    assert "warning: 9 open item(s) attached to no milestone" in capsys.readouterr().out


def test_item_add_keeps_the_proposal_given_and_proposes_none_on_a_closed_item(ms_store, capsys):
    base = ["--root", str(ms_store.parents[1]), "item", "add"]
    assert cli.main([*base, "wi-mine", "--title", "M", "--spec", "spec-x", "--prop", "milestone_proposed=ms-b"]) == 0
    assert _nodes(ms_store)["wi-mine"]["props"]["milestone_proposed"] == "ms-b"
    assert cli.main([*base, "wi-past", "--title", "P", "--spec", "spec-x", "--status", "done"]) == 0
    assert "milestone_proposed" not in _nodes(ms_store)["wi-past"]["props"]
    assert "milestone:" not in capsys.readouterr().out


def test_item_add_says_a_proposal_it_could_not_write(ms_store, monkeypatch, capsys):
    real = graph.set_item

    def set_item(store, nid, assign):
        if any(a.startswith("milestone_proposed=") for a in assign):
            raise OSError(22, "Invalid argument")
        return real(store, nid, assign)
    monkeypatch.setattr(graph, "set_item", set_item)
    assert cli.main(["--root", str(ms_store.parents[1]), "item", "add", "wi-fresh", "--title", "F", "--spec",
                     "spec-x"]) == 0
    out = capsys.readouterr().out
    assert "add: wi-fresh [todo]" in out and "suggested ms-a?" in out and "not written: " in out
    assert "brain milestone suggest --write --only wi-fresh" in out and "priority: none given; proposed" in out


def test_the_signals_own_proposal_moves_with_them_and_a_given_one_does_not(ms_store, capsys):
    """Written at creation from the links the item had that day, it must not outlive them: brain milestone suggest
    --write moves it, brain milestone add --item replaces it; a proposal that was given stays."""
    root = ms_store.parents[1]
    base = ["--root", str(root)]
    for nid in ("wi-guess", "wi-asked"):
        assert cli.main([*base, "item", "add", nid, "--title", nid, "--after", "wi-in-b1"]) == 0
    assert _nodes(ms_store)["wi-guess"]["props"]["milestone_proposed"] == "ms-b"
    assert cli.main([*base, "item", "add", "wi-given", "--title", "G", "--spec", "spec-x", "--prop",
                     "milestone_proposed=ms-b", "--prop", "milestone_reason=Ada said so"]) == 0
    assert cli.main([*base, "item", "link", "wi-guess", "specified_by", "spec-x"]) == 0
    capsys.readouterr()
    assert cli.main([*base, "milestone", "suggest", "--only", "wi-guess"]) == 0
    assert "wi-guess [todo]: ms-b? (proposed by the signals, which now say ms-a? (spec spec-x: " in \
        capsys.readouterr().out
    assert cli.main([*base, "milestone", "suggest", "--only", "wi-guess,wi-given", "--write"]) == 0
    out = capsys.readouterr().out
    assert "wi-guess [todo]: ms-a? (moved with the signals from ms-b?: spec spec-x: " in out
    assert "wi-given [todo]: ms-b? (proposed; the signals say ms-a? " in out
    nodes = _nodes(ms_store)
    assert nodes["wi-guess"]["props"]["milestone_proposed"] == "ms-a"
    assert milestones.by_signals(nodes["wi-guess"]) and not milestones.by_signals(nodes["wi-given"])
    assert nodes["wi-given"]["props"]["milestone_proposed"] == "ms-b"
    ddr, kept = milestones.ask(root, ms_store, "ms-brandnew", title="New", trigger="t", items=["wi-asked", "wi-given"],
                               why="none fits", at="2026-11-02T10:00:00Z")
    assert kept == ["wi-given (ms-b?)"]
    assert _nodes(ms_store)["wi-asked"]["props"]["milestone_proposed"] == "ms-brandnew"
    assert not milestones.by_signals(_nodes(ms_store)["wi-asked"])   # asked for: it stays


def test_every_reason_the_signals_write_is_known_as_theirs(ms_store):
    graph.add_item(ms_store, "spec-q", "Spec Q", node_type="Spec", status="active")
    graph.add_item(ms_store, "wi-t1", "T", props={"theme": "word"}, milestone="ms-a")
    graph.add_item(ms_store, "wi-t2", "T", props={"theme": "3.2, word"}, spec="spec-q")
    ix = milestones.index(ms_store)
    said = [s for s in map(ix.suggest, [*ORPHANS, "wi-t2"]) if s]
    assert {s.signal for s in said} == set(milestones.SIGNALS)
    assert said[-1].reason == "theme 3.2 of spec-q, word: 1 of 1 item(s) in ms-a"
    for s in said:
        assert milestones.by_signals({"props": {"milestone_proposed": s.milestone, "milestone_reason": s.reason}}), s
        assert not milestones.by_signals({"props": {"milestone_proposed": "ms-other", "milestone_reason": s.reason}})
    assert not milestones.by_signals({"props": {"milestone_proposed": "ms-a"}}) and not milestones.by_signals({})


def _guess(ms_store, nid):
    """An open item whose proposal, ms-b, the signals wrote at its creation."""
    root = str(ms_store.parents[1])
    assert cli.main(["--root", root, "item", "add", nid, "--title", nid, "--after", "wi-in-b1"]) == 0
    node = _nodes(ms_store)[nid]
    assert milestones.by_signals(node) and node["props"]["milestone_proposed"] == "ms-b"


def _part_of(ms_store, nid):
    return [e["to"] for e in _edges(ms_store) if e["from"] == nid and e["type"] == "part_of"]


@pytest.mark.parametrize("case, why", [
    ("placed", "the item is in ms-a"), ("wave", "the item is in ms-w1"), ("closed", "the item is done"),
    ("reached", "ms-b is reached"), ("dropped", "ms-b is dropped")])
def test_apply_attaches_no_guess_that_no_longer_stands(ms_store, capsys, case, why):
    """Every new item carries the signals' guess: brain milestone apply, which brain check names, must not attach it
    beside the owner's own milestone, nor on a closed item, nor stop on a milestone dropped since."""
    base = ["--root", str(ms_store.parents[1])]
    _guess(ms_store, "wi-guess")
    if case == "wave":
        graph.add_item(ms_store, "ms-w1", "Wave 1", node_type="Milestone", status="pending", props={"kind": "wave"})
    if case in ("placed", "wave"):
        assert cli.main([*base, "item", "link", "wi-guess", "part_of", "ms-a" if case == "placed" else "ms-w1"]) == 0
    elif case == "closed":
        graph.set_item(ms_store, "wi-guess", ["status=done"])
    else:
        f = ms_store / "nodes" / "work.yaml"   # by hand: this schema does not know a dropped milestone, others do
        text, pending = f.read_text(encoding="utf-8"), "id: ms-b, type: Milestone, status: pending"
        assert pending in text
        f.write_text(text.replace(pending, f"id: ms-b, type: Milestone, status: {case}"), encoding="utf-8")
    before = _part_of(ms_store, "wi-guess")
    apply = [*base, "milestone", "apply", "--only", "wi-guess"]
    capsys.readouterr()
    assert cli.main(apply) == 0
    said = f"wi-guess: ms-b? cleared, not attached: a guess of the signals, and {why}\n"
    assert said in capsys.readouterr().out
    assert "milestone_proposed" in _nodes(ms_store)["wi-guess"]["props"]   # the plan writes nothing
    assert cli.main([*apply, "--write"]) == 0
    assert said in capsys.readouterr().out and _part_of(ms_store, "wi-guess") == before
    assert not {"milestone_proposed", "milestone_reason"} & set(_nodes(ms_store)["wi-guess"].get("props", {}))


def test_the_generated_board_shows_the_proposals_brain_check_says_wait(ms_store):
    """research_graph's board and brain's own rule (Index.outdated) agree on every shape of proposal."""
    from research_graph import kanban, loader
    assert kanban.GUESSED.pattern == milestones.SIGNALLED.pattern
    schema = ms_store / "schema.yaml"
    schema.write_text(schema.read_text(encoding="utf-8").replace("statuses: [", "statuses: [blocked, ")
                      .replace("Milestone: [", "Milestone: [dropped, "), encoding="utf-8")
    with (ms_store / "nodes" / "work.yaml").open("a", encoding="utf-8") as f:
        f.write("- {id: ms-w, type: Milestone, status: pending, title: W, props: {trigger: w, kind: wave}}\n"
                "- {id: ms-d, type: Milestone, status: dropped, title: D, props: {trigger: d}}\n")
        for ms in ("ms-a", "ms-old", "ms-d", "ms-w", "ms-none", "ms-a (a step)"):
            for how, reason in (("guess", f"theme 3.2: 1 of 2 item(s) in {ms}"), ("given", "said so")):
                f.write(f"- {{id: wi-{how}-{ms.replace(' ', '').strip(')').replace('(', '-')}, type: WorkItem, "
                        f"status: todo, title: T, props: {{milestone_proposed: \"{ms}\", "
                        f"milestone_reason: \"{reason}\"}}}}\n")
    ix = milestones.index(ms_store)
    wait = {o: ix.orphan(o).proposed for o in ix.orphans() if ix.orphan(o).proposed and not ix.outdated(o)}
    board = kanban.render_kanban(loader.load_store(ms_store)).split("## No milestone")[1]
    assert len(wait) >= 8 and "wi-given-ms-old" in wait and "wi-guess-ms-old" not in wait
    for o in ix.orphans():
        line = next(x for x in board.splitlines() if f" {o} " in x)
        assert (f"({wait[o]}?)" in line) if o in wait else ("?)" not in line), line


def test_apply_still_attaches_a_guess_that_stands_and_what_the_owner_says(ms_store):
    for nid in ("wi-g1", "wi-g2", "wi-g3"):
        _guess(ms_store, nid)
    graph.link(ms_store, "wi-g2", "part_of", "ms-a")
    graph.link(ms_store, "wi-g3", "part_of", "ms-b")   # the one it guessed, by hand
    changes = milestones.apply(ms_store, only=["wi-g1", "wi-g3"], overrides={"wi-g2": "ms-b"}, write=True)
    assert [(c.id, c.milestone, c.linked) for c in changes] == [("wi-g1", "ms-b", False), ("wi-g2", "ms-b", False),
                                                                ("wi-g3", "ms-b", True)]
    assert [_part_of(ms_store, n) for n in ("wi-g1", "wi-g2", "wi-g3")] == [["ms-b"], ["ms-a", "ms-b"], ["ms-b"]]
    given = {"milestone_proposed": "ms-b", "milestone_reason": "Ada: spec spec-x: 3 of 6 item(s) in ms-b"}
    graph.add_item(ms_store, "wi-done", "D", status="done", props=given)   # given: as before
    assert [(c.id, c.milestone) for c in milestones.apply(ms_store, only=["wi-done"])] == [("wi-done", "ms-b")]


def test_a_guess_linked_by_hand_to_a_milestone_dropped_since_does_not_stop_apply(ms_store):
    _guess(ms_store, "wi-guess")
    graph.link(ms_store, "wi-guess", "part_of", "ms-b")
    f = ms_store / "nodes" / "work.yaml"
    text = f.read_text(encoding="utf-8")
    dropped = text.replace("id: ms-b, type: Milestone, status: pending", "id: ms-b, type: Milestone, status: dropped")
    f.write_text(dropped, encoding="utf-8")
    (change,) = milestones.apply(ms_store, only=["wi-guess"], write=True)
    assert change.line() == "wi-guess: ms-b? -> ms-b (already linked: proposal cleared)"
    assert _part_of(ms_store, "wi-guess") == ["ms-b"]


def test_a_guess_the_signals_no_longer_say_is_cleared(ms_store, capsys):
    """Its milestone reached since, and no other signal: neither kept, nor shown as waiting on the owner."""
    base = ["--root", str(ms_store.parents[1]), "milestone", "suggest", "--only", "wi-guess"]
    _guess(ms_store, "wi-guess")
    graph.set_item(ms_store, "ms-b", ["status=reached"])
    lines = milestones.orphan_lines(ms_store)
    assert "wi-guess" not in next(x for x in lines if "proposed, waiting on" in x)
    assert "wi-guess" in next(x for x in lines if "no proposal" in x)
    capsys.readouterr()
    assert cli.main(base) == 0
    out = capsys.readouterr().out
    assert "ms-b? (proposed by the signals, which say nothing any more: suggest --write clears it)" in out
    assert "1 proposed already, 0 new suggestion(s), 1 cleared (not written: --write)" in out
    assert cli.main([*base, "--write"]) == 0
    out = capsys.readouterr().out
    assert "wi-guess [todo]: no signal any more (ms-b? cleared)" in out
    assert "0 proposed already, 0 new suggestion(s), 1 cleared written; then brain sync" in out
    assert not {"milestone_proposed", "milestone_reason"} & set(_nodes(ms_store)["wi-guess"].get("props", {}))


def test_a_run_that_only_moves_a_guess_says_whether_it_is_written(ms_store, capsys):
    base = ["--root", str(ms_store.parents[1]), "milestone", "suggest", "--only", "wi-guess"]
    _guess(ms_store, "wi-guess")
    graph.link(ms_store, "wi-guess", "specified_by", "spec-x")
    capsys.readouterr()
    assert cli.main(base) == 0
    assert "0 new suggestion(s), 1 moved with the signals (not written: --write)" in capsys.readouterr().out
    assert cli.main([*base, "--write"]) == 0
    assert "0 new suggestion(s), 1 moved with the signals written; then brain sync" in capsys.readouterr().out
    text = (ms_store / "nodes" / "work.yaml").read_text(encoding="utf-8")
    (row,) = milestones.suggest(ms_store, only=["wi-guess"], write=True)   # they agree now: nothing moves
    assert not row.was and "the signals agree" in row.line()
    assert (ms_store / "nodes" / "work.yaml").read_text(encoding="utf-8") == text
    assert cli.main([*base, "--write"]) == 0
    assert "1 proposed already, 0 new suggestion(s)\n" in capsys.readouterr().out


def test_a_guess_for_a_milestone_that_is_gone_moves_to_one_that_exists(ms_store):
    graph.set_item(ms_store, "wi-orph-spec", ["milestone_proposed=ms-gone",
                                              "milestone_reason=spec spec-x: 1 of 1 item(s) in ms-gone"])
    assert "wi-orph-spec: ms-gone?" not in milestones.waiting(ms_store)
    (row,) = milestones.suggest(ms_store, only=["wi-orph-spec"], write=True)
    assert (row.was, row.proposed, row.exists) == ("ms-gone", "ms-a", True)


def test_typing_the_same_proposal_gives_it(ms_store):
    base = ["--root", str(ms_store.parents[1]), "item", "set", "wi-guess"]
    _guess(ms_store, "wi-guess")
    assert cli.main([*base, "status=doing"]) == 0
    assert milestones.by_signals(_nodes(ms_store)["wi-guess"])   # another property: still a guess
    assert cli.main([*base, "props.milestone_proposed=ms-b"]) == 0
    props = _nodes(ms_store)["wi-guess"]["props"]
    assert props["milestone_proposed"] == "ms-b" and "milestone_reason" not in props
    graph.link(ms_store, "wi-guess", "specified_by", "spec-x")
    (row,) = milestones.suggest(ms_store, only=["wi-guess"], write=True)
    assert row.proposed == "ms-b" and "the signals say ms-a?" in row.line()
    assert cli.main([*base, "milestone_proposed=ms-b", "milestone_reason=Ada said so"]) == 0
    assert cli.main([*base, "milestone_proposed=ms-a"]) == 0   # that reason is not the signals': kept
    assert _nodes(ms_store)["wi-guess"]["props"]["milestone_reason"] == "Ada said so"
    assert cli.main([*base[:-1], "wi-nope", "milestone_proposed=ms-a"]) == 1


def test_a_reason_folded_by_yaml_is_still_the_signals_and_a_quoted_one_is_not():
    def said(reason):
        return milestones.by_signals({"props": {"milestone_proposed": "ms-a", "milestone_reason": reason}})
    assert said("spec spec-x:  3 of 6\n  item(s) in ms-a")
    assert not said("Ada: spec spec-x: 3 of 6 item(s) in ms-a")
    assert not said("spec spec-x: 3 of 6 item(s) in ms-a, says Ada")


def test_a_section_groups_by_each_spec_of_an_item(ms_store):
    for spec in ("spec-m", "spec-n"):
        graph.add_item(ms_store, spec, spec, node_type="Spec", status="active")
    graph.add_item(ms_store, "wi-two-specs", "T", props={"theme": "3.2"}, spec="spec-m")
    graph.link(ms_store, "wi-two-specs", "specified_by", "spec-n")
    assert milestones.index(ms_store).theme_keys("wi-two-specs") == [("spec-m", "3.2"), ("spec-n", "3.2")]


def test_a_milestone_declined_takes_its_proposals_back(ms_store, capsys):
    root = ms_store.parents[1]
    add = ["--root", str(root), "milestone", "add", "ms-new", "--title", "New", "--trigger", "t"]
    _guess(ms_store, "wi-guess")
    graph.set_item(ms_store, "wi-orph-prop", ["milestone_reason=Ada, by hand"])   # ms-new already, not by the question
    assert cli.main([*add, "--item", "wi-guess,wi-orph-none,wi-orph-prop", "--why", "none fits", "--at",
                     "2026-11-02T10:00:00Z"]) == 0
    nodes = _nodes(ms_store)
    assert [nodes[n]["props"]["milestone_proposed"] for n in ("wi-guess", "wi-orph-none")] == ["ms-new"] * 2
    assert nodes["wi-orph-prop"]["props"]["milestone_reason"] == "Ada, by hand"   # the same proposal: not rewritten
    decisions.answer(root, "new-milestone-ms-new", ["No milestone"], at="2026-11-02T11:00:00Z")
    capsys.readouterr()
    assert cli.main(add) == 1
    err = capsys.readouterr().err
    assert "not the creation of ms-new" in err and "ms-new? is taken back from wi-guess, wi-orph-none" in err
    nodes = _nodes(ms_store)
    assert nodes["wi-guess"]["props"]["milestone_proposed"] == "ms-b" and milestones.by_signals(nodes["wi-guess"])
    assert "props" not in nodes["wi-orph-none"] and nodes["wi-orph-prop"]["props"]["milestone_proposed"] == "ms-new"
    assert cli.main(add) == 1 and "taken back" not in capsys.readouterr().err


def test_item_add_survives_a_refused_proposal(ms_store, monkeypatch, capsys):
    real = graph.set_item

    def set_item(at, nid, assign):
        if any(a.startswith("milestone_proposed=") for a in assign):
            raise graph.GraphError("refused")
        return real(at, nid, assign)
    monkeypatch.setattr(graph, "set_item", set_item)
    assert cli.main(["--root", str(ms_store.parents[1]), "item", "add", "wi-fresh", "--title", "F", "--spec",
                     "spec-x"]) == 0
    out = capsys.readouterr().out
    assert "suggested ms-a?" in out and "not written: refused" in out


def test_item_add_says_nothing_of_milestones_in_a_store_without_any(store, capsys):
    f = store / "nodes" / "work.yaml"   # the fixture's only milestone, ms-x, removed
    text = f.read_text(encoding="utf-8")
    f.write_text(text[:text.index("- {id: ms-x,")] + text[text.index("# --- items"):], encoding="utf-8")
    assert cli.main(["--root", str(store.parents[1]), "item", "add", "wi-plain", "--title", "P"]) == 0
    assert "milestone:" not in capsys.readouterr().out


def test_a_proposal_given_through_an_alias_is_given(ms_store):
    _guess(ms_store, "wi-guess")
    graph.add_aliases(ms_store, "wi-guess", ["wi-hunch"])
    root = str(ms_store.parents[1])
    assert cli.main(["--root", root, "item", "set", "wi-hunch", "milestone_proposed=ms-b"]) == 0
    assert not milestones.by_signals(_nodes(ms_store)["wi-guess"])


@pytest.mark.parametrize("kind, said", [("wave", "ms-b is a wave"), ("era", "ms-b is an era")])
def test_a_guess_whose_milestone_became_a_wave_says_so_and_resume_does_not_count_it(ms_store, kind, said):
    _guess(ms_store, "wi-guess")

    def waiting():
        section = resume._milestones(resume.Store.load(ms_store), ms_store)
        return next(x for x in section.lines if x.startswith("Outside every milestone"))
    before = waiting()
    graph.set_item(ms_store, "ms-b", [f"props.kind={kind}"])
    (change,) = milestones.apply(ms_store, only=["wi-guess"])
    assert change.outdated == said
    count = [int(x.split(" with a proposal")[0].rsplit(" ", 1)[1]) for x in (before, waiting())]
    assert count[1] == count[0] - 1


def test_an_item_placed_in_another_stores_milestone_is_placed(ms_store, tmp_path, monkeypatch):
    _guess(ms_store, "wi-guess")
    other = tmp_path / "other" / "notes" / "graph"
    (other / "nodes").mkdir(parents=True)
    (other / "schema.yaml").write_text("node_types: [WorkItem, Milestone]\n", encoding="utf-8")
    (other / "nodes" / "work.yaml").write_text(
        "- {id: ms-theirs, type: Milestone, status: pending, title: T}\n"
        "- {id: wi-theirs, type: WorkItem, status: todo, title: W}\n", encoding="utf-8")
    reg = tmp_path / "projects.yaml"
    reg.write_text(f"mine: {{root: {ms_store.parents[1].as_posix()}}}\n"
                   f"other: {{root: {(tmp_path / 'other').as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    edges = ms_store / "edges" / "work.yaml"
    edges.write_text(edges.read_text(encoding="utf-8") + "- {from: wi-guess, to: ms-theirs, type: part_of}\n"
                     "- {from: wi-orph-none, to: wi-theirs, type: part_of}\n", encoding="utf-8")
    (change,) = milestones.apply(ms_store, only=["wi-guess"], write=True)
    assert change.outdated == "the item is in ms-theirs" and _part_of(ms_store, "wi-guess") == ["ms-theirs"]
    orphans = milestones.index(ms_store).orphans()
    assert "wi-guess" not in orphans and "wi-orph-none" in orphans   # part of an item is in no milestone


def test_the_help_of_apply_says_an_outdated_guess_is_cleared(capsys):
    with pytest.raises(SystemExit):
        cli.main(["milestone", "apply", "--help"])
    assert "outdated guesses" in " ".join(capsys.readouterr().out.split())

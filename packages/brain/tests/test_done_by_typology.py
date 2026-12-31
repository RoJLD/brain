"""The definition of done in two layers (wi-brain-done-by-typology, spec-brain-typology-packs E2, TYPO-1, TYPO-6): the
generic sentence for every item, then the clauses of its typologies (the software pack's: a PR, a test, the docs in
the same PR, the scout, the worktree); brain item close --evidence beside --pr, --pr required only for an item that
takes a PR clause (its props.typology, else its project's lifecycle.typologies; none declared: the rule before the
catalog, DONE-1). Fictitious names only."""

import json

import pytest
import yaml
from brain import cli, gestures, graph, projects, typologies


@pytest.fixture
def brain(store, monkeypatch):
    """The store fixture's root registered as the project demo; ``write(entry)`` sets its registry entry's extra
    lines."""
    root = store.parents[1]
    monkeypatch.setenv("BRAIN_PROJECTS", str(root / "projects.yaml"))
    monkeypatch.delenv("BRAIN_CONFIG", raising=False)

    def write(extra: str = "") -> None:
        (root / "projects.yaml").write_text(f"demo:\n  root: .\n{extra}", encoding="utf-8")
    write()
    write.root = root
    write.store = store
    return write


def _close(b, *args):
    return cli.main(["--root", str(b.root), "item", "close", *args])


def _props(b, nid):
    return graph.node_index(b.store)[nid][1].get("props") or {}


def test_the_catalog_holds_the_generic_sentence_and_the_clauses_of_software_and_research():
    cat = typologies.engine()
    assert typologies.self_check() == []
    assert [c.id for c in cat.done] == ["documented", "verified", "linked", "integrated", "recorded"]
    soft = [c.id for c in cat.clauses["software"]]
    assert soft == ["pr", "test", "same-pr-docs", "scout", "drawing", "worktree"]
    assert [c.id for c in cat.clauses["research"]] == ["preregistered", "verdict", "reproducible"]
    # hardware-cad's pack came with its first project (STD-5); the other kinds: named, not designed (TYPO scope)
    assert set(cat.clauses) == {"software", "research", "hardware-cad", "life"}
    # a sub-profile takes its entry's clauses, once; two kinds stack; an unknown kind adds none
    ids = [c.id for c in cat.done_clauses(["cli", "service", "trading", "video-x"])]
    assert ids == ["documented", "verified", "linked", "integrated", "recorded", *soft,
                   "preregistered", "verdict", "reproducible"]
    assert [c.id for c in cat.done_clauses(["creation"])] == [c.id for c in cat.done]


def test_an_items_typologies_come_from_its_props_else_its_project():
    assert typologies.item_typologies({"typology": "creation"}, {"typologies": ["software"]}) == (
        ["creation"], "props.typology")
    assert typologies.item_typologies({"typology": "cli, research"}) == (["cli", "research"], "props.typology")
    assert typologies.item_typologies({}, {"typologies": ["strategy"]}) == (["strategy"], "lifecycle.typologies")
    assert typologies.item_typologies(None, None) == ([], "")
    cat = typologies.engine()
    assert [c.id for c in typologies.requires(cat, [])] == ["pr"]           # DONE-1: none declared, as before
    assert [c.id for c in typologies.requires(cat, ["cli"])] == ["pr"]
    assert typologies.requires(cat, ["strategy", "research"]) == []


def test_a_project_without_a_typology_still_closes_with_a_pr_only(brain, capsys):
    assert _close(brain, "wi-one", "--evidence", "a memo v2") == 2
    err = capsys.readouterr().err
    assert "no typology declared" in err and "--pr" in err and "merged by a pull request" in err
    assert _close(brain, "wi-one") == 2
    assert "--pr \"repo #N\" or --evidence" in capsys.readouterr().err
    assert _close(brain, "wi-one", "--pr", "demo #1", "--outcome", "shipped") == 0
    assert _props(brain, "wi-one")["pr"] == "demo #1"


def test_a_non_code_project_closes_with_evidence_and_a_software_item_in_it_with_a_pr(brain, capsys):
    brain("  lifecycle: {typologies: [strategy]}\n")
    assert projects.check(brain.root) == []
    assert _close(brain, "wi-one", "--evidence", "the go-to-market memo v3", "--evidence", "ddr-x") == 0
    props = _props(brain, "wi-one")
    assert props["evidence"] == "the go-to-market memo v3; ddr-x" and "pr" not in props
    graph.set_item(brain.store, "wi-two", ["typology=cli"])   # TYPO-6: an item that delivers code
    assert _close(brain, "wi-two", "--evidence", "a build") == 2
    assert "cli (props.typology)" in capsys.readouterr().err
    assert _close(brain, "wi-two", "--pr", "demo #2", "--evidence", "a build") == 0


def test_dropping_an_item_takes_any_evidence(brain):
    assert _close(brain, "wi-one", "--status", "dropped", "--evidence", "superseded by wi-two") == 0
    props = _props(brain, "wi-one")
    assert props["evidence"] == "superseded by wi-two" and "dropped" in props


def test_brain_item_clauses(brain, capsys):
    root = str(brain.root)
    assert cli.main(["--root", root, "item", "clauses", "wi-one"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("wi-one: no typology declared") and "[software] pr: merged by a pull request" in out
    assert "(brain item close --pr)" in out
    brain("  lifecycle: {typologies: [research]}\n")
    assert cli.main(["--root", root, "item", "clauses", "wi-one", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["typologies"] == ["research"] and data["source"] == "lifecycle.typologies" and data["requires"] == []
    assert [c["id"] for c in data["clauses"]][-3:] == ["preregistered", "verdict", "reproducible"]
    assert cli.main(["--root", root, "item", "clauses", "wi-nowhere"]) == 1


@pytest.mark.parametrize("entry, needle", [
    ("  lifecycle: [software]\n", "lifecycle is a mapping"),
    ("  lifecycle: {typologies: software}\n", "typologies is a list"),
    ("  lifecycle: {typologies: [video-x]}\n", "typology 'video-x' is not in the typology catalog"),
    ("  lifecycle: {colour: red}\n", "unknown key(s) colour"),
])
def test_a_bad_lifecycle_is_named(brain, entry, needle):
    brain(entry)
    assert any(needle in e for e in projects.check(brain.root)), projects.check(brain.root)


def test_the_other_lifecycle_keys_are_kept_as_declared(brain, monkeypatch):
    brain("  lifecycle: {typologies: [software], stage: build, shape: living, profile: internal}\n")
    assert projects.check(brain.root) == []
    assert projects.load(brain.root)["demo"].lifecycle["stage"] == "build"
    monkeypatch.setenv("BRAIN_STRICT", "0")
    brain("  lifecycle: {typologies: [video-x]}\n")
    assert projects.check(brain.root) == []   # read mode: a later catalog's id, noted
    data = yaml.safe_load((brain.root / "projects.yaml").read_text(encoding="utf-8"))
    assert data["demo"]["lifecycle"]["typologies"] == ["video-x"]   # kept as written


def test_a_misspelled_typology_keeps_the_rule_before_the_catalog(brain, capsys):
    """A misspelling never drops a clause: an id the catalog does not know reads as none declared (--pr)."""
    graph.set_item(brain.store, "wi-one", ["typology=softwar"])
    assert _close(brain, "wi-one", "--evidence", "x") == 2
    assert "softwar not in the typology catalog: the rule before the catalog" in capsys.readouterr().err
    brain("  lifecycle: {typologies: [strategy, softwre]}\n")
    assert _close(brain, "wi-two", "--evidence", "x") == 2
    cat = typologies.engine()
    assert typologies.effective(cat, ["strategy"]) == (["strategy"], "")
    assert [c.id for c in typologies.requires(cat, ["strategy", "softwre"])] == ["pr"]


def test_blank_evidence_proves_nothing(brain, capsys):
    brain("  lifecycle: {typologies: [strategy]}\n")
    assert _close(brain, "wi-one", "--evidence", "  ") == 2
    assert "--evidence TEXT" in capsys.readouterr().err and "evidence" not in _props(brain, "wi-one")


def test_an_unreadable_catalog_is_an_error_not_a_traceback(brain, monkeypatch, capsys):
    def broken(cfg=None):
        raise typologies.CatalogError("typologies.yaml: not readable")
    monkeypatch.setattr(typologies, "load", broken)
    assert _close(brain, "wi-one", "--evidence", "x") == 1
    assert "not readable" in capsys.readouterr().err
    assert cli.main(["--root", str(brain.root), "item", "clauses", "wi-one"]) == 1


# The life typology (wi-brain-life-typology, spec-brain-career-life 8): an item of a person's own life is done when its
# owner marks it done, in their own terminal: no PR proves it, and an agent's session proposes, never ticks one.

def test_the_life_entry_maps_to_k1_and_k2_and_career_takes_its_owner_clause():
    cat = typologies.engine()
    life = cat.typologies["life"]
    assert life.vision == ("K1", "K2") and life.labels == {"en": "Life", "fr": "Vie"} and not life.parent
    assert cat.entry("career") == "life" and cat.kinds("career") == ["career", "life"]
    owner = [c for c in cat.done_clauses(["career"]) if c.typology]
    assert [(c.id, c.evidence, c.typology) for c in owner] == [("owner-marks-done", "owner", "life")]
    assert owner[0].known() and typologies.OWNER in typologies.EVIDENCE
    assert [c.evidence for c in typologies.requires(cat, ["life"])] == ["owner"]
    assert [c.evidence for c in typologies.requires(cat, ["life", "cli"])] == ["owner", "pr"]   # two kinds: both


def test_a_life_item_closes_with_the_owners_mark_only(brain, capsys):
    brain("  lifecycle: {typologies: [life]}\n")
    assert projects.check(brain.root) == []
    assert _close(brain, "wi-one", "--pr", "demo #1") == 2          # a PR does not prove the owner's mark
    err = capsys.readouterr().err
    assert "--evidence owner" in err and "life (lifecycle.typologies)" in err and "the owner marks it done" in err
    assert _close(brain, "wi-one", "--evidence", "a memo") == 2
    assert _close(brain, "wi-one", "--evidence", "Owner", "--outcome", "called the plumber") == 0   # any case
    assert _props(brain, "wi-one")["evidence"] == "Owner"
    graph.set_item(brain.store, "wi-two", ["typology=career, cli"])   # a kind that also delivers code: both proofs
    assert _close(brain, "wi-two", "--evidence", "owner") == 2
    assert "--pr" in capsys.readouterr().err
    assert _close(brain, "wi-two", "--evidence", "owner", "--pr", "demo #2") == 0


@pytest.mark.parametrize("var", gestures.AGENT_ENV)
def test_an_agents_session_never_gives_the_owners_mark(brain, capsys, monkeypatch, var):
    brain("  lifecycle: {typologies: [life]}\n")
    monkeypatch.setenv(var, "1")
    for status in ("done", "dropped"):   # nor drops a goal under the owner's name
        assert _close(brain, "wi-one", "--evidence", "owner", "--status", status) == 2
        err = capsys.readouterr().err
        assert "refused in an agent's session" in err and f"{var} is set" in err
    assert graph.node_index(brain.store)["wi-one"][1]["status"] not in ("done", "dropped")
    # nor drops the owner's item with its own evidence (an agent proposes, never drops a goal)
    assert _close(brain, "wi-one", "--status", "dropped", "--evidence", "superseded by wi-two") == 2
    assert "an agent's session does not drop it" in capsys.readouterr().err
    # another kind's item it closes and drops with its own evidence, as before
    graph.set_item(brain.store, "wi-two", ["typology=strategy"])
    assert _close(brain, "wi-two", "--status", "dropped", "--evidence", "superseded") == 0
    monkeypatch.delenv(var)
    assert _close(brain, "wi-one", "--status", "dropped", "--evidence", "no longer wanted") == 0   # the owner's


def test_brain_item_clauses_names_the_owners_mark(brain, capsys):
    brain("  lifecycle: {typologies: [career]}\n")
    assert cli.main(["--root", str(brain.root), "item", "clauses", "wi-one"]) == 0
    out = capsys.readouterr().out
    assert "[life] owner-marks-done: the owner marks it done" in out
    assert "(brain item close --evidence owner, the owner's)" in out
    assert cli.main(["--root", str(brain.root), "item", "clauses", "wi-one", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["requires"] == ["owner"]


def test_the_writers_that_close_on_a_pr_leave_a_life_item_to_its_owner(brain):
    """brain close --pr --write and brain wave close-merged --write: a PR does not close an item that takes the owner's
    clause; their plans leave it open, with why (the owner closes it with --evidence owner)."""
    from brain import closemerged, closing
    pr = closing.PR("demo", 5, "a PR that touches wi-one", state="MERGED", merged_at="2026-12-01T10:00:00Z")
    p = closing.plan(brain.store, "wi-one", pr, None, do_tidy=False, lifecycle={"typologies": ["life"]})
    assert not p.closes and "brain item close wi-one --evidence owner" in p.owner
    assert any(line.startswith("left to its owner: wi-one") for line in closing._plan_lines(p))
    assert closing.plan(brain.store, "wi-one", pr, None, do_tidy=False, lifecycle={"typologies": ["strategy"]}).closes
    graph.set_item(brain.store, "wi-two", ["typology=career"])   # its own kind, whatever the project's
    assert closing.plan(brain.store, "wi-two", pr, None, do_tidy=False).owner
    # a brain's own sub-profile of life (config.json typologies) is the owner's too, given the brain's catalog
    from brain import config
    graph.set_item(brain.store, "wi-two", ["typology=health"])
    cfg = config.Config(None, brain.root, {"v": 1, "typologies": {"health": {"en": "Health", "parent": "life"}}})
    assert closing.plan(brain.store, "wi-two", pr, None, do_tidy=False, cat=typologies.load(cfg)).owner
    assert closing.plan(brain.store, "wi-two", pr, None, do_tidy=False).closes   # the engine's alone: unknown id
    # its milestone keeps it among its open items (no « no open item left » while the owner's item is open)
    graph.link(brain.store, "wi-one", "part_of", "ms-x")
    p = closing.plan(brain.store, "wi-one", pr, None, do_tidy=False, lifecycle={"typologies": ["life"]})
    assert [m.open for m in p.milestones] == [["wi-one"]]
    assert "owner" in closemerged.Plan("0.9.0", "wave-x").as_dict()


"""Readers tolerate, writers refuse (wi-brain-gp1-reader-leniency, GP-1, ROAD-5): a clause of done whose evidence this
engine does not know and a pack's stage gate given as a mapping (a later engine's ``{id, text, check}``) are a note
in read mode, the clause listed and the gate read as its text, and an error in strict mode (CI, the engine's own
files); the writers (``brain item close``, ``brain typologies propose --apply``) refuse them whatever the mode; on
every known value the two modes agree. Fictitious names only."""

import copy
import json

import pytest
from brain import cli, graph, neutral, project_parts, schema, typologies, typology_packs

LATER_CLAUSE = {"id": "rendered", "text": "a render is attached", "evidence": "render"}
LATER_GATE = {"id": "cut-signed", "text": "the cut is signed", "check": "cut.signed"}

PACKS = """\
packs:
  core:
    core: true
  writing:
    projects: [other]
    typologies: [creation]
    stages:
      deliver: ["a plain gate", {id: cut-signed, text: the cut is signed, check: cut.signed}]
"""


@pytest.fixture
def read_mode(monkeypatch):
    monkeypatch.setenv("BRAIN_STRICT", "0")


@pytest.fixture
def strict_mode(monkeypatch):
    monkeypatch.setenv("BRAIN_STRICT", "1")


@pytest.fixture
def brain(store, monkeypatch):
    """The store fixture's root: demo (a cli: software's clauses) and other, third (creation); the brain pack writing
    holds a later engine's gate."""
    root = store.parents[1]
    monkeypatch.setenv("BRAIN_PROJECTS", str(root / "projects.yaml"))
    monkeypatch.delenv("BRAIN_CONFIG", raising=False)
    (root / "projects.yaml").write_text(
        "demo:\n  root: .\n  lifecycle: {typologies: [cli]}\n"
        "other:\n  root: ../other\n  lifecycle: {typologies: [creation]}\n"
        "third:\n  root: ../third\n  lifecycle: {typologies: [creation]}\n", encoding="utf-8")
    for p in ("other", "third"):
        (root.parent / p).mkdir(exist_ok=True)
    (root / "source").mkdir()
    (root / "source" / "packs.yaml").write_text(PACKS, encoding="utf-8")
    return root


@pytest.fixture
def later_clause(monkeypatch):
    """The engine's software pack with a clause of a later engine's evidence kind."""
    packs = typology_packs.engine()
    packs["software"]["done"].append(dict(LATER_CLAUSE))
    monkeypatch.setattr(typology_packs, "engine", lambda: copy.deepcopy(packs))
    return packs


# --- the clause reader: typologies.clauses_errors ------------------------------------------------------------------

def test_an_unknown_evidence_is_a_note_in_read_mode_and_an_error_in_strict_mode():
    clauses = [{"id": "pr", "text": "merged", "evidence": "pr"}, dict(LATER_CLAUSE)]
    notes: list[str] = []
    assert typologies.clauses_errors("p: done", clauses, strict=False, notes=notes) == []
    assert len(notes) == 1 and "evidence 'render' is not known to this engine" in notes[0]
    strict = typologies.clauses_errors("p: done", clauses, strict=True)
    assert len(strict) == 1 and "'rendered': evidence 'render'" in strict[0]


@pytest.mark.parametrize("clause", [
    {"id": "x", "text": "t", "evidence": None}, {"id": "x", "text": "t", "evidence": ""},
    {"id": "x", "text": "t", "evidence": 3}, {"id": "x", "evidence": "render"},
    {"id": "x", "text": "t", "evidence": "pr", "check": "later"}])
def test_a_clause_of_the_wrong_shape_is_an_error_in_both_modes(clause):
    for strict in (False, True):
        errors = typologies.clauses_errors("p: done", [clause], strict=strict, notes=[])
        assert len(errors) == 1 and "id and text, evidence one of pr" in errors[0]


def test_a_brain_check_reads_a_pack_whose_clause_is_a_later_engines(later_clause, read_mode):
    applied = typology_packs.overlay("software", {"from": "engine", "projects": ["demo"]})
    notes: list[str] = []
    assert typology_packs.part_errors("packs.yaml: pack software", applied, notes=notes) == []
    assert any("evidence 'render'" in n for n in notes)
    assert any("evidence 'render'" in e for e in typology_packs.part_errors("p", applied, strict=True))


# --- the gate reader: typology_packs' stages -----------------------------------------------------------------------

def test_a_mapping_gate_is_a_note_read_as_its_text_and_an_error_in_strict_mode():
    spec = {"stages": {"build": ["a plain gate", dict(LATER_GATE)]}}
    notes: list[str] = []
    assert typology_packs.part_errors("p", spec, strict=False, notes=notes) == []
    assert len(notes) == 1 and "gate 'the cut is signed' is a mapping (id, text, check)" in notes[0]
    strict = typology_packs.part_errors("p", spec, strict=True)
    assert len(strict) == 1 and "a later engine's shape" in strict[0]
    assert typology_packs.gates(spec) == {"build": ["a plain gate", "the cut is signed"]}
    assert typology_packs.gate_text(LATER_GATE) == "the cut is signed"


@pytest.mark.parametrize("gate", [{"id": "no-text"}, {"text": "  "}, {"text": 3}, "", 7, None])
def test_a_gate_that_holds_no_words_is_an_error_in_both_modes(gate):
    for strict in (False, True):
        errors = typology_packs.part_errors("p", {"stages": {"build": [gate]}}, strict=strict, notes=[])
        assert errors == ["p: stages is {stage: [a gate, in words]}"]
    assert typology_packs.gates({"stages": {"build": [gate]}}) == {"build": []}


def test_brain_typologies_packs_lists_a_mapping_gate_as_its_text(brain, read_mode, capsys):
    assert cli.main(["--root", str(brain), "typologies", "packs"]) == 0
    assert "  stages: deliver: a plain gate, the cut is signed" in capsys.readouterr().out
    assert cli.main(["--root", str(brain), "typologies", "--json", "packs"]) == 0
    rows = {r["id"]: r for r in json.loads(capsys.readouterr().out)["packs"]}
    assert rows["writing"]["stages"] == {"deliver": ["a plain gate", "the cut is signed"]}


def test_brain_check_notes_a_mapping_gate_in_read_mode_and_refuses_it_in_strict_mode(brain, monkeypatch, capsys):
    monkeypatch.setenv("BRAIN_STRICT", "0")
    assert not [e for e in neutral.check(neutral.load(brain)) if "mapping" in e]
    assert "gate 'the cut is signed' is a mapping" in capsys.readouterr().err
    monkeypatch.setenv("BRAIN_STRICT", "1")
    assert any("gate 'the cut is signed' is a mapping" in e for e in neutral.check(neutral.load(brain)))


# --- the writers refuse, whatever the mode -------------------------------------------------------------------------

@pytest.mark.parametrize("mode", ["0", "1"])
def test_apply_refuses_to_write_into_a_pack_with_a_later_gate(brain, monkeypatch, capsys, mode):
    monkeypatch.setenv("BRAIN_STRICT", mode)
    f = brain / "source" / "packs.yaml"
    assert cli.main(["--root", str(brain), "typologies", "propose", "third", "--apply"]) == 1
    out = capsys.readouterr().out
    assert "a pack written by a later engine (brain update)" in out and "nothing written" in out
    assert f.read_text(encoding="utf-8") == PACKS


def test_apply_refuses_to_take_an_engine_pack_with_a_later_clause(brain, later_clause, read_mode, capsys):
    assert cli.main(["--root", str(brain), "typologies", "propose", "demo", "--apply"]) == 1
    assert "evidence 'render'" in capsys.readouterr().out
    assert (brain / "source" / "packs.yaml").read_text(encoding="utf-8") == PACKS


def test_later_shapes_name_the_lenient_items_only_never_a_shape_error():
    assert typology_packs.later_shapes("p", {"stages": {"build": "x"}, "done": [{"id": "x"}]}) == []
    got = typology_packs.later_shapes("p", {"stages": {"build": [dict(LATER_GATE)]}, "done": [dict(LATER_CLAUSE)]})
    assert len(got) == 2 and "is a mapping" in got[0] and "evidence 'render'" in got[1]


def test_item_clauses_json_requires_only_what_this_engine_checks(brain, later_clause, read_mode, capsys):
    assert cli.main(["--root", str(brain), "item", "clauses", "wi-one", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["requires"] == ["pr"] and any(c["evidence"] == "render" for c in data["clauses"])


def test_brain_item_clauses_lists_a_later_clause_and_item_close_refuses_it(brain, later_clause, monkeypatch, capsys):
    root = str(brain)
    monkeypatch.setenv("BRAIN_STRICT", "0")
    assert cli.main(["--root", root, "item", "clauses", "wi-one"]) == 0             # the reader: noted, exit 0
    out, err = capsys.readouterr()
    assert "[software] rendered: a render is attached  (evidence render: not known to this engine)" in out
    assert "evidence 'render'" in err
    for words in (["--pr", "demo #1"], ["--evidence", "a render"], ["--pr", "demo #1", "--evidence", "a render"]):
        assert cli.main(["--root", root, "item", "close", "wi-one", *words]) == 2  # the writer: refused
        assert "asks for evidence 'render', which this engine does not know" in capsys.readouterr().err
    assert graph.node_index(brain / "notes" / "graph")["wi-one"][1]["status"] == "todo"
    monkeypatch.setenv("BRAIN_STRICT", "1")
    assert cli.main(["--root", root, "item", "clauses", "wi-one"]) == 1             # the reader in CI: refused
    assert "evidence 'render'" in capsys.readouterr().err
    # the clauses of done bind a done item only: dropping it closes
    assert cli.main(["--root", root, "item", "close", "wi-one", "--status", "dropped", "--evidence", "x"]) == 0


def test_the_engines_own_files_are_checked_strict(monkeypatch):
    packs = typology_packs.engine()
    packs["software"]["stages"] = {"build": [dict(LATER_GATE)]}
    packs["research"]["done"].append(dict(LATER_CLAUSE))
    monkeypatch.setattr(typology_packs, "engine", lambda: copy.deepcopy(packs))
    monkeypatch.setenv("BRAIN_STRICT", "0")   # whatever the environment's mode
    errors = typology_packs.self_check()
    assert any("software: stages: build: gate 'the cut is signed' is a mapping" in e for e in errors)
    assert any("research: done: clause 'rendered': evidence 'render'" in e for e in errors)
    data = copy.deepcopy(typologies._read())
    data["done"].append(dict(LATER_CLAUSE))
    monkeypatch.setattr(typologies, "_read", lambda: data)
    assert any("evidence 'render'" in e for e in typologies.self_check())


# --- the two modes agree on every known value ----------------------------------------------------------------------

@pytest.mark.parametrize("pid", sorted(typology_packs.engine()))
def test_on_the_engines_packs_both_modes_agree_and_read_the_gates_as_given(pid):
    spec = typology_packs.engine()[pid]
    notes: list[str] = []
    assert typology_packs.part_errors(pid, spec, strict=False, notes=notes) == []
    assert notes == [] and typology_packs.part_errors(pid, spec, strict=True) == []
    assert typology_packs.later_shapes(pid, spec) == []
    assert typology_packs.gates(spec) == {str(s): list(g) for s, g in (spec.get("stages") or {}).items()}
    assert all(c.known() for c in typologies.engine().clauses.get(pid, []))


def test_on_known_evidence_both_modes_agree_and_the_writer_closes(brain, monkeypatch):
    done = typologies._read()["done"]
    for strict in (False, True):
        assert typologies.clauses_errors("done", done, required=True, strict=strict, notes=[]) == []
    assert all(c.known() for c in typologies.engine().done)
    for nid, mode in (("wi-one", "0"), ("wi-two", "1")):
        monkeypatch.setenv("BRAIN_STRICT", mode)
        assert cli.main(["--root", str(brain), "item", "close", nid, "--pr", "demo #1"]) == 0


def test_the_claude_section_reads_the_gates_as_the_listing_does():
    cat = typologies.engine()
    props = typology_packs.proposals(typology_packs.engine_candidates(), ["cli", "research"], cat, None, [])
    text = project_parts.claude_section(cat, ["cli"], "mvp", "build", props)
    for pr in props:
        for sid, gs in typology_packs.gates(pr.spec).items():
            if gs:
                assert f"- {sid}: {'; '.join(gs)}" in text


def test_the_mode_fixtures_set_the_mode(monkeypatch):
    for value, mode in (("0", schema.READ), ("1", schema.STRICT)):
        monkeypatch.setenv("BRAIN_STRICT", value)
        assert schema.mode() == mode

"""wi-brain-feature-vectors: ``brain graphs search --meaning`` finds a feature, a spec, an ADR or a DDR from a question
asked as a sentence, by its words and by a model that runs on this machine, and ``brain graphs meaning`` sets it up
(brain.meaning; docs/graphs.md « Searching by meaning »). No test fetches or loads the real model: a toy encoder that
knows a few words in two languages stands for it."""

import hashlib
import io
import json
import sqlite3
import sys
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest

from brain import cli, graphsearch, jsonld, meaning, scopes

np = pytest.importorskip("numpy")   # the extra brain[meaning]; the CI installs it

SCHEMA = ("node_types: [Feature, Spec, ADR, DDR, WorkItem]\nedge_types: [part_of]\n"
          "statuses: [have, active, todo, answered]\n")
NODES = {
    "features.yaml": "- {id: feat-vault, type: Feature, status: have, title: Sealed copies of the store,\n"
                     "   props: {notes: 'kept on another disk', status_pr: 'zzbookkeeping', module: M1}}\n"
                     "- {id: feat-clock, type: Feature, status: have, title: A clock on the wall}\n",
    "specs.yaml": "- {id: spec-night, type: Spec, status: active, title: The night shift,\n"
                  "   anchor: 'docs/specs/night.md#top'}\n",
    "decisions.yaml": "- {id: adr-2026-01-02-no-cloud, type: ADR, status: active, title: No cloud,\n"
                      "   anchor: 'notes/decisions.md#2026-01-02-no-cloud'}\n"
                      "- {id: adr-2026-01-03-tea, type: ADR, status: active, title: Tea,\n"
                      "   anchor: 'notes/decisions.md#2026-01-03-tea'}\n",
    "records.yaml": "- {id: ddr-1, type: DDR, status: answered, title: Which disk,\n"
                    "   anchor: 'records/ddr/ddr-1.md', props: {answer: the blue one}}\n",
    "work.yaml": "- {id: wi-backup, type: WorkItem, status: todo, title: Backup backup backup}\n",
}
DOCS = {
    "docs/specs/night.md": "# The night shift\n\n" + "filler " * 138 + "the watchman hums quietly\n",
    "notes/decisions.md": "# Decisions\n\n## 2026-01-02 — No cloud\n\nNothing leaves the quokka house.\n\n"
                          "## 2026-01-03 — Tea\n\nThe marmot drinks green tea.\n",
    "records/ddr/ddr-1.md": "a secret wombat deliberation\n",
}
# the toy model: each idea is an axis, and a word of either language points along its own
IDEAS = {"sauvegarde": 0, "backup": 0, "copies": 0, "sealed": 0, "horloge": 1, "clock": 1, "gardien": 2, "watchman": 2,
         "nuage": 3, "cloud": 3, "the": 4}


def toy(texts):
    out = np.full((len(texts), 384), 1e-3, dtype="float32")
    for i, t in enumerate(texts):
        for w in graphsearch.terms(t.lower()):
            if w in IDEAS:
                out[i, IDEAS[w]] += 0.05 if w == "the" else 1.0
    return out / np.linalg.norm(out, axis=1, keepdims=True)


@pytest.fixture
def lab(tmp_path, monkeypatch):
    root = tmp_path / "lab"
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (root / ".git").mkdir()
    (store / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    for name, text in NODES.items():
        (store / "nodes" / name).write_text(text, encoding="utf-8")
    for name, text in DOCS.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    reg = tmp_path / "reg" / "projects.yaml"
    reg.parent.mkdir()
    reg.write_text(f"lab: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    return root


@pytest.fixture
def model(monkeypatch):
    """The toy encoder in the real one's place; the texts it was given, call by call."""
    given: list[list[str]] = []
    monkeypatch.setattr(meaning, "encoder", lambda: (lambda texts: given.append(list(texts)) or toy(texts), ""))
    return given


def _ask(capsys, *argv) -> dict:
    capsys.readouterr()
    assert cli.main(["graphs", "search", "--meaning", *argv, "--project", "lab", "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def _ids(doc: dict, kind: str) -> list[str]:
    return [h["id"] for h in doc["hits"] if h["type"] == kind]


def _bytes() -> bytes:
    path = graphsearch.index_path(graphsearch.MEANING)
    return b"".join(p.read_bytes() for p in path.parent.glob(path.name + "*"))


# --- the answer -------------------------------------------------------------------------------------------------------

def test_a_question_finds_what_shares_its_meaning_and_none_of_its_words(lab, model, capsys):
    doc = _ask(capsys, "A-t-on déjà une sauvegarde ?")
    assert doc["engine"] == "meaning" and doc["notice"] == ""
    assert _ids(doc, "Feature")[0] == "feat-vault"   # « sauvegarde » is nowhere in the store
    assert "wi-backup" not in json.dumps(doc)        # an item is not a thing the store already has
    assert _ids(_ask(capsys, "une horloge"), "Feature")[0] == "feat-clock"


def test_the_hits_are_the_best_of_each_kind_in_a_fixed_order(lab, model, capsys):
    doc = _ask(capsys, "the watchman")
    kinds = [h["type"] for h in doc["hits"]]
    assert kinds == sorted(kinds, key=meaning.KINDS.index) and set(kinds) == set(meaning.KINDS)
    one = _ask(capsys, "the watchman", "--limit", "1")
    assert [h["type"] for h in one["hits"]] == list(meaning.KINDS)   # the limit is of each kind
    assert {h["type"] for h in _ask(capsys, "the watchman", "--layer", "decisions")["hits"]} == {"ADR"}


def test_a_spec_is_found_by_a_detail_deep_in_its_document_and_the_hit_shows_it(lab, model, capsys):
    hit = next(h for h in _ask(capsys, "un gardien")["hits"] if h["type"] == "Spec")
    assert hit["id"] == "spec-night" and "watchman hums" in hit["snippet"]
    assert len(hit["snippet"]) <= meaning.SNIPPET + 6 and hit["open"].endswith("item spec-night")


def test_a_hit_shows_the_passage_around_the_questions_word(lab, model, capsys):
    hit = next(h for h in _ask(capsys, "marmot")["hits"] if h["type"] == "ADR")
    assert "The marmot drinks" in hit["snippet"]


def test_an_adr_is_read_as_its_own_entry_of_the_log(lab, model, capsys):
    doc = _ask(capsys, "quokka", "--limit", "1")
    assert _ids(doc, "ADR") == ["adr-2026-01-02-no-cloud"]
    rows = dict(sqlite3.connect(graphsearch.index_path(graphsearch.MEANING)).execute(
        "SELECT id, body FROM nodes WHERE type = 'ADR'").fetchall())
    assert "marmot" not in rows["adr-2026-01-02-no-cloud"] and "marmot" in rows["adr-2026-01-03-tea"]


def test_bookkeeping_props_are_no_part_of_what_a_feature_says(lab, model, capsys):
    _ask(capsys, "disk")
    assert b"zzbookkeeping" not in _bytes()


def test_the_json_keeps_the_registered_keys(lab, model, capsys):
    doc = _ask(capsys, "the watchman")
    assert list(doc) == sorted(graphsearch.KEYS["document"])
    assert set(doc["hits"][0]) == set(graphsearch.KEYS["hit"]) and set(doc["stores"][0]) == set(
        graphsearch.KEYS["store"])
    assert {meaning.ENGINE, meaning.WORDS} <= set(graphsearch.ENGINES)


# --- without the model ------------------------------------------------------------------------------------------------

def test_without_the_extra_or_the_model_the_words_answer_and_it_is_said(lab, capsys, monkeypatch):
    monkeypatch.setattr(meaning, "extra_missing", lambda: ["onnxruntime"])
    assert cli.main(["graphs", "search", "--meaning", "où est le quokka ?", "--project", "lab", "--json"]) == 0
    out, err = capsys.readouterr()
    doc = json.loads(out)
    assert doc["engine"] == "words" and "the extra meaning is not installed" in doc["notice"] and doc["notice"] in err
    assert _ids(doc, "ADR") == ["adr-2026-01-02-no-cloud"]   # any word of the question is enough
    monkeypatch.setattr(meaning, "extra_missing", lambda: [])
    assert "the model is not on this machine" in _ask(capsys, "quokka")["notice"]


def test_a_search_never_fetches_anything(lab, capsys, monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("a search used the network")
    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    monkeypatch.setattr(meaning, "extra_missing", lambda: [])
    assert _ask(capsys, "quokka")["engine"] == "words"


def _packages(tmp_path, monkeypatch, runtime: str) -> None:
    """A stand-in onnxruntime (its source) and tokenizers, in the real ones' place."""
    site = tmp_path / "site"
    site.mkdir()
    (site / "onnxruntime.py").write_text(runtime, encoding="utf-8")
    (site / "tokenizers.py").write_text("", encoding="utf-8")
    monkeypatch.syspath_prepend(str(site))
    for name in ("onnxruntime", "tokenizers"):
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.setattr(meaning, "model_missing", lambda: [])


def test_the_runtimes_telemetry_is_off_before_it_loads_and_by_its_own_call(tmp_path, monkeypatch):
    monkeypatch.setenv("ORT_DISABLE_TELEMETRY", "0")
    _packages(tmp_path, monkeypatch, "import os\nAT_LOAD = os.environ.get('ORT_DISABLE_TELEMETRY')\nCALLS = []\n"
                                     "def disable_telemetry_events():\n    CALLS.append(1)\n")
    runtime = meaning._runtime()
    assert runtime.AT_LOAD == "1" and runtime.CALLS == [1]


def test_an_extra_that_does_not_load_or_a_model_that_does_not_run_leaves_the_words(lab, tmp_path, capsys, monkeypatch):
    _packages(tmp_path, monkeypatch, "raise ImportError('DLL load failed')\n")
    doc = _ask(capsys, "quokka")
    assert doc["engine"] == "words" and "DLL load failed" in doc["notice"]
    assert _ids(doc, "ADR") == ["adr-2026-01-02-no-cloud"]

    def broken(texts):
        raise RuntimeError("out of memory")
    monkeypatch.setattr(meaning, "encoder", lambda: (broken, ""))
    doc = _ask(capsys, "quokka")
    assert doc["engine"] == "words" and "out of memory" in doc["notice"] and doc["hits"]


def test_the_question_words_that_say_nothing_are_left_out_unless_there_is_no_other():
    assert meaning.asked("Est-ce qu'on a déjà une Sauvegarde chiffrée ?") == ["sauvegarde", "chiffree"]
    assert meaning.asked("qui est là") == ["qui", "est", "la"]


# --- the index --------------------------------------------------------------------------------------------------------

def test_only_the_passages_whose_words_changed_are_encoded_again(lab, model, capsys):
    _ask(capsys, "quokka")
    assert sum(len(t) for t in model) > 5
    model.clear()
    _ask(capsys, "quokka")
    assert model == [["quokka"]]   # the question alone
    model.clear()
    log = lab / "notes" / "decisions.md"   # a document changed, no node file did
    log.write_text(log.read_text(encoding="utf-8").replace("green tea", "black coffee"), encoding="utf-8")
    assert _ids(_ask(capsys, "coffee", "--limit", "1"), "ADR") == ["adr-2026-01-03-tea"]
    assert [len(t) for t in model] == [1, 1] and "black coffee" in model[0][0]


def test_what_a_search_has_no_time_to_encode_is_said_and_found_by_its_words(lab, model, capsys, monkeypatch):
    monkeypatch.setattr(meaning, "SEARCH_SECONDS", 0.0)
    doc = _ask(capsys, "quokka")
    assert "are not encoded yet" in doc["notice"] and _ids(doc, "ADR") == ["adr-2026-01-02-no-cloud"]


def test_a_ddrs_record_is_never_read_nor_a_document_classed_above_the_store(lab, model, capsys, monkeypatch):
    real = jsonld.Declared.store_of

    def confidential(self, f):
        if Path(f).name == "night.md":
            return "docs/specs/night.md", SimpleNamespace(cls="confidential", name="specs")
        return real(self, f)
    monkeypatch.setattr(jsonld.Declared, "store_of", confidential)
    doc = _ask(capsys, "disk")
    assert _ids(doc, "DDR") == ["ddr-1"] and _ids(doc, "Spec") == ["spec-night"]   # both by what their nodes say
    held = _bytes()
    assert b"wombat" not in held and b"watchman" not in held


def test_an_anchor_that_leaves_the_checkout_is_not_read(lab, model, capsys):
    (lab.parent / "outside.md").write_text("an outsider platypus\n", encoding="utf-8")
    specs = lab / "notes" / "graph" / "nodes" / "specs.yaml"
    specs.write_text("- {id: spec-out, type: Spec, status: active, title: Out, anchor: '../outside.md'}\n",
                     encoding="utf-8")
    _ask(capsys, "platypus")
    assert b"platypus" not in _bytes().replace(b"query", b"")


def test_a_store_turned_sealed_leaves_neither_word_nor_vector(lab, model, capsys, monkeypatch):
    _ask(capsys, "quokka")
    con = sqlite3.connect(graphsearch.index_path(graphsearch.MEANING))
    vec = con.execute("SELECT vec FROM passages WHERE type = 'Feature' LIMIT 1").fetchone()[0]
    con.close()
    assert vec in _bytes()
    monkeypatch.setattr(jsonld, "store_class", lambda cfg, store, project: ("sealed", "declared so"))
    doc = _ask(capsys, "quokka")
    assert doc["hits"] == [] and doc["skipped"][0]["class"] == "sealed"
    held = _bytes()
    assert vec not in held and b"quokka" not in held and b"watchman" not in held
    con = sqlite3.connect(graphsearch.index_path(graphsearch.MEANING))
    assert [con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in meaning.TABLES] == [0, 0, 0, 0]
    con.close()


def test_a_confidential_store_needs_its_flag(lab, model, capsys, monkeypatch):
    monkeypatch.setattr(jsonld, "store_class", lambda cfg, store, project: ("confidential", "declared so"))
    assert _ask(capsys, "quokka")["hits"] == []
    assert _ids(_ask(capsys, "quokka", "--confidential"), "ADR")[0] == "adr-2026-01-02-no-cloud"


def _registry(lab, text: str) -> None:
    (lab.parent / "reg" / "projects.yaml").write_text(f"lab: {{root: {lab.as_posix()}}}\n{text}", encoding="utf-8")


def _spec_at(lab, anchor: str) -> None:
    (lab / "notes" / "graph" / "nodes" / "specs.yaml").write_text(
        f"- {{id: spec-x, type: Spec, status: active, title: X, anchor: '{anchor}'}}\n", encoding="utf-8")


def _rows(sql: str) -> list[tuple]:
    con = sqlite3.connect(graphsearch.index_path(graphsearch.MEANING))
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_a_document_under_another_projects_floor_is_not_read(lab, model, capsys):
    (lab / "acme").mkdir()
    (lab / "acme" / "plan.md").write_text("the platypus deal\n", encoding="utf-8")
    _spec_at(lab, "acme/plan.md")
    _registry(lab, "")
    _ask(capsys, "deal")
    assert b"platypus" in _bytes()   # no project holds it
    _registry(lab, f"acme: {{root: {(lab / 'acme').as_posix()}, classes: {{floor: sealed}}}}\n")
    _ask(capsys, "deal")
    assert b"platypus" not in _bytes()


def test_a_document_of_the_personal_sphere_is_read_for_a_store_of_that_sphere_only(lab, model, capsys, monkeypatch):
    (lab / "home").mkdir()
    (lab / "home" / "plan.md").write_text("the platypus deal\n", encoding="utf-8")
    _spec_at(lab, "home/plan.md")
    _registry(lab, f"home: {{root: {(lab / 'home').as_posix()}}}\n")
    monkeypatch.setattr(scopes, "personal", lambda tree, name: name == "home")
    _ask(capsys, "deal")
    assert b"platypus" not in _bytes()
    monkeypatch.setattr(scopes, "personal", lambda tree, name: True)
    _ask(capsys, "deal")
    assert b"platypus" in _bytes()


def _sealed(monkeypatch, name: str) -> None:
    """The document ``name`` declared sealed, as config.json's classes.stores would say it."""
    real = jsonld.Declared.store_of
    monkeypatch.setattr(jsonld.Declared, "store_of", lambda self, f: (
        name, SimpleNamespace(cls="sealed", name="s")) if Path(f).name == name else real(self, f))
    key = meaning.Rules.key
    monkeypatch.setattr(meaning.Rules, "key", lambda self: [*key(self), name])


def test_a_document_turned_sealed_leaves_neither_word_nor_vector(lab, model, capsys, monkeypatch):
    _ask(capsys, "quokka")
    vec = _rows("SELECT vec FROM passages WHERE text LIKE '%watchman%'")[0][0]
    assert vec in _bytes() and b"watchman" in _bytes()
    _sealed(monkeypatch, "night.md")
    assert _ids(_ask(capsys, "quokka"), "Spec")   # the spec stays, by its own title
    assert vec not in _bytes() and b"watchman" not in _bytes() and b"quokka" in _bytes()


def test_a_document_turned_sealed_leaves_at_a_search_of_another_project(lab, model, capsys, monkeypatch):
    other = lab.parent / "other" / "notes" / "graph"
    (other / "nodes").mkdir(parents=True)
    (other / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    _registry(lab, f"other: {{root: {(lab.parent / 'other').as_posix()}}}\n")
    _ask(capsys, "quokka")
    vec = _rows("SELECT vec FROM passages WHERE text LIKE '%watchman%'")[0][0]
    _sealed(monkeypatch, "night.md")
    assert cli.main(["graphs", "search", "--meaning", "quokka", "--project", "other", "--json"]) == 0
    assert vec not in _bytes() and b"watchman" not in _bytes() and b"quokka" in _bytes()
    assert "spec-night" in _ids(_ask(capsys, "night"), "Spec")   # back by its title at its own search


@pytest.mark.parametrize("fts5_own", [True, False])
def test_a_word_taken_out_of_a_document_leaves_the_file(lab, model, capsys, monkeypatch, fts5_own):
    monkeypatch.setattr(meaning, "SECURE_DELETE", fts5_own and meaning.SECURE_DELETE)   # an older SQLite has none
    _ask(capsys, "quokka")
    log = lab / "notes" / "decisions.md"
    log.write_text(log.read_text(encoding="utf-8").replace("marmot", "badger"), encoding="utf-8")
    _ask(capsys, "badger")
    assert b"marmot" not in _bytes() and b"badger" in _bytes()


def test_a_document_written_while_the_store_is_read_is_found_by_the_next_search(lab, model, capsys, monkeypatch):
    real, log = meaning.Index.replace, lab / "notes" / "decisions.md"

    def late(self, con, s):
        n = real(self, con, s)
        log.write_text(log.read_text(encoding="utf-8").replace("green tea", "black coffee"), encoding="utf-8")
        nodes = lab / "notes" / "graph" / "nodes"
        (nodes / "late.yaml").write_text("- {id: feat-late, type: Feature, status: have, title: Late}\n",
                                         encoding="utf-8")
        return n
    monkeypatch.setattr(meaning.Index, "replace", late)
    _ask(capsys, "quokka")
    monkeypatch.setattr(meaning.Index, "replace", real)
    doc = _ask(capsys, "coffee", "--limit", "1")
    assert doc["stores"][0]["rebuilt"] and _ids(doc, "ADR") == ["adr-2026-01-03-tea"]
    assert _ids(_ask(capsys, "late", "--limit", "1"), "Feature") == ["feat-late"]


def test_a_document_that_comes_nearer_than_the_checkouts_top_is_read(lab, model, capsys):
    _spec_at(lab, "specs/late.md")
    _ask(capsys, "platypus")
    (lab / "notes" / "specs").mkdir()
    (lab / "notes" / "specs" / "late.md").write_text("the platypus came\n", encoding="utf-8")
    doc = _ask(capsys, "platypus", "--limit", "1")
    assert doc["stores"][0]["rebuilt"] and "platypus" in next(h for h in doc["hits"] if h["type"] == "Spec")["snippet"]


@pytest.mark.parametrize("anchor", ["//host.invalid/share/x.md", r"\\host.invalid\share\x.md", "C:/x.md", "C:x.md",
                                    "/x.md"])
def test_an_anchor_with_a_drive_a_root_or_a_share_is_never_resolved(lab, monkeypatch, anchor):
    store = graphsearch.Store("k", lab / "notes" / "graph", "lab", "notes/graph")
    texts = meaning.Texts(store, lab, None)
    monkeypatch.setattr(Path, "resolve", lambda self, *a, **k: pytest.fail(f"resolved {self}"))
    assert texts.file(anchor) is None and texts.seen == {}


def test_a_private_document_is_not_read_for_a_public_store(lab, model, capsys, monkeypatch):
    monkeypatch.setattr(jsonld, "store_class", lambda cfg, store, project: ("public", "declared so"))
    _ask(capsys, "quokka")
    assert b"watchman" not in _bytes()


def test_one_changed_document_is_the_only_one_read_and_written_again(lab, model, capsys, monkeypatch):
    _ask(capsys, "quokka")
    before = dict(_rows("SELECT id, row FROM docs"))
    read = []
    real = meaning.Texts.read
    monkeypatch.setattr(meaning.Texts, "read", lambda self, path: read.append(path.name) or real(self, path))
    log = lab / "notes" / "decisions.md"
    log.write_text(log.read_text(encoding="utf-8").replace("green tea", "black coffee"), encoding="utf-8")
    _ask(capsys, "coffee")
    after = dict(_rows("SELECT id, row FROM docs"))
    assert set(read) == {"decisions.md"}
    assert [i for i in after if after[i] != before[i]] == ["adr-2026-01-03-tea"]


def test_a_store_drops_the_nodes_gone_and_keeps_one_row_for_an_id_said_twice(lab, model, capsys):
    _ask(capsys, "quokka")
    nodes = lab / "notes" / "graph" / "nodes"
    (nodes / "records.yaml").unlink()
    (nodes / "twice.yaml").write_text(NODES["features.yaml"], encoding="utf-8")
    _ask(capsys, "quokka")
    assert sorted(_rows("SELECT id FROM docs")) == sorted(_rows("SELECT id FROM nodes"))
    assert ("ddr-1",) not in _rows("SELECT id FROM docs")


def test_every_word_is_in_a_passage_and_none_is_longer_than_the_model_reads():
    body = " ".join(f"`wi-brain-x{i}`, word{i}" for i in range(400)) + " " + "x" * 2000 + " " + "字" * 300
    got = meaning.passages("A title of some words", body)
    assert all(sum(map(meaning._cost, p.split())) <= meaning.PASSAGE_TOKENS for p in got)
    said = " ".join(p.removeprefix("A title of some words. ") for p in got[1:])
    assert said.replace(" ", "") == body.replace(" ", "")
    long = meaning.passages(" ".join(["title"] * 200), "body")
    assert sum(p.count("title") for p in long[:-1]) == 200 and long[-1].endswith(". body")


def test_a_search_by_words_takes_out_of_this_index_what_turned_sealed(lab, model, capsys, monkeypatch):
    _ask(capsys, "quokka")
    plain = ["graphs", "search", "clock", "--project", "lab"]
    assert cli.main(plain) == 0 and b"watchman" in _bytes()
    with monkeypatch.context() as m:
        _sealed(m, "night.md")
        assert cli.main(plain) == 0
    assert b"watchman" not in _bytes() and b"quokka" in _bytes()
    monkeypatch.setattr(jsonld, "store_class", lambda cfg, store, project: ("sealed", "declared so"))
    assert cli.main(plain) == 0
    assert b"quokka" not in _bytes()


def _plain(capsys) -> dict:
    capsys.readouterr()
    assert cli.main(["graphs", "search", "clock", "--project", "lab", "--json"]) == 0
    return json.loads(capsys.readouterr().out)


def test_a_damaged_index_never_ends_a_search_by_words(lab, model, capsys):
    _ask(capsys, "quokka")
    path = graphsearch.index_path(graphsearch.MEANING)
    held = bytearray(path.read_bytes())
    for page in range(2 * 4096, len(held), 4096):   # its first pages say it is sound
        held[page:page + 4096] = b"\xff" * 4096
    path.write_bytes(held)
    doc = _plain(capsys)
    assert _ids(doc, "Feature") == ["feat-clock"]


@pytest.mark.parametrize("error", [sqlite3.DatabaseError("malformed"), OSError("disk full"),
                                   graphsearch.SearchError("lock refused")])
def test_what_keeps_the_index_from_being_cleaned_is_said(lab, model, capsys, monkeypatch, error):
    _ask(capsys, "quokka")

    def refuse(*a):
        raise error
    monkeypatch.setattr(meaning, "secure", refuse)
    doc = _plain(capsys)
    assert _ids(doc, "Feature") == ["feat-clock"] and "could not be cleaned" in doc["notice"]


def test_a_search_by_words_erases_nothing_for_a_class_it_cannot_read(lab, model, capsys, monkeypatch):
    _ask(capsys, "quokka")
    vectors = _rows("SELECT count(vec) FROM passages")
    with monkeypatch.context() as m:
        m.setattr(jsonld, "store_class", lambda *a: (_ for _ in ()).throw(ValueError("conflict marks")))
        assert _plain(capsys)["skipped"][0]["class"] == "sealed"   # it shows nothing of the store all the same
        assert _rows("SELECT count(vec) FROM passages") == vectors
        assert _ask(capsys, "quokka")["hits"] == [] and _rows("SELECT count(*) FROM passages") == [(0,)]


def test_the_documents_are_classed_again_only_when_a_class_moved(lab, model, capsys, monkeypatch):
    _ask(capsys, "quokka")
    asked = []
    real = meaning.Rules.may
    monkeypatch.setattr(meaning.Rules, "may", lambda self, path, *a: asked.append(path) or real(self, path, *a))
    _plain(capsys)
    assert asked
    asked.clear()
    _plain(capsys)
    assert asked == []
    _sealed(monkeypatch, "night.md")
    _plain(capsys)
    assert asked and b"watchman" not in _bytes()


def test_an_index_made_under_an_older_sqlite_still_loses_a_deleted_word(lab, model, capsys, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(meaning, "SECURE_DELETE", False)
        _ask(capsys, "quokka")
    log = lab / "notes" / "decisions.md"
    log.write_text(log.read_text(encoding="utf-8").replace("marmot", "badger"), encoding="utf-8")
    _ask(capsys, "badger")
    assert b"marmot" not in _bytes()


def test_a_tenants_document_is_read_for_that_tenants_store_only(lab, monkeypatch):
    rules = meaning.Rules(lab)
    monkeypatch.setattr(rules.declared, "store_of", lambda f: ("x", SimpleNamespace(cls="tenant:two", name="t")))
    may = [c for c in ("tenant:one", "confidential", "tenant:two", "private")
           if rules.may(lab / "x.md", lab / "notes" / "graph", c)]
    assert may == ["tenant:two"]


def test_a_node_with_keys_that_are_no_text_is_searched_as_the_others(lab, model, capsys):
    (lab / "notes" / "graph" / "nodes" / "odd.yaml").write_text(
        "- {id: feat-odd, type: Feature, status: have, title: Odd,\n   props: {2026-01-02: platypus, on: yes, 3: x, a: b}}\n",
        encoding="utf-8")
    assert _ids(_ask(capsys, "platypus", "--limit", "1"), "Feature") == ["feat-odd"]


@pytest.mark.parametrize("props", ["a platypus", "[a platypus]", "7"])
def test_props_that_are_no_mapping_and_an_anchor_no_system_takes_end_nothing(lab, model, capsys, props):
    (lab / "notes" / "graph" / "nodes" / "odd.yaml").write_text(
        f"- {{id: feat-odd, type: Feature, status: have, title: Odd, props: {props}}}\n"
        '- {id: spec-odd, type: Spec, status: active, title: Odd spec, anchor: "docs/\\0x.md"}\n', encoding="utf-8")
    doc = _ask(capsys, "odd platypus")
    assert "feat-odd" in _ids(doc, "Feature") and "spec-odd" in _ids(doc, "Spec")


# --- the setup --------------------------------------------------------------------------------------------------------

def _pin(monkeypatch, files: dict) -> None:
    monkeypatch.setitem(meaning.MODEL, "files",
                        {f: (hashlib.sha256(b).hexdigest(), len(b)) for f, b in files.items()})


def test_the_plan_writes_no_model_and_apply_fetches_then_encodes(lab, capsys, monkeypatch):
    files = {"tokenizer.json": b"{}", "onnx/model.onnx": b"weights"}
    _pin(monkeypatch, files)
    asked = []

    def serve(request, timeout):
        asked.append((request.full_url, dict(request.headers)))
        return io.BytesIO(files[request.full_url.split(meaning.MODEL["revision"] + "/")[1]])
    monkeypatch.setattr(urllib.request, "urlopen", serve)
    monkeypatch.setattr(meaning, "extra_missing", lambda: [])
    monkeypatch.setattr(meaning, "Encoder", lambda: toy)
    assert cli.main(["graphs", "meaning", "--project", "lab"]) == 0
    assert "plan only" in capsys.readouterr().out and asked == [] and not meaning.model_dir().exists()
    assert cli.main(["graphs", "meaning", "--project", "lab", "--apply"]) == 0
    assert sorted(p.name for p in meaning.model_dir().iterdir()) == ["model.onnx", "tokenizer.json"]
    assert len(asked) == 2 and all("lab" not in json.dumps(a) for a in asked)   # nothing of the owner's is sent
    last = capsys.readouterr().out.splitlines()[-1]
    have, total = last.split()[1], last.split()[3]
    assert have == total != "0"
    assert cli.main(["graphs", "meaning", "--project", "lab", "--apply"]) == 0 and len(asked) == 2   # idempotent


def test_a_file_that_is_not_the_pinned_one_is_never_kept(lab, capsys, monkeypatch):
    _pin(monkeypatch, {"tokenizer.json": b"good"})
    monkeypatch.setattr(urllib.request, "urlopen", lambda request, timeout: io.BytesIO(b"evil"))
    monkeypatch.setattr(meaning, "extra_missing", lambda: [])
    with pytest.raises(SystemExit, match="not the pinned file"):
        cli.main(["graphs", "meaning", "--project", "lab", "--apply"])
    assert list(meaning.model_dir().iterdir()) == []


def test_apply_without_the_extra_says_how_to_install_it(lab, capsys, monkeypatch):
    monkeypatch.setattr(meaning, "extra_missing", lambda: ["tokenizers"])
    assert cli.main(["graphs", "meaning", "--project", "lab", "--apply"]) == 1
    said = capsys.readouterr().out
    assert "--require-hashes -r " in said and "/locks/meaning.txt" in said.replace("\\", "/")
    assert "install brain" not in said   # a stranger's package on PyPI


def test_the_lock_named_is_the_checkouts_own_else_the_releases(tmp_path, monkeypatch):
    package = tmp_path / "packages" / "brain"
    monkeypatch.setattr(meaning, "__file__", str(package / "src" / "brain" / "meaning.py"))
    assert "-r https://raw.githubusercontent.com/RoJLD/brain/v" in meaning.install()
    (package / "locks").mkdir(parents=True)
    (package / "locks" / "meaning.txt").write_text("", encoding="utf-8")
    (package / "pyproject.toml").write_text("", encoding="utf-8")
    assert str(package / "locks" / "meaning.txt") in meaning.install()


def test_a_damaged_model_file_is_fetched_again(lab, capsys, monkeypatch):
    files = {"tokenizer.json": b"{}", "onnx/model.onnx": b"weights"}
    _pin(monkeypatch, files)
    asked = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda request, timeout: asked.append(request.full_url)
                        or io.BytesIO(files[request.full_url.split(meaning.MODEL["revision"] + "/")[1]]))
    monkeypatch.setattr(meaning, "extra_missing", lambda: [])
    monkeypatch.setattr(meaning, "Encoder", lambda: toy)
    meaning.model_dir().mkdir(parents=True)
    (meaning.model_dir() / "tokenizer.json").write_bytes(b"{}")
    (meaning.model_dir() / "model.onnx").write_bytes(b"\0" * 7)   # the right size, the wrong bytes
    assert cli.main(["graphs", "meaning", "--project", "lab"]) == 0
    assert "to fetch" in capsys.readouterr().out
    assert cli.main(["graphs", "meaning", "--project", "lab", "--apply"]) == 0
    assert [a.rsplit("/", 1)[-1] for a in asked] == ["model.onnx"]
    assert (meaning.model_dir() / "model.onnx").read_bytes() == b"weights"

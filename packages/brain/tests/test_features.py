import json
from pathlib import Path

import pytest

from brain import audit, cli, features, graph

from conftest import git_init, run_git
from test_audit import README, _found, _measure

SCHEMA = ("node_types: [WorkItem, Spec, ADR, Feature, CodeRef, Repo]\n"
          "edge_types: [decided_by, part_of, delivers, specified_by, implemented_by, tested_by, documented_in]\n"
          "statuses: [active, retired, todo, done, have, partial, planned, \"no\"]\n"
          "status_by_type:\n  Feature: [have, partial, planned, \"no\"]\n  CodeRef: [active, retired]\n"
          "  Repo: [active, retired]\n  WorkItem: [todo, done]\n")


@pytest.fixture
def fstore(tmp_path):
    """A store with the Feature and code layers, a spec, an ADR and an item."""
    s = tmp_path / "lab" / "notes" / "graph"
    (s / "nodes").mkdir(parents=True)
    (s / "edges").mkdir()
    (s / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (s / "nodes" / "work.yaml").write_text(
        "- {id: spec-x, type: Spec, status: active, title: \"Spec X\"}\n"
        "- {id: adr-2026-11-02-x, type: ADR, status: active, title: \"ADR X\"}\n"
        "- {id: wi-x, type: WorkItem, status: todo, title: \"Build X\"}\n", encoding="utf-8")
    return s


def _seed(s):
    features.add(s, "feat-lab-core", "Core: the engine | its CLI", "engine", "lab", status="have", value="high",
                 code=["src/lab/core.py::run", "src/lab/cli.py"], specs=["spec-x"], adrs=["adr-2026-11-02-x"])
    features.add(s, "feat-lab-core-fast", "Fast path", "engine", "lab", status="partial", parent="feat-lab-core",
                 code=["code:sib:sib/fast.py"])
    features.add(s, "feat-lab-search", "Search the matrix", "tools", "lab", items=["wi-x"])
    features.add(s, "feat-lab-never", "A thing we do not do", "tools", "lab", status="no", value="low")


def test_add_writes_nodes_coderefs_and_edges_once(fstore):
    _seed(fstore)
    nodes = (fstore / "nodes" / "features.yaml").read_text(encoding="utf-8")
    assert nodes.startswith("# Features:") and 'status: "no"' in nodes   # a bare no would read as false
    index = graph.node_index(fstore)
    assert index["feat-lab-never"][1]["status"] == "no"
    assert {i for i, (_, n) in index.items() if n["type"] in ("CodeRef", "Repo")} == {
        "repo-lab", "repo-sib", "code:lab:src/lab/core.py::run", "code:lab:src/lab/cli.py", "code:sib:sib/fast.py"}
    assert features.link(fstore, "feat-lab-core", code=["src/lab/cli.py"], specs=["spec-x"]) == []   # pairs exist
    new = features.link(fstore, "feat-lab-core", code=["src/lab/extra.py"])
    assert new == [{"from": "feat-lab-core", "to": "code:lab:src/lab/extra.py", "type": "implemented_by"}]
    m = features.load_store(fstore)
    assert m.code("feat-lab-core") == ["code:lab:src/lab/core.py::run", "code:lab:src/lab/cli.py",
                                       "code:lab:src/lab/extra.py"]
    assert m.parent("feat-lab-core-fast") == "feat-lab-core"
    assert m.into["feat-lab-search"] == [("delivers", "wi-x")]


@pytest.mark.parametrize("kwargs, message", [
    ({"fid": "lab-core"}, "a feature id is feat-"),
    ({"status": "done"}, "status 'done' is one of have"),
    ({"value": "huge"}, "value 'huge' is one of high"),
    ({"domain": ""}, "a domain is needed"),
    ({"code": ["src/x.py"], "specs": ["spec-nope"]}, "spec-nope: unknown node"),
    ({"parent": "spec-x"}, "a feature is part of a parent Feature"),
    ({"code": ["../x.py"]}, "bad path"),
    ({"code": ["code:spec:x.py"]}, "repo-spec: exists and is not a Repo"),
])
def test_add_refuses_bad_input_and_writes_nothing(fstore, kwargs, message):
    graph.add_item(fstore, "repo-spec", "not a repo", node_type="Spec", status="active")
    args = {"fid": "feat-lab-x", "title": "X", "domain": "d", "repo": "lab", **kwargs}
    with pytest.raises((features.FeatureError, ValueError), match=message):
        features.add(fstore, args.pop("fid"), args.pop("title"), args.pop("domain"), args.pop("repo"), **args)
    assert "feat-lab-x" not in graph.node_index(fstore)
    assert not (fstore / "nodes" / "code.yaml").exists() and not (fstore / "edges" / "features.yaml").exists()


def test_set_checks_before_writing(fstore):
    _seed(fstore)
    f = fstore / "nodes" / "features.yaml"
    before = f.read_text(encoding="utf-8")
    for bad in (["status=done"], ["value=huge"], ["domain="], ["type=WorkItem"]):
        with pytest.raises(features.FeatureError):
            features.set_feature(fstore, "feat-lab-search", bad)
    assert f.read_text(encoding="utf-8") == before
    with pytest.raises(features.FeatureError, match="unknown feature"):
        features.set_feature(fstore, "wi-x", ["status=have"])
    node = features.set_feature(fstore, "feat-lab-search", ["status=have", "module=D3"])
    assert node["status"] == "have" and node["props"]["module"] == "D3"


def test_render_groups_by_domain_nests_parts_and_is_stable(fstore):
    _seed(fstore)
    m = features.load_store(fstore)
    text = features.render(m, "lab")
    assert text == features.render(features.load_store(fstore), "lab")   # no date: the same graph, the same file
    assert features.MARKER in text and "**4 features: 1 have, 1 partial, 1 planned, 1 no.**" in text
    assert "| [engine](#engine) | 1 | 1 | 0 | 0 |" in text and "| [tools](#tools) | 0 | 0 | 1 | 1 |" in text
    engine = text.split("## engine")[1].split("## tools")[0]
    assert engine.index("`feat-lab-core`") < engine.index("↳ **Fast path** `feat-lab-core-fast`")
    assert "Core: the engine \\| its CLI" in engine                       # a pipe cannot break the table
    assert "[core.py::run](src/lab/core.py), [cli.py](src/lab/cli.py)" in engine
    assert "`sib:fast.py`" in engine                                      # another repo's code: not a link
    assert "`spec-x`, `adr-2026-11-02-x`" in engine
    assert "`wi-x`" in text.split("## tools")[1]
    assert "| Module |" not in text and "| Tests |" not in text and "| Docs |" not in text
    features.set_feature(fstore, "feat-lab-core", ["module=D3"])
    graph.add_item(fstore, "test-core", "tests/test_core.py", node_type="WorkItem")   # any node: Test arrives later
    features.link(fstore, "feat-lab-core", tests=["test-core"])
    text = features.render(features.load_store(fstore), "lab")
    assert "| Feature | Status | Value | Module | Code | Tests | Links |" in text and "| D3 |" in text
    assert features.render(m, "other").endswith("No feature yet.\n")
    assert features.check_view(None, text) == "missing"
    assert features.check_view(text.replace("\n", "\r\n"), text) == ""     # a CRLF checkout is the same file
    assert features.check_view(text + "x", text) == "stale"
    assert features.check_view("# my features\n", text) == "not generated"


def test_index_list_search_show_and_rebuild(fstore):
    _seed(fstore)
    db = features.open_index(fstore, "lab")
    try:
        assert [f["id"] for f in features.query_list(db)] == ["feat-lab-core", "feat-lab-core-fast",
                                                              "feat-lab-never", "feat-lab-search"]
        assert [f["id"] for f in features.query_list(db, status="have")] == ["feat-lab-core"]
        assert [f["id"] for f in features.query_list(db, domain="tools", value="low")] == ["feat-lab-never"]
        assert [f["id"] for f in features.query_search(db, "matr")] == ["feat-lab-search"]   # a prefix
        assert features.query_search(db, "feat-lab-core-fast")[0]["id"] == "feat-lab-core-fast"   # then its parent
        assert {f["id"] for f in features.query_search(db, "spec x")} == {"feat-lab-core"}  # a link's title
        assert features.query_search(db, "core.py run")[0]["id"] == "feat-lab-core"         # its code
        assert features.query_search(db, '"; DROP') == []
        assert features.query_search(db, "  ") == []
        show = features.query_show(db, "feat-lab-core")
        assert show["props"]["domain"] == "engine"
        assert {(x["dir"], x["type"], x["other"]) for x in show["links"]} >= {
            ("out", "implemented_by", "code:lab:src/lab/cli.py"), ("out", "specified_by", "spec-x"),
            ("in", "part_of", "feat-lab-core-fast")}
        assert features.query_show(db, "feat-nope") is None
        db.execute("UPDATE meta SET value = '0' WHERE key = 'fts'")   # an SQLite without FTS5: LIKE
        assert [f["id"] for f in features.query_search(db, "matrix search")] == ["feat-lab-search"]
    finally:
        db.close()
    path = features.index_path(fstore, "lab")
    assert path.is_file() and path.parent.parent == features.paths.brain_home()
    features.add(fstore, "feat-lab-new", "Brand new", "tools", "lab")
    db = features.open_index(fstore, "lab")   # the store changed: rebuilt
    try:
        assert "feat-lab-new" in {f["id"] for f in features.query_list(db)}
    finally:
        db.close()


@pytest.mark.parametrize("fts", ["1", "0"])   # with FTS5, and on an SQLite built without it
def test_search_takes_any_word_and_ranks(fstore, fts):
    """A question asked as a sentence finds its feature: any word, a prefix each, accents folded; an exact match is
    drowned neither by a common word nor by the features that name it."""
    _seed(fstore)
    features.add(fstore, "feat-lab-keys", "Sauvegarde chiffrée des clés", "tools", "lab", props={"note": "coffre_fort"})
    for n in range(12):
        features.add(fstore, f"feat-lab-part-{n}", f"Engine part {n}: is the engine of the engine", "engine", "lab")
    db = features.open_index(fstore, "lab")
    try:
        db.execute("UPDATE meta SET value = ? WHERE key = 'fts'", (fts,))

        def found(text, **kw):
            return [f["id"] for f in features.query_search(db, text, **kw)]
        assert found("where is the matrix that the engine reads?")[0] == "feat-lab-search"   # the rare word wins
        assert found("cles") == found("CLÉS") == found("clé") == ["feat-lab-keys"]
        assert found("la sauvegarde est-elle chiffree ?")[0] == "feat-lab-keys"
        assert found("coffre fort") == found("coffre_fort") == ["feat-lab-keys"]
        assert found("engine part 7")[0] == "feat-lab-part-7"            # every word, before the many with two
        assert found("feat-lab-core")[0] == "feat-lab-core"              # its id, not a feature that names it
        assert found("Fast path")[0] == "feat-lab-core-fast"             # its title
        assert found("Feat Lab Core")[0] == "feat-lab-core"
        assert len(found("engine")) >= 13 and len(found("engine", limit=3)) == 3
        assert found("where is engine part 7, please?")[0] == "feat-lab-part-7"   # a digit ranks
        assert found("x matrix") == ["feat-lab-search"]                  # but finds nothing beside a longer word
        assert found("what is the status of feat-lab-core-fast today")[:2] == ["feat-lab-core-fast", "feat-lab-core"]
        assert found("cle\u0301s") == found("№ clés") == ["feat-lab-keys"]   # an accent typed apart, a sign
        assert found("zzz") == found("?!") == found("") == [] and found("* OR NEAR(") == []
        row = features.query_search(db, "matrix")[0]
        assert set(row) == {"id", "title", "status", "domain", "repo", "value", "module"}
    finally:
        db.close()


@pytest.fixture(params=["1", "0"])   # with FTS5, and on an SQLite built without it
def search(request, fstore):
    """``search(text)``: the ids found among the features added by ``search.add(id, title, note)``."""
    def found(text):
        db = features.open_index(fstore, "lab")
        try:
            db.execute("UPDATE meta SET value = ? WHERE key = 'fts'", (request.param,))
            return [f["id"] for f in features.query_search(db, text)]
        finally:
            db.rollback()
            db.close()
    found.add = lambda fid, title, note="": features.add(fstore, fid, title, "tools", "lab", props={"note": note})
    return found


def test_every_word_goes_before_a_better_score_on_some(search):
    search.add("feat-lab-both", "Something else", "filler " * 200 + "quartz lantern")
    search.add("feat-lab-one", "Lantern lantern lantern")   # one word of the two, all over its title
    for n in range(6):
        search.add(f"feat-lab-q{n}", f"Quartz {n}")
    assert search("quartz lantern")[:2] == ["feat-lab-both", "feat-lab-one"]


def test_the_exact_title_goes_before_a_better_score(search):
    search.add("feat-lab-a", "Quartz lantern quartz lantern quartz lantern")
    search.add("feat-lab-z", "Quartz lantern", "filler " * 200)
    assert search("Quartz lantern") == search("quartz LANTERN") == ["feat-lab-z", "feat-lab-a"]


def test_of_two_ids_in_the_text_the_longest_goes_first(search):
    search.add("feat-lab-zed", "Zed tail zed tail zed tail")
    search.add("feat-lab-zed-tail", "Something else", "filler " * 200)
    assert search("what does feat-lab-zed-tail do")[:2] == ["feat-lab-zed-tail", "feat-lab-zed"]
    assert search("what does feat-lab-zed do")[0] == "feat-lab-zed"


def test_an_edge_types_name_is_no_word_of_the_feature(search, fstore):
    _seed(fstore)   # implemented_by, specified_by, decided_by, part_of, delivers
    for text in ("implemented", "specified by", "decided", "delivers"):
        assert search(text) == [], text
    assert search("Spec X") == ["feat-lab-core"]   # the node at its other end is


def test_a_propertys_name_is_no_word_of_the_feature(search, fstore):
    """« which PR merged it » is no question about every feature a merged PR has stamped."""
    features.add(fstore, "feat-lab-stamped", "Fast path", "engine", "lab", props={
        "status_pr": "ada/lab#7", "status_merged": "2026-11-02", "evidence": [{"seen_on": "a quartz bench"}]})
    for text in ("domain", "repo", "value", "pr", "merged", "status", "evidence", "seen", "which PR merged it"):
        assert search(text) == [], text
    for text in ("engine", "ada", "2026-11-02", "quartz bench"):   # what they hold is
        assert search(text) == ["feat-lab-stamped"], text


def test_a_ligature_is_found_by_its_letters(search):
    search.add("feat-lab-heart", "Le cœur de l'œuvre")
    search.add("feat-lab-paper", "Curriculum vitæ")
    assert search("coeur") == search("cœur") == search("OEUVRE") == ["feat-lab-heart"]
    assert search("vitae") == search("vitæ") == ["feat-lab-paper"]


@pytest.mark.parametrize("version", [1, 2])
def test_an_index_of_the_older_search_is_built_again(fstore, monkeypatch, version):
    """Its text is not folded (1), or holds the names of the properties (2): read as it is, it answers wrong."""
    _seed(fstore)
    with monkeypatch.context() as older:
        older.setattr(features, "INDEX_VERSION", version)
        db = features.open_index(fstore, "lab")
        db.execute("DELETE FROM features")
        db.commit()
        db.close()
    db = features.open_index(fstore, "lab")
    try:
        assert len(features.query_list(db)) == 4
    finally:
        db.close()


def test_named_statuses_in_pr_text():
    text = ("Delivers feat-brain-x: have and feat-brain-y -> partial; feat-brain-z=no, feat-brain-w → planned.\n"
            "Mentions feat-brain-bare and xfeat-brain-q: have, feat-brain-r: done.")
    assert features.named(text) == [("feat-brain-x", "have"), ("feat-brain-y", "partial"), ("feat-brain-z", "no"),
                                    ("feat-brain-w", "planned")]


def test_sync_prs_in_merge_order_once_and_a_later_hand_change_stands(fstore, capsys):
    _seed(fstore)
    prs = [{"number": 7, "title": "Search", "body": "feat-lab-search: partial", "mergedAt": "2026-11-01T10:00:00Z"},
           {"number": 9, "title": "Search done", "body": "feat-lab-search: have\nfeat-lab-ghost: have",
            "mergedAt": "2026-11-02T10:00:00Z"},
           {"number": 8, "title": "Core", "body": "keeps feat-lab-core: have", "mergedAt": "2026-11-01T12:00:00Z"}]
    assert features.sync_prs(fstore, [("lab", fstore)], fetch=lambda _: prs) == 2
    out = capsys.readouterr().out
    assert "feat-lab-search planned -> have (lab #9)" in out and "feat-lab-core have, evidence lab #8" in out
    assert "lab #9 names feat-lab-ghost, which is not a feature" in out
    node = graph.node_index(fstore)["feat-lab-search"][1]
    assert node["status"] == "have" and node["props"]["status_pr"] == "lab #9"
    assert node["props"]["status_merged"] == "2026-11-02T10:00:00Z"
    assert features.sync_prs(fstore, [("lab", fstore)], fetch=lambda _: prs) == 0   # applied once
    features.set_feature(fstore, "feat-lab-search", ["status=partial"])               # by hand, later
    assert features.sync_prs(fstore, [("lab", fstore)], fetch=lambda _: prs) == 0
    assert graph.node_index(fstore)["feat-lab-search"][1]["status"] == "partial"
    assert features.sync_prs(fstore, [("lab", fstore)], fetch=lambda _: None) == 0
    assert "the merged PRs of lab were not read (gh)" in capsys.readouterr().out


def _seed_two_repos(s):
    """An engine feature listed in the planning repo's matrix (repo plan, its code in eng), one with no code (repo
    eng), and one of the planning repo (repo plan, no code)."""
    graph.add_item(s, "repo-eng", "eng", node_type="Repo", status="active", file=features.CODE_NODES)
    features.add(s, "feat-eng-docs", "Doc fragments", "docs", "plan", code=["code:eng:src/eng/frag.py"])
    features.add(s, "feat-eng-acks", "Acks", "messages", "eng")
    features.add(s, "feat-plan-board", "The board", "backlog", "plan")


def _pr(num, body, merged):
    return {"number": num, "title": "t", "body": body, "mergedAt": merged}


def test_delivered_by_reads_the_coderefs_first_then_the_repo_prop(fstore):
    _seed(fstore)
    _seed_two_repos(fstore)
    m = features.load_store(fstore)
    assert features.delivered_by(m, "feat-eng-docs") == {"eng"}      # its code, not the matrix that lists it
    assert features.delivered_by(m, "feat-eng-acks") == {"eng"}      # no code: its repo prop
    assert features.delivered_by(m, "feat-lab-core-fast") == {"sib"}
    assert features.refusal({"eng"}, "planned", "plan", "have") == "a PR of plan, the feature is delivered by eng"
    assert features.refusal({"eng"}, "have", "eng", "partial") == "partial is below its status have"
    assert features.refusal({"eng"}, "partial", "ENG", "have") == ""
    assert features.refusal(set(), "planned", "any", "have") == "no delivering repo known (no CodeRef, no repo prop)"
    # a feature moved to eng whose old CodeRef in plan was retired: only eng delivers it
    feat = {"id": "feat-moved", "type": "Feature", "status": "have", "props": {"repo": "plan"}}
    old = {"id": "code:plan:old/frag.py", "type": "CodeRef", "status": "retired"}
    new = {"id": "code:eng:src/frag.py", "type": "CodeRef", "status": "active"}
    edges = [{"from": "feat-moved", "to": c["id"], "type": "implemented_by"} for c in (old, new)]
    assert features.delivered_by(features.build([[feat, old, new]], [edges]), "feat-moved") == {"eng"}
    new["status"] = "retired"   # only retired ones: all of them
    assert features.delivered_by(features.build([[feat, old, new]], [edges]), "feat-moved") == {"eng", "plan"}
    assert features.load_store(fstore, coverage=False).coverage == {}
    # foreign evidence: another repo's "repo #N", any case; no " #" is no evidence of a repo
    assert features.foreign_evidence({"eng"}, {"props": {"status_pr": "Plan #3"}})
    assert not features.foreign_evidence({"eng"}, {"props": {"status_pr": "ENG #3"}})
    assert not features.foreign_evidence({"eng"}, {"props": {"status_pr": "by hand"}})
    assert not features.foreign_evidence(set(), {"props": {"status_pr": "plan #3"}})
    # a store whose schema has no Feature type: each feature falls back to its repo prop
    (fstore / "schema.yaml").write_text(SCHEMA.replace("Feature, ", ""), encoding="utf-8")
    assert features.delivering(fstore, {"feat-x": {"props": {"repo": "Eng"}}, "feat-y": {}}) == {
        "feat-x": {"eng"}, "feat-y": set()}
    assert features.delivering(fstore, {"feat-y": {}}, "Lab") == {"feat-y": {"lab"}}


def test_sync_prs_refuses_a_feature_with_no_delivering_repo_known(fstore, capsys):
    """No CodeRef and no repo prop: no PR stamps it (a records PR could otherwise), unless the store's repo stands
    for the missing prop, as FEATURES.md reads it."""
    _seed(fstore)
    features.set_feature(fstore, "feat-lab-search", ["repo="])   # no repo prop, no code
    assert "repo" not in graph.node_index(fstore)["feat-lab-search"][1]["props"]
    prs = {"lab": [_pr(5, "feat-lab-search: have", "2026-12-11T10:00:00Z")],
           "plan": [_pr(9, "feat-lab-search: have", "2026-12-11T11:00:00Z")]}
    repos = [("lab", Path("lab")), ("plan", Path("plan"))]
    assert features.sync_prs(fstore, repos, fetch=lambda f: prs[str(f)]) == 0
    assert graph.node_index(fstore)["feat-lab-search"][1]["status"] == "planned"
    assert features.sync_prs(fstore, repos, fetch=lambda f: prs[str(f)], default_repo="lab") == 1
    node = graph.node_index(fstore)["feat-lab-search"][1]
    assert node["status"] == "have" and node["props"]["status_pr"] == "lab #5"   # never plan #9


def test_sync_prs_takes_only_the_delivering_repos_prs_never_a_records_pr(fstore, capsys):
    """The 2026-12-11 defect: a records PR that quotes the engine PR's declaration (`feat-x: have`) restamped the
    feature with itself; now only the engine's PR sets it, before or after the records PR."""
    _seed(fstore)
    _seed_two_repos(fstore)
    eng = [_pr(428, "feat-eng-docs: have\nfeat-eng-acks: have\nfeat-plan-board: have", "2026-12-11T10:00:00Z")]
    plan = [_pr(1437, "- feat-eng-docs: have (`status_pr: eng #428`)\n- `feat-eng-acks: have`",
                "2026-12-11T12:00:00Z"),
            _pr(1440, "feat-plan-board: partial", "2026-12-11T13:00:00Z")]
    repos = [("eng", Path("eng")), ("plan", Path("plan"))]
    fetch = {"eng": eng, "plan": plan}
    assert features.sync_prs(fstore, repos, fetch=lambda f: fetch[str(f)]) == 3
    nodes = graph.node_index(fstore)
    for fid in ("feat-eng-docs", "feat-eng-acks"):
        assert nodes[fid][1]["status"] == "have"
        assert nodes[fid][1]["props"]["status_pr"] == "eng #428"
        assert nodes[fid][1]["props"]["status_merged"] == "2026-12-11T10:00:00Z"
    board = nodes["feat-plan-board"][1]
    assert board["status"] == "partial" and board["props"]["status_pr"] == "plan #1440"   # its own repo's PR
    capsys.readouterr()
    assert features.sync_prs(fstore, repos, fetch=lambda f: fetch[str(f)]) == 0   # applied once, nothing to restamp


def test_sync_prs_never_moves_a_status_backwards(fstore, capsys):
    _seed(fstore)
    prs = [_pr(1, "feat-lab-search: have", "2026-11-01T10:00:00Z"),
           _pr(2, "feat-lab-search: planned (have once released)", "2026-11-02T10:00:00Z"),
           _pr(3, "feat-lab-core: partial", "2026-11-03T10:00:00Z")]   # feat-lab-core is have
    assert features.sync_prs(fstore, [("lab", fstore)], fetch=lambda _: prs) == 1
    nodes = graph.node_index(fstore)
    assert nodes["feat-lab-search"][1]["status"] == "have"
    assert nodes["feat-lab-search"][1]["props"]["status_pr"] == "lab #1"   # #2 is below: it moves nothing
    assert nodes["feat-lab-core"][1]["status"] == "have" and "status_pr" not in nodes["feat-lab-core"][1]["props"]
    features.set_feature(fstore, "feat-lab-core", ["status=partial"])      # a hand change can lower it
    assert graph.node_index(fstore)["feat-lab-core"][1]["status"] == "partial"


def test_sync_prs_gives_a_records_stamp_back_to_the_engine_pr_and_dry_runs(fstore, capsys):
    """A feature stamped by a records PR before the rule (its status_merged after the engine PR's merge) takes the
    engine PR again; with no engine PR that declares its status or a later one, it is left as it is."""
    _seed(fstore)
    _seed_two_repos(fstore)
    features.set_feature(fstore, "feat-eng-docs", ["status=have", "status_pr=plan #1437",
                                                   "status_merged=2026-12-11T12:00:00Z"])
    features.set_feature(fstore, "feat-eng-acks", ["status=have", "status_pr=plan #1420",
                                                   "status_merged=2026-12-11T12:00:00Z"])
    eng = [_pr(428, "feat-eng-docs: have", "2026-12-11T10:00:00Z"),
           _pr(431, "feat-eng-acks: partial", "2026-12-11T09:00:00Z")]   # below have: no evidence for have
    repos = [("eng", Path("eng")), ("plan", Path("plan"))]
    fetch = {"eng": eng, "plan": [_pr(1437, "feat-eng-docs: have", "2026-12-11T12:00:00Z")]}
    before = (fstore / "nodes" / "features.yaml").read_text(encoding="utf-8")
    assert features.sync_prs(fstore, repos, fetch=lambda f: fetch[str(f)], write=False) == 1
    assert "features: feat-eng-docs have, evidence eng #428 (was plan #1437)" in capsys.readouterr().out
    assert (fstore / "nodes" / "features.yaml").read_text(encoding="utf-8") == before   # the dry run wrote nothing
    assert features.sync_prs(fstore, repos, fetch=lambda f: fetch[str(f)]) == 1
    nodes = graph.node_index(fstore)
    assert nodes["feat-eng-docs"][1]["props"]["status_pr"] == "eng #428"
    assert nodes["feat-eng-docs"][1]["props"]["status_merged"] == "2026-12-11T10:00:00Z"
    assert nodes["feat-eng-acks"][1]["props"]["status_pr"] == "plan #1420"   # left: nothing better to show
    assert features.sync_prs(fstore, repos, fetch=lambda f: fetch[str(f)]) == 0


def _cli_project(tmp_path, monkeypatch, fstore):
    root = fstore.parent.parent
    (tmp_path / "projects.yaml").write_text(f"lab:\n  root: {root.as_posix()}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    return root


def _two_checkouts(tmp_path, monkeypatch, fstore):
    """The planning repo (plan, it holds the store) and the engine's (eng), both cloned, in one project."""
    root, eng = fstore.parent.parent, tmp_path / "eng"
    for f in (root / "tools" / "plan.py", root / "README.md", eng / "README.md", eng / "src" / "eng" / "frag.py"):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "projects.yaml").write_text(
        f"lab:\n  root: {root.as_posix()}\n  repos: [{{path: ., name: plan}}, {{path: ../eng}}]\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    return ["--project", "lab", "--root", str(root), "features"]


def _code_of(fstore, fid):
    return features.load_store(fstore).code(fid)


def test_a_code_path_goes_to_the_repo_that_delivers_the_feature(fstore, tmp_path, monkeypatch, capsys):
    """wi-brain-features-link-repo: a feature listed by the planning repo with its code in the engine's."""
    base = _two_checkouts(tmp_path, monkeypatch, fstore)
    _seed_two_repos(fstore)   # feat-eng-docs: repo plan, code in eng; feat-plan-board: repo plan, no code
    new = ["src/eng/new.py::Thing", "src\\eng\\frag.py", "README.md", "tools/plan.py", "code:plan:src/eng/x.py"]
    assert cli.main(base + ["link", "feat-eng-docs", *[x for ref in new for x in ("--code", ref)]]) == 0
    assert _code_of(fstore, "feat-eng-docs") == [
        "code:eng:src/eng/frag.py",
        "code:eng:src/eng/new.py::Thing",   # no checkout has it yet (its PR is open): the repo of the feature's code
        "code:eng:README.md",               # both have one: the repo of the feature's code first
        "code:plan:tools/plan.py",          # only the planning repo has it
        "code:plan:src/eng/x.py"]           # an explicit id wins
    err = capsys.readouterr().err
    assert err.count("warning") == 1 and "src/eng/new.py: in no checkout of the project (plan, eng)" in err
    assert "linked as code:eng:src/eng/new.py::Thing (give code:<repo>:<path> for another repo)" in err


def test_a_code_path_of_a_feature_with_no_code_yet(fstore, tmp_path, monkeypatch, capsys):
    """Its repo prop is all there is: a file is where a checkout has it, a missing one where its folders are."""
    base = _two_checkouts(tmp_path, monkeypatch, fstore)
    _seed_two_repos(fstore)
    assert cli.main(base + ["add", "feat-lab-a", "--title", "A", "--domain", "d", "--code", "src/eng/frag.py",
                            "--code", "src/eng/later.py", "--code", "gone/z.py"]) == 0
    assert _code_of(fstore, "feat-lab-a") == ["code:eng:src/eng/frag.py", "code:eng:src/eng/later.py",
                                              "code:plan:gone/z.py"]
    assert graph.node_index(fstore)["feat-lab-a"][1]["props"]["repo"] == "plan"   # the matrix that lists it, as before
    err = capsys.readouterr().err
    assert "src/eng/later.py: in no checkout" in err and "gone/z.py: in no checkout" in err and "frag.py" not in err
    assert cli.main(base + ["link", "feat-lab-a", "--code", "../x.py"]) == 1 and "bad path" in capsys.readouterr().err


def test_a_code_path_of_a_feature_with_code_in_two_repos(fstore, tmp_path):
    """A file not written yet goes to the one of the two that has its folders, not to the one with the most code."""
    _seed_two_repos(fstore)
    features.link(fstore, "feat-eng-docs", code=["code:plan:tools/a.py", "code:plan:tools/b.py"])
    plan, eng = fstore.parent.parent, tmp_path / "eng"
    (plan / "tools").mkdir()
    (eng / "src" / "eng").mkdir(parents=True)
    places = [("plan", plan), ("eng", eng), ("Third", tmp_path)]
    for path, repo in (("src/eng/new.py", "eng"), ("tools/new.py", "plan"), ("nowhere/new.py", "plan")):
        assert features.place_code(fstore, "feat-eng-docs", [path], places, "plan")[0] == [f"code:{repo}:{path}"]
    (tmp_path / "src" / "eng" / "deep").mkdir(parents=True)   # another checkout has more of its folders: not its code's
    assert features.place_code(fstore, "feat-eng-docs", ["src/eng/deep/x.py"], places)[0] == [
        "code:eng:src/eng/deep/x.py"]


def test_a_feature_whose_code_is_all_retired_keeps_its_repo(fstore, tmp_path):
    _seed_two_repos(fstore)
    nodes = graph.load_yaml_list(fstore / "nodes" / "code.yaml")
    (fstore / "nodes" / "code.yaml").write_text("".join(
        graph.render_node({**n, "status": "retired"} if n["type"] == "CodeRef" else n) for n in nodes),
        encoding="utf-8")
    assert features.load_store(fstore).code("feat-eng-docs") == []
    places = [("plan", fstore.parent.parent), ("eng", tmp_path)]
    assert features.place_code(fstore, "feat-eng-docs", ["new.py"], places, "plan")[0] == ["code:eng:new.py"]


def test_a_code_id_needs_no_repo_of_the_feature(fstore):
    """code:<repo>:<path>, the form the refusal of a short path asks for, is taken; a short one is still refused."""
    _seed(fstore)
    features.set_feature(fstore, "feat-lab-search", ["repo="])
    for code in (["src/a.py"], ["code:sib:src/a.py", "src/b.py"]):
        with pytest.raises(features.FeatureError, match="no repo prop, so a short CodeRef has no repo"):
            features.link(fstore, "feat-lab-search", code=code)
    assert features.link(fstore, "feat-lab-search", code=["code:sib:src/a.py"]) == [
        {"from": "feat-lab-search", "to": "code:sib:src/a.py", "type": "implemented_by"}]
    assert features.load_store(fstore).code("feat-lab-search") == ["code:sib:src/a.py"]


def test_the_command_links_a_short_path_of_a_feature_with_no_repo(fstore, tmp_path, monkeypatch):
    base = _two_checkouts(tmp_path, monkeypatch, fstore)
    _seed_two_repos(fstore)
    features.set_feature(fstore, "feat-eng-docs", ["repo="])
    assert cli.main(base + ["link", "feat-eng-docs", "--code", "src/a.py"]) == 0
    assert "code:eng:src/a.py" in _code_of(fstore, "feat-eng-docs")


def test_a_link_with_no_path_to_place_looks_at_no_checkout(fstore, tmp_path, monkeypatch, capsys):
    """A project whose repos cannot be resolved here (one on another drive: relpath's ValueError) links as before."""
    from brain.commands import _common
    from brain.commands import features as cmd
    base = _two_checkouts(tmp_path, monkeypatch, fstore)
    _seed_two_repos(fstore)

    def _repos(args, root):
        raise ValueError("path is on mount 'Q:', start on mount 'C:'")
    monkeypatch.setattr(cmd, "_repos", _repos)
    monkeypatch.setattr(_common, "_repos", _repos)
    assert cli.main(base + ["link", "feat-eng-docs", "--parent", "feat-plan-board", "--code", "code:eng:src/a.py"]) == 0
    assert capsys.readouterr().err == ""
    assert cli.main(base + ["link", "feat-eng-docs", "--code", "src/b.py"]) == 0
    assert "code:eng:src/b.py" in _code_of(fstore, "feat-eng-docs")
    assert "eng has no checkout here to look in" in capsys.readouterr().err


def test_a_code_path_whose_repo_is_not_cloned_here_is_not_given_to_another(fstore, tmp_path):
    _seed_two_repos(fstore)
    plan = fstore.parent.parent
    (plan / "README.md").write_text("x\n", encoding="utf-8")
    ids, said = features.place_code(fstore, "feat-eng-acks", ["README.md"], [("plan", plan)])   # no code: its repo prop
    assert ids == ["code:eng:README.md"] and "eng has no checkout here to look in" in said[0]
    ids, said = features.place_code(fstore, "feat-eng-acks", ["src/eng/new.py"], [("plan", plan)])
    assert ids == ["code:eng:src/eng/new.py"] and "eng has no checkout here to look in" in said[0]   # nobody has it
    ids, said = features.place_code(fstore, "feat-eng-docs", ["README.md"], [("plan", plan)], "plan")
    assert ids == ["code:eng:README.md"] and "eng has no checkout here to look in" in said[0]
    assert features.place_code(fstore, "feat-eng-docs", ["code:x:y.py"], []) == (["code:x:y.py"], [])


def test_cli_add_render_check_list_and_sync_offline(fstore, tmp_path, monkeypatch, capsys):
    root = _cli_project(tmp_path, monkeypatch, fstore)
    base = ["--project", "lab", "--root", str(root), "features"]
    assert cli.main(base + ["add", "feat-lab-core", "--title", "Core", "--domain", "engine", "--status", "have",
                            "--code", "src/lab/core.py"]) == 0
    assert "add: feat-lab-core [have]" in capsys.readouterr().out
    assert graph.node_index(fstore)["feat-lab-core"][1]["props"]["repo"] == "lab"   # the root's repo by default
    assert cli.main(base + ["add", "feat-lab-bad", "--title", "B", "--domain", "d", "--spec", "spec-nope"]) == 1
    assert "spec-nope: unknown node" in capsys.readouterr().err
    assert cli.main(base + ["link", "feat-lab-core", "--spec", "spec-x"]) == 0
    assert cli.main(base + ["set", "feat-lab-core", "value=high"]) == 0
    capsys.readouterr()
    assert cli.main(base + ["render"]) == 1
    assert "FEATURES.md of lab: missing" in capsys.readouterr().out
    assert cli.main(base + ["render", "--write"]) == 0 and (root / "FEATURES.md").is_file()
    assert cli.main(base + ["render"]) == 0
    assert cli.main(base + ["render", "--repo", "sib"]) == 1   # another repo: --out its worktree
    assert cli.main(base + ["list", "--json"]) == 0
    capsys.readouterr()
    assert cli.main(base + ["search", "core"]) == 0 and "feat-lab-core" in capsys.readouterr().out
    assert cli.main(base + ["search", "zzz"]) == 0 and "no feature matches" in capsys.readouterr().out
    assert cli.main(base + ["show", "feat-lab-core", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["value"] == "high"
    assert cli.main(base + ["show", "feat-lab-nope"]) == 1
    (root / "FEATURES.md").write_text("# by hand\n", encoding="utf-8")
    assert cli.main(base + ["render", "--write"]) == 1           # not generated: never overwritten
    assert "is not generated" in capsys.readouterr().err
    (root / "FEATURES.md").unlink()
    calls = []
    monkeypatch.setattr(graph, "research_graph", lambda r, s, *a: calls.append(a) or 0)
    monkeypatch.setattr(features, "fetch_prs", lambda _: pytest.fail("--offline calls gh"))
    assert cli.main(["--project", "lab", "--root", str(root), "sync", "--offline"]) == 0
    assert calls == [("sync", "--write"), ("kanban", "--write")] and (root / "FEATURES.md").is_file()


def test_audit_features_md_and_links(fstore):
    _seed(fstore)
    features.add(fstore, "feat-lab-claimed", "Claimed, no code", "tools", "lab", status="have")
    store = {f"notes/graph/{p.relative_to(fstore).as_posix()}": p.read_text(encoding="utf-8")
             for p in fstore.rglob("*.yaml")}
    code = {"README.md": README, "src/lab/__init__.py": "", "src/lab/core.py": "def run():\n    pass\n",
            "src/lab/cli.py": "def main():\n    pass\n", "src/lab/orphan.py": "def f():\n    pass\n",
            "tests/test_core.py": "x\n", "tests/test_cli.py": "x\n", "tests/test_orphan.py": "x\n"}
    res = _measure({"lab": {**store, **code}}, {"lab": {"production": True}})
    found = _found(res)
    assert found[("features.md", "FEATURES.md")] == "P1"                    # missing, on a production repo
    assert found[("feature.links", "src/lab/orphan.py")] == "P1"            # no feature is implemented by it
    assert ("feature.links", "src/lab/core.py") not in found                # a symbol's CodeRef covers its file
    assert found[("feature.links", "feat-lab-claimed")] == "P1"             # have, and no implemented_by
    assert ("feature.links", "feat-lab-core-fast") not in found            # partial, its code in another repo
    assert ("feature.links", "feat-lab-search") not in found               # planned: no code needed
    assert _found(_measure({"lab": {**store, **code}}))[("feature.links", "src/lab/orphan.py")] == "P2"   # not prod
    m = features.load_store(fstore, "lab")
    view = features.render(m, "lab")
    res = _measure({"lab": {**store, **code, "FEATURES.md": view}})
    assert ("features.md", "FEATURES.md") not in _found(res)
    res = _measure({"lab": {**store, **code, "FEATURES.md": view.replace("partial", "have", 1)}})
    assert _found(res)[("features.md", "FEATURES.md")] == "P0"              # stale: states something false
    assert "features.md" not in [x["check"] for x in res["repos"][0]["not_measured"]]


# --- the matrix split by repo, and the public render (wi-brain-features-repo-split) ---

PUBLIC_CFG = {"v": 1, "identity": {"owner": "Ada"},
              "public": {"repos": ["acme/engine"], "deny": {"people": ["Ada"], "repos": ["ada-private"]}}}
OWNER_TITLE = "Owner-alone guard: refuses what only the owner does"


@pytest.fixture
def public_clone(tmp_path, monkeypatch):
    """Ada's config.json naming acme/engine public, and a checkout of the engine (repo sib) whose origin is it."""
    cfg = tmp_path / "ada-brain" / "config.json"
    cfg.parent.mkdir()
    cfg.write_text(json.dumps(PUBLIC_CFG), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    clone = git_init(tmp_path / "engine")
    run_git(clone, "remote", "add", "origin", "https://github.com/acme/engine.git")
    return clone


def _seed_split(s):
    """lab's features, and the engine's (repo sib): one titled and named after its owner, its code, tests and docs
    in both repos, linked to lab's spec, ADR and item; a part of it in another domain."""
    _seed(s)
    for nid in ("test:sib:tests/test_guard.py", "test:lab:tests/test_hook.py", "doc:sib:README.md::guards",
                "doc:lab:docs/private.md::guard"):
        graph.add_item(s, nid, nid, node_type="WorkItem")   # any node: Test and Doc are the links layer's
    features.add(s, "feat-sib-ada-guard", "Ada-alone guard: refuses what only Ada does", "guards", "sib",
                 status="have", code=["code:sib:sib/guard.py", "code:lab:src/lab/hook.py"],
                 tests=["test:sib:tests/test_guard.py", "test:lab:tests/test_hook.py"],
                 docs=["doc:sib:README.md::guards", "doc:lab:docs/private.md::guard"], specs=["spec-x"],
                 adrs=["adr-2026-11-02-x"], items=["wi-x"])
    features.add(s, "feat-sib-ssh", "Over ssh too", "remote", "sib", status="partial", parent="feat-sib-ada-guard",
                 code=["code:sib:sib/ssh.py"])
    features.set_feature(s, "feat-sib-ada-guard", [f"public_title={OWNER_TITLE}", "public_id=feat-sib-owner-guard"])


def test_public_render_is_neutral_stable_and_loses_nothing_in_the_brain(fstore, public_clone):
    _seed_split(fstore)
    m = features.load_store(fstore)
    text = features.render(m, "sib", public=True)
    assert features.MARKER in text and "**2 features: 1 have, 1 partial, 0 planned, 0 no.**" in text
    assert f"**{OWNER_TITLE}** `feat-sib-owner-guard`" in text and "part of `feat-sib-owner-guard`" in text
    assert "[guard.py](sib/guard.py)" in text and "hook.py" not in text            # only the repo's own code
    assert "`test:sib:tests/test_guard.py`" in text and "test:lab" not in text
    assert "`doc:sib:README.md::guards`" in text and "doc:lab" not in text
    for private in ("Ada", "ada-guard", "spec-x", "adr-2026-11-02-x", "wi-x", "notes/graph", "feat-lab"):
        assert private not in text
    assert features.denied_lines(text) == []                                       # brain check --public passes it
    # deterministic: the same graph, nodes in any order, the same file
    nodes = [graph.load_yaml_list(f) for f in sorted((fstore / "nodes").glob("*.yaml"))]
    edges = [graph.load_yaml_list(f) for f in sorted((fstore / "edges").glob("*.yaml"))]
    shuffled = features.build([list(reversed(n)) for n in reversed(nodes)], edges)
    shuffled.coverage = m.coverage
    assert features.render(shuffled, "sib", public=True) == text == features.render(m, "sib", public=True)
    # the brain's own render keeps everything: the title, the id, the other repo's code and the records
    full = features.render(m, "sib")
    assert "**Ada-alone guard: refuses what only Ada does** `feat-sib-ada-guard`" in full
    assert "`lab:hook.py`" in full and "`spec-x`, `adr-2026-11-02-x`, `wi-x`" in full
    assert any("people term 'Ada'" in x for x in features.denied_lines(full))
    assert features.render(m, "lab", public=True).count("feat-sib") == 0         # each repo its own features
    assert "feat-sib" not in features.render(m, "lab")


def test_public_id_is_a_feature_id_no_other_node_has(fstore):
    _seed_split(fstore)
    for bad, why in (("public_id=Owner Guard", "is a feature id"), ("public_id=feat-lab-core", "already a node's id"),
                     ("public_id=feat-sib-owner-guard", "another feature's public_id")):
        with pytest.raises(features.FeatureError, match=why):
            features.set_feature(fstore, "feat-sib-ssh", [bad])
    assert features.set_feature(fstore, "feat-sib-ada-guard", ["public_id=feat-sib-owner-guard"])   # its own


def test_public_checkout_reads_the_remotes_against_public_repos(public_clone, tmp_path, monkeypatch):
    assert features.public_checkout(public_clone)
    other = git_init(tmp_path / "fork")
    run_git(other, "remote", "add", "origin", "https://github.com/acme/private-thing.git")
    assert not features.public_checkout(other)
    assert not features.public_checkout(tmp_path / "missing")
    run_git(other, "remote", "add", "upstream", "git@github.com:acme/engine.git")   # any remote of the list
    assert features.public_checkout(other)
    monkeypatch.setenv("BRAIN_CONFIG", str(tmp_path / "none.json"))                # no public.repos: never public
    assert not features.public_checkout(public_clone)


def test_cli_renders_the_public_matrix_into_the_engine_checkout(fstore, public_clone, tmp_path, monkeypatch,
                                                                  capsys):
    _seed_split(fstore)
    features.add(fstore, "feat-sib-notes", "Ada's notes", "notes", "sib")         # no public_title yet
    root = _cli_project(tmp_path, monkeypatch, fstore)
    out = public_clone / "FEATURES.md"
    base = ["--project", "lab", "--root", str(root), "features", "render", "--repo", "sib", "--out", str(out)]
    assert cli.main(base) == 1
    got = capsys.readouterr()
    assert "FEATURES.md of sib (public): missing" in got.out
    assert "warning: the public FEATURES.md of sib" in got.err and "people term 'Ada'" in got.err
    assert "public_title=" in got.err
    assert cli.main(base + ["--write"]) == 0 and "written (sib, public render)" in capsys.readouterr().out
    assert out.read_text(encoding="utf-8") == features.render(features.load_store(fstore, "lab"), "sib",
                                                              "notes/graph", public=True)
    assert cli.main(base) == 0
    features.set_feature(fstore, "feat-sib-notes", ["public_title=The owner's notes"])
    assert cli.main(base) == 1                                                   # the neutral title: re-rendered
    capsys.readouterr()
    assert cli.main(base + ["--write"]) == 0 and capsys.readouterr().err == ""   # nothing denied left
    assert cli.main(["--project", "lab", "--root", str(root), "features", "render", "--write"]) == 0
    assert "feat-sib" not in (root / "FEATURES.md").read_text(encoding="utf-8")  # the brain's: its own features


def test_cli_check_accepts_the_full_render_in_a_public_clone_unless_strict(fstore, public_clone, tmp_path,
                                                                           monkeypatch, capsys):
    _seed_split(fstore)
    root = _cli_project(tmp_path, monkeypatch, fstore)
    out = public_clone / "FEATURES.md"
    out.write_text(features.render(features.load_store(fstore, "lab"), "sib", "notes/graph"), encoding="utf-8")
    base = ["--project", "lab", "--root", str(root), "features", "render", "--repo", "sib", "--out", str(out)]
    assert cli.main(base) == 0
    assert "(public): up to date (the full render: config.json features.public_strict" in capsys.readouterr().out
    conf = tmp_path / "ada-brain" / "config.json"
    conf.write_text(json.dumps({**PUBLIC_CFG, "features": {"public_strict": True}}), encoding="utf-8")
    assert features.public_strict()
    assert cli.main(base) == 1 and "(public): stale" in capsys.readouterr().out
    assert cli.main(base + ["--write"]) == 0 and cli.main(base) == 0              # the public render passes


def test_check_view_accepts_a_second_render_and_public_strict_is_off_by_default(tmp_path, monkeypatch):
    assert features.check_view("a\r\n", "b\n", "a\n") == "" and features.check_view("a\n", "b\n") == "not generated"
    monkeypatch.setenv("BRAIN_CONFIG", str(tmp_path / "none.json"))
    assert not features.public_strict()
    for opts in ({}, {"public_strict": False}, {"public_strict": "yes"}, []):
        (tmp_path / "c.json").write_text(json.dumps({"v": 1, "features": opts}), encoding="utf-8")
        monkeypatch.setenv("BRAIN_CONFIG", str(tmp_path / "c.json"))
        assert not features.public_strict()


def test_audit_compares_each_repo_with_its_own_render(fstore, public_clone, monkeypatch):
    _seed_split(fstore)
    store = {f"notes/graph/{p.relative_to(fstore).as_posix()}": p.read_text(encoding="utf-8")
             for p in fstore.rglob("*.yaml")}
    m = features.load_store(fstore, "lab")
    lab = {**store, "README.md": README, "src/lab/__init__.py": "", "src/lab/core.py": "def run():\n    pass\n",
           "src/lab/cli.py": "def main():\n    pass\n", "FEATURES.md": features.render(m, "lab")}
    sib = {"README.md": README, "sib/__init__.py": "", "sib/guard.py": "def g():\n    pass\n",
           "sib/ssh.py": "def s():\n    pass\n"}
    root = Path("/m/lab")
    p = audit.projects.Project("demo", root, [root / "notes" / "graph"])
    cfgs = [audit.projects.Repo("lab", root), audit.projects.Repo("sib", public_clone)]
    from test_inventory import mem

    def measure(view, lab_view=lab["FEATURES.md"]):
        files = {**sib, **({"FEATURES.md": view} if view is not None else {})}
        return audit.measure(p, cfgs, {"lab": mem({**lab, "FEATURES.md": lab_view}, "lab"), "sib": mem(files, "sib")})

    def fix_of(res, repo):
        return next(f["fix"] for r in res["repos"] if r["name"] == repo for f in r["findings"]
                    if f["check"] == "features.md")

    public_view, full_view = features.render(m, "sib", public=True), features.render(m, "sib")
    assert ("features.md", "FEATURES.md") not in _found(measure(public_view), "sib")
    assert ("features.md", "FEATURES.md") not in _found(measure(None), "lab")     # lab's own: its render
    # the full render, what a public clone's file held before the public render: still passes by default
    assert ("features.md", "FEATURES.md") not in _found(measure(full_view), "sib")
    # rendered from lab's store: a render whose rows moved since lags (P2, the release renders it again), not P0
    res = measure(public_view + "| a row since |\n")
    assert _found(res, "sib")[("features.md", "FEATURES.md")] == "P2"
    assert "behind its render" in next(f["why"] for f in res["repos"][1]["findings"] if f["check"] == "features.md")
    orig = features.render
    with monkeypatch.context() as mp:   # a coverage snapshot refreshed since sib's file was rendered: still passes
        mp.setattr(features, "render", lambda *a, **k: orig(*a, **k) + "| **x** `feat-x` | have | 96.1 % covered |\n")
        stale_figures = public_view + "| **x** `feat-x` | have | 12 % covered |\n"
        assert ("features.md", "FEATURES.md") not in _found(measure(stale_figures), "sib")
        assert _found(measure(stale_figures + "| y |\n"), "sib")[("features.md", "FEATURES.md")] == "P2"
    assert "--repo sib --out <a worktree of sib>/FEATURES.md --write (the public render)" in fix_of(res, "sib")
    assert _found(measure("# my features\n"), "sib")[("features.md", "FEATURES.md")] == "P0"   # not generated
    assert _found(measure(None), "sib")[("features.md", "FEATURES.md")] == "P2"     # missing, not production
    res = measure(public_view, lab_view=lab["FEATURES.md"] + "x")                    # the home repo: exact, P0
    assert fix_of(res, "lab") == "brain features render --write (run by brain sync), then commit it"
    assert _found(res, "lab")[("features.md", "FEATURES.md")] == "P0"


def test_lag_view_masks_the_coverage_figures_and_keeps_a_render_of_the_wrong_kind_stale():
    """Engine debt batch 6 (the owner's answer of 2026-11-30): a FEATURES.md rendered from another repo's store passes
    when only its coverage figures moved, lags when its Feature rows did, and stays stale when it is a render of a
    kind the check does not accept (a full render where only the public one passes)."""
    full = f"# Features\n\n{features.MARKER} (run by `brain sync`)\n\n| f | 96.1 % covered; `t` |\n"
    pub = f"# Features\n\n{features.MARKER} {features.PUBLIC_MARK} neutral\n\n| f | 96.1 % covered; `t` |\n"
    assert features.masked("| 7 % covered | 96.1 % covered |") == "| N % covered | N % covered |"
    titled = "| **Tests 50 % covered** `f` | have | 50 % covered; `t` |"   # a title's figure is not the cell's
    assert features.masked(titled) == "| **Tests 50 % covered** `f` | have | N % covered; `t` |"
    assert features.lag_view(full + titled.replace("50", "60", 1), full + titled) == features.LAGS
    quoted = full + "| **About (a public render: x)** `f` |\n"                     # the kind is the intro's
    assert features.lag_view(quoted, pub) == "stale" and features.lag_view(quoted + "| g |\n", quoted) == features.LAGS
    assert features.lag_view(full.replace("96.1", "84"), full) == ""                     # the figures only
    assert features.lag_view(full.replace("\r", "").replace("\n", "\r\n").replace("96.1", "100"), full) == ""
    assert features.lag_view(full + "| g |  |\n", full) == features.LAGS               # a row since
    assert features.lag_view(pub.replace("96.1", "5"), pub, full) == ""                 # the public one, accepted
    assert features.lag_view(full + "| g |  |\n", pub, full) == features.LAGS           # full accepted too: a lag
    assert features.lag_view(full, pub) == "stale"                                      # strict: the wrong kind
    assert features.lag_view(pub, full) == "stale"                                      # a public one where full is due
    assert features.PUBLIC_MARK in features._intro("r", "notes/graph", True)[2]
    assert features.PUBLIC_MARK not in "\n".join(features._intro("r", "notes/graph", False))


def test_audit_holds_a_public_clone_to_the_public_render_only_when_the_owner_opts_in(fstore, public_clone,
                                                                                     tmp_path, monkeypatch):
    _seed_split(fstore)
    store = {f"notes/graph/{p.relative_to(fstore).as_posix()}": p.read_text(encoding="utf-8")
             for p in fstore.rglob("*.yaml")}
    m = features.load_store(fstore, "lab")
    lab = {**store, "README.md": README, "src/lab/__init__.py": "", "FEATURES.md": features.render(m, "lab")}
    root = Path("/m/lab")
    p = audit.projects.Project("demo", root, [root / "notes" / "graph"])
    cfgs = [audit.projects.Repo("lab", root), audit.projects.Repo("sib", public_clone)]
    from test_inventory import mem

    def found(view, cfg):
        conf = tmp_path / "opt" / "config.json"
        conf.parent.mkdir(exist_ok=True)
        conf.write_text(json.dumps(cfg), encoding="utf-8")
        monkeypatch.setenv("BRAIN_CONFIG", str(conf))
        sib = {"README.md": README, "sib/__init__.py": "", "sib/guard.py": "def g():\n    pass\n", "FEATURES.md": view}
        res = audit.measure(p, cfgs, {"lab": mem(lab, "lab"), "sib": mem(sib, "sib")})   # a repo with code
        return [f for r in res["repos"] if r["name"] == "sib" for f in r["findings"] if f["check"] == "features.md"]

    public_view, full_view = features.render(m, "sib", public=True), features.render(m, "sib")
    strict = {**PUBLIC_CFG, "features": {"public_strict": True}}
    assert [f["severity"] for f in found(full_view, strict)] == ["P0"]              # the opt-in: public only
    assert "(the public render)" in found(full_view, strict)[0]["fix"]
    assert found(public_view, strict) == []
    # no public.repos: a sibling that is not a public clone is held to the full render, the plain fix
    plain = {"v": 1, "identity": {"owner": "Ada"}}
    assert found(full_view, plain) == []
    [stale] = found(public_view, plain)
    assert stale["severity"] == "P0" and "(the public render)" not in stale["fix"]
    assert stale["fix"] == ("from the brain's worktree, brain features render --repo sib --out <a worktree of sib>/"
                            "FEATURES.md --write, then commit it there")


def test_audit_without_the_feature_type_pending_per_repo_unless_featured_today():
    plain = {"notes/graph/schema.yaml": "node_types: [WorkItem]\n", "README.md": README, "src/lab/__init__.py": "",
             "src/lab/core.py": "def run():\n    pass\n", "tests/test_core.py": "x\n"}
    res = _measure({"lab": plain})
    lab = res["repos"][0]
    assert {"check": "features.md", "owner": audit.NO_FEATURES} in lab["not_measured"]
    assert not any(c.startswith("feature") for c, _ in _found(res))
    assert audit.milestone([{**res, "counts": {"P0": 0, "P1": 0, "P2": 0}}], {"weeks": [{}], "falling": 4})[
        "pending"] >= ["feature.links", "features.md"]
    root = Path("/m/lab")   # a past week of a project that has the type today: measured, nothing linked yet
    p = audit.projects.Project("demo", root, [root / "notes" / "graph"])
    from test_inventory import mem
    res = audit.measure(p, [audit.projects.Repo("lab", root)], {"lab": mem(plain, "lab")}, featured=True)
    assert {u for c, u in _found(res) if c.startswith("feature")} == {"FEATURES.md", "src/lab/core.py"}


def test_check_holds_a_public_clone_to_the_render_its_writer_writes(fstore, public_clone, monkeypatch):
    """brain check's staleness of the root's FEATURES.md, in a clone of a public repo: the public render the writer
    writes there is fresh (it was reported stale on every public repo, the private render being the one compared);
    the full render is accepted too unless features.public_strict; a changed row is stale."""
    import argparse

    from brain.commands import _common
    from brain.commands._stores import _features_stale
    _seed_split(fstore)
    monkeypatch.setattr(_common, "_root_repo", lambda args, root: "sib")
    m = features.load_store(fstore, "sib")
    label = fstore.as_posix()
    view = public_clone / features.VIEW
    args = argparse.Namespace()
    view.write_text(features.render(m, "sib", label, public=True), encoding="utf-8")
    assert _features_stale(args, public_clone, fstore) is False
    view.write_text(features.render(m, "sib", label), encoding="utf-8")
    assert _features_stale(args, public_clone, fstore) is False                  # the full render, accepted
    conf = public_clone.parent / "ada-brain" / "config.json"
    conf.write_text(json.dumps({**PUBLIC_CFG, "features": {"public_strict": True}}), encoding="utf-8")
    assert _features_stale(args, public_clone, fstore) is True                   # unless the owner is strict
    view.write_text(features.render(m, "sib", label, public=True).replace("partial", "have", 1), encoding="utf-8")
    assert _features_stale(args, public_clone, fstore) is True


def test_a_refused_line_names_the_file_it_is_in(monkeypatch):
    monkeypatch.setattr(features.public, "rules", lambda cfg: None)
    monkeypatch.setattr(features.public, "scan_lines", lambda view, lines, rules: [
        features.public.Finding(view, n, "denied", "a term") for n, line in lines if "acme" in line])
    assert features.denied_lines("a\nacme", {}, "README.md") == ["README.md:2: denied: a term"]
    assert features.denied_lines("a\nacme", {}) == ["FEATURES.md:2: denied: a term"]

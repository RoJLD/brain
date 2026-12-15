"""wi-brain-merge-stale-main-3: brain merge-check follows what a branch moved and what a log keeps as fragments.

A store split into one file per node (nodes/work.yaml -> nodes/<id>.yaml) read, file by file, as main's nodes lost (a
false positive on every PR that bridges the split), while a field main changed on a node the branch moved was never
compared: the resolution could drop it unseen. A journal or decision log kept as fragments (notes/journal/ beside
notes/journal.md, one file an entry) was not watched at all: a dropped entry passed."""

import pytest

from brain import graph, graphsplit, mergecheck, projects

from conftest import run_git

A = '- {id: wi-a, type: WorkItem, status: todo, title: "A"}\n'
A_MAIN = '- {id: wi-a, type: WorkItem, status: todo, title: "A", props: {priority: P1}}\n'
C = '- {id: wi-c, type: WorkItem, status: todo, title: "C"}\n'
D = '- {id: wi-d, type: WorkItem, status: todo, title: "D"}\n'
EDGE_AD = "- {from: wi-a, to: wi-d, type: depends_on}\n"
EDGE_CA = "- {from: wi-c, to: wi-a, type: depends_on}\n"
G = "notes/graph"
WORK, WORK_E = f"{G}/nodes/work.yaml", f"{G}/edges/work.yaml"
JOURN = "notes/journal.md"
FRAG = "notes/journal/journal-2026-11-02-main.md"
FRAG_TEXT = "---\nformat: 1\nkind: journal\nat: 2026-11-02\n---\n\n## 2026-11-02 — Main\n\n- main's entry\n"


def _node(nid):
    return f"{G}/nodes/{nid}.yaml"


def _edge(nid):
    return f"{G}/edges/{nid}.yaml"


@pytest.fixture
def repo(make_repo):
    """main: wi-a and wi-d in nodes/work.yaml, their edge, a journal and its fragments folder; the branch splits the
    store into one file per node; main then adds wi-c and its edge, a priority on wi-a, and a journal fragment."""
    r = make_repo("brain", {f"{G}/schema.yaml": "node_types: [WorkItem]\n", WORK: A + D, WORK_E: EDGE_AD,
                            JOURN: "# Journal\n", "notes/journal/README.md": "The journal's fragments.\n"})
    run_git(r, "checkout", "-q", "-b", "split")
    run_git(r, "rm", "-q", WORK, WORK_E)
    make_repo.commit(r, {_node("wi-a"): A, _node("wi-d"): D, _edge("wi-a"): EDGE_AD}, msg="split")
    run_git(r, "checkout", "-q", "main")
    make_repo.commit(r, {WORK: A_MAIN + D + C, WORK_E: EDGE_AD + EDGE_CA, FRAG: FRAG_TEXT}, msg="main")
    run_git(r, "checkout", "-q", "split")
    return r


def _project(r):
    return projects.Project(name="demo", root=r, stores=[r / "notes" / "graph"], journals=[r / JOURN])


def _check(r, **kw):
    return mergecheck.check(r, _project(r), "main", fetch=False, **kw)


GOOD = {_node("wi-a"): A_MAIN, _node("wi-c"): C, _node("wi-d"): D, _edge("wi-a"): EDGE_AD, _edge("wi-c"): EDGE_CA,
        FRAG: FRAG_TEXT}


def _resolve(repo, make_repo, files, drop=()):
    """A merge of main whose result is the split layout: main's work.yaml files removed, ``files`` written, the
    paths of ``drop`` removed."""
    run_git(repo, "merge", "-q", "--no-commit", "-s", "ours", "main")
    gone = [p for p in drop if (repo / p).exists()]
    if gone:
        run_git(repo, "rm", "-q", *gone)
    make_repo.commit(repo, files, msg="resolution")


def test_the_fragments_folder_of_a_log_is_watched(repo):
    files = mergecheck.watched(repo, _project(repo), revs=("main",))
    assert files[FRAG] == "append" and files["notes/journal/README.md"] == "append" and files[JOURN] == "append"


def test_a_split_resolution_that_keeps_main_s_work_passes(repo, make_repo):
    _resolve(repo, make_repo, GOOD)
    r = _check(repo)
    assert not mergecheck.failed(r), r   # on main's code: wi-c and main's edge read as lost from work.yaml


def test_main_s_field_on_a_node_the_branch_moved_is_compared(repo, make_repo):
    _resolve(repo, make_repo, {**GOOD, _node("wi-a"): A})   # the branch's wi-a: main's priority dropped
    r = _check(repo)
    assert r["lost_ids"] == []
    assert [(x["path"], x["text"]) for x in r["lost"]] == [
        (WORK, f"wi-a props.priority: P1 (moved to {_node('wi-a')})")]   # on main's code: never compared


def test_a_node_the_branch_moved_and_the_resolution_dropped_is_lost(repo, make_repo):
    files = {k: v for k, v in GOOD.items() if k != _node("wi-d")}
    _resolve(repo, make_repo, files, drop=[_node("wi-d")])
    assert _check(repo)["lost_ids"] == [{"path": WORK, "id": "wi-d"}]   # main's code: read as removed on purpose


def test_a_dropped_journal_fragment_is_lost(repo, make_repo):
    files = {k: v for k, v in GOOD.items() if k != FRAG}
    _resolve(repo, make_repo, files)
    r = _check(repo)
    assert {x["path"] for x in r["lost"]} == {FRAG} and "- main's entry" in [x["text"] for x in r["lost"]]


def test_a_moved_edge_line_is_not_lost_but_a_dropped_one_is(repo, make_repo):
    _resolve(repo, make_repo, {**GOOD, _edge("wi-c"): ""})
    assert [(x["path"], x["text"]) for x in _check(repo)["lost"]] == [(WORK_E, EDGE_CA.strip())]


def test_an_uncommitted_split_resolution_is_read_with_worktree(repo):
    run_git(repo, "merge", "-q", "--no-commit", "-s", "ours", "main")
    for path, text in {**GOOD, _node("wi-a"): A}.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text, encoding="utf-8")
    r = _check(repo, worktree=True)
    assert r["lost_ids"] == [] and [x["text"] for x in r["lost"]] == [
        f"wi-a props.priority: P1 (moved to {_node('wi-a')})"]


def test_main_s_own_split_against_a_branch_on_the_old_layout(make_repo):
    """The other way round: main split the store, the branch still writes work.yaml; a resolution that kept the
    branch's work.yaml with main's nodes in it lost nothing; one that dropped a node main changed is caught."""
    r = make_repo("brain", {f"{G}/schema.yaml": "node_types: [WorkItem]\n", WORK: A + D, JOURN: "# Journal\n"})
    run_git(r, "checkout", "-q", "-b", "old")
    make_repo.commit(r, {WORK: A + D + C}, msg="the branch adds wi-c")
    run_git(r, "checkout", "-q", "main")
    run_git(r, "rm", "-q", WORK)
    make_repo.commit(r, {_node("wi-a"): A_MAIN, _node("wi-d"): D}, msg="main splits, wi-a gets a priority")
    run_git(r, "checkout", "-q", "old")
    run_git(r, "merge", "-q", "--no-commit", "-s", "ours", "main")
    make_repo.commit(r, {WORK: A_MAIN + D + C}, msg="kept the old layout with main's change")
    assert not mergecheck.failed(_check(r))
    make_repo.commit(r, {WORK: A + D + C}, msg="main's priority dropped")
    assert [x["text"] for x in _check(r)["lost"]] == [f"wi-a props.priority: P1 (moved to {WORK})"]


# --- the review of the PR: each of these was wrong in its first version ---

def _main_splits(make_repo, files, main):
    """The branch ``old`` on the old layout, main split (its files ``main``); the merge of main left uncommitted."""
    r = make_repo("brain", {f"{G}/schema.yaml": "node_types: [WorkItem]\n", WORK: A + D, WORK_E: EDGE_AD,
                            JOURN: "# Journal\n"})
    run_git(r, "checkout", "-q", "-b", "old")
    make_repo.commit(r, files, msg="the branch")
    run_git(r, "checkout", "-q", "main")
    make_repo.commit(r, {WORK: None, WORK_E: None, **main}, msg="main splits")
    run_git(r, "checkout", "-q", "old")
    run_git(r, "merge", "-q", "--no-commit", "-s", "ours", "main")
    return r


SPLIT = {_node("wi-a"): A, _node("wi-d"): D, _edge("wi-a"): EDGE_AD}


def test_the_branch_s_own_change_passes_when_main_split(make_repo):
    doing = A.replace("todo", "doing")
    r = _main_splits(make_repo, {WORK: doing + D}, SPLIT)
    make_repo.commit(r, {WORK: None, WORK_E: None, **SPLIT, _node("wi-a"): doing}, msg="resolution")
    assert not mergecheck.failed(_check(r)), _check(r)


def test_the_branch_s_own_removal_passes_when_main_split(make_repo):
    r = _main_splits(make_repo, {WORK: A, WORK_E: ""}, SPLIT)
    make_repo.commit(r, {WORK: None, WORK_E: None, _node("wi-a"): A}, msg="resolution")
    assert not mergecheck.failed(_check(r)), _check(r)


def test_main_s_change_made_while_it_split_is_still_lost(make_repo):
    r = _main_splits(make_repo, {WORK: A.replace("todo", "doing") + D},
                     {**SPLIT, _node("wi-a"): A_MAIN, _node("wi-c"): C, _edge("wi-c"): EDGE_CA})
    make_repo.commit(r, {WORK: None, WORK_E: None, **SPLIT, _node("wi-a"): A.replace("todo", "doing")}, msg="bad")
    got = _check(r)
    assert got["lost_ids"] == [{"path": _node("wi-c"), "id": "wi-c"}]
    assert {x["text"] for x in got["lost"]} == {"wi-a props.priority: P1", EDGE_CA.strip()}


BLOCK = "- from: {}\n  to: {}\n  type: depends_on\n"


@pytest.mark.parametrize("lost, others", [
    (BLOCK.format("wi-a", "wi-c"), BLOCK.format("wi-a", "wi-d") + BLOCK.format("wi-d", "wi-c")),
    ("- {from: wi-a, to: wi-c, type: depends_on,\n   props: {k: v}}\n",
     "- {from: wi-a, to: wi-c, type: depends_on,\n   props: {k: other}}\n- {from: wi-d, to: wi-c, type: x,\n"
     "   props: {k: v}}\n")])
def test_an_edge_over_several_lines_is_not_found_in_the_lines_of_others(make_repo, lost, others):
    r = make_repo("brain", {f"{G}/schema.yaml": "node_types: [WorkItem]\n", WORK: A + D + C, WORK_E: EDGE_AD,
                            f"{G}/edges/other.yaml": others})
    run_git(r, "checkout", "-q", "-b", "feat")
    make_repo.commit(r, {"x.md": "x\n"}, msg="the branch")
    run_git(r, "checkout", "-q", "main")
    make_repo.commit(r, {WORK_E: EDGE_AD + lost}, msg="main adds an edge")
    run_git(r, "checkout", "-q", "feat")
    run_git(r, "merge", "-q", "-s", "ours", "-m", "drops it", "main")
    assert [x["path"] for x in _check(r)["lost"]] == [WORK_E]
    make_repo.commit(r, {f"{G}/edges/wi-a.yaml": "- {type: depends_on, to: wi-c, from: wi-a"
                                                 + (", props: {k: v}}" if "props" in lost else "}") + "\n"}, msg="moved")
    assert not mergecheck.failed(_check(r))   # the same edge, written otherwise, in another file


def test_what_the_engine_s_own_writers_add_and_split_is_not_lost(store, make_repo, tmp_path):
    """graph.add_item writes a blank line and a note above an edge, and brain graph split moves them all: the case the
    item was filed for, with no file written by hand."""
    r = store.parents[1]
    run_git(tmp_path, "init", "-q", "-b", "main", str(r))
    make_repo.commit(r, {}, msg="init")
    project = projects.Project(name="demo", root=r, stores=[store], journals=[])
    run_git(r, "checkout", "-q", "-b", "split")
    graphsplit.write(graphsplit.plan(store))
    make_repo.commit(r, {}, msg="split")
    run_git(r, "checkout", "-q", "main")
    graph.add_item(store, "wi-new", "New on main", after=["wi-one"])
    make_repo.commit(r, {}, msg="main adds an item and its edge")
    run_git(r, "checkout", "-q", "split")
    run_git(r, "merge", "-q", "--no-commit", "-s", "ours", "main")
    run_git(r, "checkout", "-q", "main", "--", "notes/graph")
    run_git(r, "rm", "-q", "-f", "--ignore-unmatch", "notes/graph/nodes/wi-one.yaml", "notes/graph/nodes/wi-two.yaml")
    graphsplit.write(graphsplit.plan(store))
    make_repo.commit(r, {}, msg="split again")
    got = mergecheck.check(r, project, "main", fetch=False)
    assert got["files"] and not mergecheck.failed(got), got


def test_many_fragments_cost_one_read(repo, make_repo, monkeypatch):
    """Each fragment main added cost three git processes: sixty ran the push guard past its deadline."""
    run_git(repo, "checkout", "-q", "main")
    make_repo.commit(repo, {f"notes/journal/journal-2026-11-{n:02d}-x.md": FRAG_TEXT for n in range(3, 29)}, msg="many")
    run_git(repo, "checkout", "-q", "split")
    run_git(repo, "merge", "-q", "--no-commit", "-s", "ours", "main")
    run_git(repo, "checkout", "-q", "main", "--", "notes/journal")
    make_repo.commit(repo, {k: v for k, v in GOOD.items() if k != FRAG}, msg="resolution")
    calls = []
    for name in ("git", "_run_git"):
        real = getattr(mergecheck, name)
        monkeypatch.setattr(mergecheck, name, lambda *a, _real=real, **kw: calls.append(a[1:]) or _real(*a, **kw))
    assert not mergecheck.failed(_check(repo)) and len(calls) <= 25, calls

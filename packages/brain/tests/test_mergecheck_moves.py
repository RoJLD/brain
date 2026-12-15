"""wi-brain-merge-stale-main-3: brain merge-check follows what a branch moved and what a log keeps as fragments.

A store split into one file per node (nodes/work.yaml -> nodes/<id>.yaml) read, file by file, as main's nodes lost (a
false positive on every PR that bridges the split), while a field main changed on a node the branch moved was never
compared: the resolution could drop it unseen. A journal or decision log kept as fragments (notes/journal/ beside
notes/journal.md, one file an entry) was not watched at all: a dropped entry passed."""

import json
import random
import re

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


# --- the review's second round ---

def test_an_edge_main_only_moved_is_lost_when_the_resolution_drops_it(make_repo):
    r = _main_splits(make_repo, {"x.md": "x\n"}, SPLIT)   # the branch touched no edge
    make_repo.commit(r, {WORK: None, WORK_E: None, _node("wi-a"): A, _node("wi-d"): D}, msg="the edge file dropped")
    assert [(x["path"], x["text"]) for x in _check(r)["lost"]] == [(_edge("wi-a"), EDGE_AD.strip())]


@pytest.mark.parametrize("before, after", [("", EDGE_CA.strip() + "  # why main added it\n"),
                                           (EDGE_CA, EDGE_CA.strip() + "  # why\n")])
def test_a_comment_on_an_edge_s_line_is_not_dropped_unseen(make_repo, before, after):
    r = make_repo("brain", {f"{G}/schema.yaml": "node_types: [WorkItem]\n", WORK: A + C, WORK_E: EDGE_AD + before})
    run_git(r, "checkout", "-q", "-b", "feat")
    make_repo.commit(r, {"x.md": "x\n"}, msg="the branch")
    run_git(r, "checkout", "-q", "main")
    make_repo.commit(r, {WORK_E: EDGE_AD + after}, msg="main")
    run_git(r, "checkout", "-q", "feat")
    run_git(r, "merge", "-q", "--no-commit", "-s", "ours", "main")
    make_repo.commit(r, {WORK_E: EDGE_AD + EDGE_CA}, msg="the comment dropped")
    assert [x["text"] for x in _check(r)["lost"]] == [after.strip().replace("  #", " #")]


def _noted(nid, note):
    return f"- id: {nid}\n  type: WorkItem\n  status: todo\n  note: |\n    {note}\n"


@pytest.mark.parametrize("flow", [False, True])
def test_a_moved_node_keeps_its_block_scalar_whatever_follows_it(make_repo, flow):
    """The last item of a file has no line after it, one in the middle a blank line: the same value, not a loss. And a
    node file that is a flow list takes the moved nodes too."""
    one, two, new = (_noted("wi-a", "a"), _noted("wi-d", "d"), _noted("wi-a", "main's"))
    old = '[{id: wi-a, s: 1}, {id: wi-d, s: 1}]\n' if flow else one + "\n" + two
    main = '[{id: wi-a, s: 2}, {id: wi-d, s: 1}]\n' if flow else new + "\n" + two + "\n" + _noted("wi-c", "c")
    r = make_repo("brain", {f"{G}/schema.yaml": "node_types: [WorkItem]\n", WORK: old})
    run_git(r, "checkout", "-q", "-b", "split")
    make_repo.commit(r, {WORK: '[{id: wi-d, s: 1}]\n' if flow else two, _node("wi-a"): "- {id: wi-a, s: 1}\n" if flow else one},
                     msg="split")
    run_git(r, "checkout", "-q", "main")
    make_repo.commit(r, {WORK: main}, msg="main")
    run_git(r, "checkout", "-q", "split")
    run_git(r, "merge", "-q", "--no-commit", "-s", "ours", "main")
    make_repo.commit(r, {_node("wi-a"): "- {id: wi-a, s: 2}\n" if flow else new,
                         **({} if flow else {_node("wi-c"): _noted("wi-c", "c")})}, msg="kept")
    assert not mergecheck.failed(_check(r)), _check(r)


@pytest.mark.parametrize("kept, lost", [("- {from: wi-a, to: wi-d, type: depends_on, props: {w: mine}}\n", False),
                                        ("", True)])
def test_an_edge_main_moved_and_the_branch_changed(make_repo, kept, lost):
    """Round 3: the branch's version of an edge main only moved was read as the branch's removal of it, so a resolution
    that dropped both passed; keeping the branch's version is right."""
    mine = "- {from: wi-a, to: wi-d, type: depends_on, props: {w: mine}}\n"
    r = _main_splits(make_repo, {WORK_E: mine}, SPLIT)
    make_repo.commit(r, {WORK: None, WORK_E: None, _node("wi-a"): A, _node("wi-d"): D, _edge("wi-a"): kept}, msg="done")
    assert [x["text"] for x in _check(r)["lost"]] == ([EDGE_AD.strip()] if lost else [])


# --- any layout, any style, against a model of what is lost ---

IDS = [f"wi-{n}" for n in range(7)]


def _mutated(rng, nodes, edges, new):
    """A side's work on the store: fields and edges' props changed, a node removed with its edges, edges removed, a node
    and edges added."""
    nodes = {nid: dict(f) for nid, f in nodes.items()}
    for nid in rng.sample(sorted(nodes), 3):
        nodes[nid][rng.choice(["status", "title", "k"])] = f"{new}{rng.randrange(9)}"
    if rng.random() < 0.6:
        nodes.pop(rng.choice(sorted(nodes)))
    nodes[new] = {"status": "todo", "title": new, "k": "0"}
    edges = {e: w if rng.random() < 0.7 else new for e, w in edges.items() if set(e) <= set(nodes) and rng.random() < 0.9}
    return nodes, {**edges, **{(new, rng.choice(sorted(nodes))): "0" for _ in range(2)}}


def _written(rng, nodes, edges):
    """(the store's files, where each node and edge is): in the shared file or its own one, in the flow or the block
    style."""
    files, where = {}, {}

    def put(kind, owner, what, flow, block):
        path = f"{G}/{kind}/{rng.choice(['work', owner])}.yaml"
        where[what] = path
        files.setdefault(path, []).append(rng.choice([flow, block]) + rng.choice(["", "\n"]))
    for nid, f in rng.sample(sorted(nodes.items()), len(nodes)):
        put("nodes", nid, nid, f"- {{id: {nid}, status: {f['status']}, title: {f['title']}, props: {{k: {json.dumps(f['k'])}}}}}\n",
            f"- id: {nid}\n  status: {f['status']}\n  title: {f['title']}\n  props:\n    k: {json.dumps(f['k'])}\n")
    for (a, b), w in rng.sample(sorted(edges.items()), len(edges)):
        put("edges", a, (a, b), f"- {{from: {a}, to: {b}, type: depends_on, props: {{w: {w}}}}}\n",
            f"- from: {a}\n  to: {b}\n  type: depends_on\n  props:\n    w: {w}\n")
    return {p: "".join(items) for p, items in files.items()}, where


def _merged(rng, mb, main, ours, drop):
    """The right merge of two sides, the branch's value kept on a field both changed, main's on an edge; with ``drop``,
    some of main's work left out of it, or the branch's version of an edge kept."""
    nodes = {}
    for nid in sorted(set(main[0]) | set(ours[0])):
        if nid in mb[0] and not (nid in main[0] and nid in ours[0]):
            continue   # a side removed it
        m, o, b = main[0].get(nid), ours[0].get(nid), mb[0].get(nid, {})
        nodes[nid] = dict(o or m) if not (m and o) else {k: o[k] if o[k] != b.get(k) else m[k] for k in o}
        if drop and m and rng.random() < 0.3:
            nodes[nid] = dict(o) if o else nodes[nid]
            if not o or rng.random() < 0.5:
                del nodes[nid]
    edges = {e: w for e, w in ours[1].items() if e in main[1] or e not in mb[1]}
    edges.update({e: w for e, w in main[1].items() if w != mb[1].get(e) and (not drop or rng.random() < 0.6)})
    return nodes, {e: w for e, w in edges.items() if not drop or rng.random() < 0.5}


def _model(mb, main, ours, result, moved):
    """(what merge-check must say, what it may say): ids, fields and edges of main's that the result lacks, less the
    branch's own removals; « must »: those main added, changed or ``moved`` to another file (what main left as it was is
    not read)."""
    may, must = set(), set()
    for nid, fields in main[0].items():
        if nid not in result[0]:
            if nid not in mb[0] or nid in ours[0]:
                may.add(nid)
                must |= {nid} if fields != mb[0].get(nid) or nid in moved else set()
            continue
        lost = {(nid, k) for k, v in fields.items() if v != mb[0].get(nid, {}).get(k) and v != result[0][nid][k]}
        may |= lost
        must |= lost
    for e, w in main[1].items():
        if result[1].get(e) != w and w != mb[1].get(e):   # main brought it, or changed it
            may.add(e)
            must.add(e)
        elif e not in result[1] and e in ours[1]:
            may.add(e)
            must |= {e} if e in moved else set()
    return must, may


@pytest.mark.parametrize("seed", range(24))
def test_what_is_lost_is_said_whatever_the_layout(make_repo, seed):
    rng = random.Random(seed)
    nodes = {nid: {"status": "todo", "title": nid, "k": "0"} for nid in IDS}
    mb = (nodes, {tuple(rng.sample(IDS, 2)): "0" for _ in range(8)})
    main, ours = _mutated(rng, *mb, "wi-main"), _mutated(rng, *mb, "wi-ours")
    result = _merged(rng, mb, main, ours, drop=seed % 3 != 0)
    sides, where = zip(*(_written(rng, *side) for side in (mb, ours, main, result)))
    moved = {what for what, path in where[2].items() if where[0].get(what, path) != path}
    r = make_repo("brain", {f"{G}/schema.yaml": "node_types: [WorkItem]\n", **sides[0]})

    def become(files, msg):
        have = {p.relative_to(r).as_posix() for d in ("nodes", "edges") for p in (r / G / d).glob("*.yaml")}
        make_repo.commit(r, {**{p: None for p in have - set(files)}, **files}, msg=msg)

    run_git(r, "checkout", "-q", "-b", "feat")
    become(sides[1], "ours")
    run_git(r, "checkout", "-q", "main")
    become(sides[2], "main's")
    run_git(r, "checkout", "-q", "feat")
    run_git(r, "merge", "-q", "--no-commit", "-s", "ours", "main")
    become(sides[3], "merge")
    got = _check(r)
    said = {x["id"] for x in got["lost_ids"]}
    for x in got["lost"]:
        if "/edges/" in x["path"]:
            said.add(re.search(r"from: ([\w-]+),? to: ([\w-]+)", x["text"]).groups())
        else:
            nid, field = x["text"].split(":", 1)[0].split(" ")
            said.add((nid, field.removeprefix("props.")))
    must, may = _model(mb, main, ours, result, moved)
    assert must <= said <= may, (sorted(map(str, must - said)), sorted(map(str, said - may)))
    if seed % 3 == 0:   # the right merge: only a field both sides changed is said, never refused at the push
        assert mergecheck._lost(got) == []

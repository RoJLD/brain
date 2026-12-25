"""wi-brain-merge-stale-main: brain merge-check, after a merge of main into a branch, finds what the resolution lost
(brain.mergecheck), the three sides compared: main, the branch before the merge and their merge base."""

import json

import pytest

from brain import cli, mergecheck, projects

from conftest import run_git

A = '- {id: wi-a, type: WorkItem, status: todo, title: "A"}\n'
D = '- {id: wi-d, type: WorkItem, status: todo, title: "D"}\n'
C = '- {id: wi-c, type: WorkItem, status: todo, title: "C"}\n'
B = '- {id: wi-b, type: WorkItem, status: todo, title: "B"}\n'
A_CLOSED = '- {id: wi-a, type: WorkItem, status: done, title: "A", props: {pr: "brain #2"}}\n'
A_MAIN = '- {id: wi-a, type: WorkItem, status: todo, title: "A", props: {priority: P1}}\n'
A_BOTH = '- {id: wi-a, type: WorkItem, status: done, title: "A", props: {pr: "brain #2", priority: P1}}\n'
EDGES = "# 2026-11-01: wi-a (brain item add)\n- {from: wi-a, to: wi-d, type: depends_on}\n"
JOURNAL = "# Journal\n\n## 2026-11-01 — Start\n\n- one\n"
NODES, EDGE_F, JOURN, LOG = ("notes/graph/nodes/work.yaml", "notes/graph/edges/work.yaml", "notes/journal.md",
                             "CHANGELOG.md")


@pytest.fixture
def repo(make_repo):
    """main: wi-a and wi-d; the branch closes wi-a, removes wi-d and its edge, adds wi-b and a journal line; main then
    adds wi-c, a priority on wi-a, a journal line, a CHANGELOG entry and a new edge file."""
    r = make_repo("brain", {"notes/graph/schema.yaml": "node_types: [WorkItem]\n", NODES: A + D, EDGE_F: EDGES,
                            JOURN: JOURNAL, "notes/graph/nodes/_generated_x.yaml": "[]\n", LOG: "# Changelog\n"})
    run_git(r, "checkout", "-q", "-b", "feat")
    make_repo.commit(r, {NODES: A_CLOSED + B, EDGE_F: "", JOURN: JOURNAL + "- two (the branch)\n"}, msg="branch work")
    run_git(r, "checkout", "-q", "main")
    make_repo.commit(r, {NODES: A_MAIN + D + C, JOURN: JOURNAL + "- three (main)\n", LOG: "# Changelog\n\n- main's\n",
                         "notes/graph/edges/new.yaml": "- {from: wi-c, to: wi-a, type: depends_on}\n"}, msg="main")
    run_git(r, "checkout", "-q", "feat")
    return r


def _project(r):
    return projects.Project(name="demo", root=r, stores=[r / "notes" / "graph"], journals=[r / JOURN])


def _check(r, **kw):
    return mergecheck.check(r, _project(r), "main", fetch=False, **kw)


def found(r):
    """Whether the check found anything at all: behind, lost, or changed by both (a clean resolution: nothing)."""
    return r["behind"] or bool(r["lost"]) or bool(r["lost_ids"])


def _resolve(repo, make_repo, files, msg="resolution"):
    """A merge of main with exactly ``files`` as its result (the rest as the branch has it)."""
    run_git(repo, "merge", "-q", "--no-commit", "-s", "ours", "main")
    make_repo.commit(repo, files, msg=msg)


GOOD = {NODES: A_BOTH + C + B, JOURN: JOURNAL + "- three (main)\n- two (the branch)\n", LOG: "# Changelog\n\n- main's\n",
        "notes/graph/edges/new.yaml": "- {from: wi-c, to: wi-a, type: depends_on}\n"}


def test_watched_files_skip_the_generated_views_and_read_the_base(repo):
    files = mergecheck.watched(repo, _project(repo), revs=("main",))
    assert files == {NODES: "nodes", EDGE_F: "append", "notes/graph/edges/new.yaml": "append", JOURN: "append",
                     LOG: "append"}


def test_a_branch_without_the_base_is_behind(repo):
    r = _check(repo)
    assert r["behind"] and found(r)
    assert "behind: main is not merged" in "\n".join(mergecheck.render(r))


def test_a_resolution_that_drops_main_s_work_is_caught(repo):
    run_git(repo, "merge", "-q", "-s", "ours", "-m", "bad resolution", "main")   # keeps the branch's side whole
    r = _check(repo)
    assert not r["behind"] and found(r)
    assert r["lost_ids"] == [{"path": NODES, "id": "wi-c"}]          # wi-d: the branch removed it on purpose
    lost = {(x["path"], x["text"]) for x in r["lost"]}
    assert lost == {(JOURN, "- three (main)"), (LOG, ""), (LOG, "- main's"), (NODES, "wi-a props.priority: P1"),
                    ("notes/graph/edges/new.yaml", "- {from: wi-c, to: wi-a, type: depends_on}")}
    text = "\n".join(mergecheck.render(r))
    assert "lost id  notes/graph/nodes/work.yaml: wi-c" in text and "lost     CHANGELOG.md:3: - main's" in text


def test_a_good_resolution_passes_whatever_the_order(repo, make_repo):
    _resolve(repo, make_repo, {**GOOD, JOURN: JOURNAL + "- two (the branch)\n- three (main)\n",  # the driver's order
                               LOG: "# Changelog\n\n- main's\n"})
    r = _check(repo)
    assert not found(r), r
    assert mergecheck.render(r)[-1] == "ok: nothing main brought since the merge base is lost"


def test_main_s_change_to_an_existing_node_dropped_is_lost(repo, make_repo):
    _resolve(repo, make_repo, {**GOOD, NODES: A_CLOSED + C + B})     # wi-a without main's priority
    assert [x["text"] for x in _check(repo)["lost"]] == ["wi-a props.priority: P1"]


# --- a field both sides changed (wi-brain-merge-check-both-changed) ---

A_DOING = '- {id: wi-a, type: WorkItem, status: doing, title: "A", props: {priority: P1}}\n'   # main's, both fields


@pytest.fixture
def both(repo, make_repo):
    """main also sets the status of wi-a, which the branch closed: the resolution has to choose."""
    run_git(repo, "checkout", "-q", "main")
    make_repo.commit(repo, {NODES: A_DOING + D + C}, msg="main starts wi-a")
    run_git(repo, "checkout", "-q", "feat")
    return repo


def test_a_field_both_sides_changed_is_a_group_of_its_own_and_fails_nothing(both, make_repo, capsys, monkeypatch):
    _resolve(both, make_repo, GOOD)   # the branch's « done » kept, main's priority too: a right resolution
    r = _check(both)
    assert [x["text"] for x in mergecheck.both_changed(r)] == ["wi-a status: doing"]
    assert mergecheck.only_lost(r) == [] and not mergecheck.loses(r)
    assert found(r)
    lines = mergecheck.render(r)
    assert lines[0].endswith(": 0 of main's line(s) or node change(s) lost, 0 node id(s) lost; 1 field(s) both sides "
                             "changed")
    assert "check it by eye" in lines[1] and lines[2] == f"  both     {NODES}: wi-a status: doing"
    assert lines[-1].startswith("ok: nothing main brought") and lines[-1].endswith("to check by eye (wi-a status)")
    monkeypatch.chdir(both)
    monkeypatch.setattr(mergecheck, "check", lambda *a, **k: r)
    assert cli.main(["merge-check", "--base", "main", "--no-fetch"]) == 0
    assert "  both     " in capsys.readouterr().out
    assert cli.main(["merge-check", "--base", "main", "--no-fetch", "--json"]) == 0
    assert [x["both"] for x in json.loads(capsys.readouterr().out)["lost"]] == [True]   # marked, its place kept


def test_a_field_main_alone_changed_beside_one_both_changed_still_fails(both, make_repo, capsys, monkeypatch):
    _resolve(both, make_repo, {**GOOD, NODES: A_CLOSED + C + B})     # wi-a without main's priority
    r = _check(both)
    assert [x["text"] for x in mergecheck.only_lost(r)] == ["wi-a props.priority: P1"]
    assert [x["text"] for x in mergecheck.both_changed(r)] == ["wi-a status: doing"]
    assert mergecheck.loses(r) and found(r)
    text = "\n".join(mergecheck.render(r))
    assert f"  lost     {NODES}: wi-a props.priority: P1" in text and f"  both     {NODES}: wi-a status: doing" in text
    assert "put each lost line or value back" in text and "ok:" not in text
    assert text.index("  both     ") < text.index("  lost     ")   # brain ship keeps the last lines: the loss
    monkeypatch.setattr(mergecheck, "check", lambda *a, **k: r)
    monkeypatch.chdir(both)
    assert cli.main(["merge-check", "--base", "main", "--no-fetch"]) == 1


def test_a_field_both_changed_that_the_branch_cleared_later_blocks_nothing(repo, make_repo):
    """Main and the branch each write a question on wi-a, the merge keeps main's, then the branch clears the answered
    question: its own choice, said and never refused (no later commit could lift the refusal)."""
    asked = '- {id: wi-a, type: WorkItem, status: todo, title: "A", props: {priority: P1, open: "%s"}}\n'
    run_git(repo, "checkout", "-q", "-b", "asks", "main")
    make_repo.commit(repo, {NODES: asked % "q1" + D + C}, msg="the branch asks")
    run_git(repo, "checkout", "-q", "main")
    make_repo.commit(repo, {NODES: asked % "q2" + D + C}, msg="main asks too")
    run_git(repo, "checkout", "-q", "asks")
    _resolve(repo, make_repo, {NODES: asked % "q2" + D + C})
    assert _check(repo)["lost"] == []
    make_repo.commit(repo, {NODES: A_MAIN + D + C}, msg="answered: cleared")
    r = _check(repo)
    assert not mergecheck.loses(r) and mergecheck.by_eye(r).endswith("to check by eye (wi-a props.open)")


def _three(repo, make_repo, was, branch, mains, kept):
    """wi-e's fields at the fork, on the branch, on main and in the resolution: the check of that resolution."""
    row = '- {id: wi-e, type: WorkItem, title: "E"%s}\n'
    texts = [t if t is None or t.startswith("-") else A_MAIN + D + C + row % (f", {t}" if t else "")
             for t in (was, branch, mains, kept)]
    texts = [A_MAIN + D + C if t is None else t for t in texts]   # None: the side has no such node
    run_git(repo, "checkout", "-q", "main")
    make_repo.commit(repo, {NODES: texts[0]}, msg="the fork")
    run_git(repo, "checkout", "-q", "-b", "side", "main")
    make_repo.commit(repo, {NODES: texts[1]}, msg="the branch")
    run_git(repo, "checkout", "-q", "main")
    make_repo.commit(repo, {NODES: texts[2]}, msg="main")
    run_git(repo, "checkout", "-q", "side")
    _resolve(repo, make_repo, {NODES: texts[3]})
    return _check(repo)


@pytest.mark.parametrize("was, branch, mains, kept, lost", [
    # main's question, dropped with the branch's list kept whole (what the merge driver writes alone)
    ("props: {open: [q0]}", "props: {open: [q0, ours]}", "props: {open: [q0, mains]}", "props: {open: [q0, ours]}",
     "wi-e props.open: mains"),
    ("", "props: {open: [ours]}", "props: {open: [mains]}", "props: {open: [ours]}", "wi-e props.open: mains"),
    ("props: {cost: {est: 1}}", "props: {cost: {est: 1, real: 2}}", "props: {cost: {est: 1, main_est: 3}}",
     "props: {cost: {est: 1, real: 2}}", "wi-e props.cost: main_est: 3"),
    ("props: {cost: {est: 1, by: {a: 1}}}", "props: {cost: {est: 2, by: {a: 1, b: [x]}}}",
     "props: {cost: {est: 1, by: {a: 5, b: [y]}}}", "props: {cost: {est: 2, by: {a: 1, b: [x]}}}",
     "wi-e props.cost: by: a: 5; by: b: y"),
    # the branch cleared the field, or both sides added it, or the result dropped it whole
    ("props: {open: [q0]}", "", "props: {open: [q0, mains]}", "", "wi-e props.open: mains"),
    ("props: {cost: {est: 1}}", "", "props: {cost: {est: 1, main_est: 3}}", "", "wi-e props.cost: main_est: 3"),
    ("", "props: {cost: {real: 2}}", "props: {cost: {main_est: 3}}", "props: {cost: {real: 2}}",
     "wi-e props.cost: main_est: 3"),
    ("props: {cost: {est: 1}}", "props: {cost: {est: 1, real: 2}}", "props: {cost: {est: 5}}", "",
     "wi-e props.cost: est: 5"),
    # a side shows nothing of the node: the branch removed it, or a file that does not parse
    ("status: todo", None, "status: doing", "status: todo", "wi-e status: doing"),
    ("status: todo", '- {id: wi-e, type: WorkItem, title: "E\n', "status: doing", "status: todo", "wi-e status: doing"),
    ("status: todo", "status: done", "status: doing", '- {id: wi-e, type: WorkItem, title: "E\n', "wi-e status: doing"),
    ('- {id: wi-e, type: WorkItem, title: "E\n', "status: done", "status: doing", "status: done", "wi-e status: doing"),
], ids=["entry", "both-added-a-list", "key", "nested", "list-cleared", "mapping-cleared", "both-added-a-mapping",
        "mapping-dropped", "node-removed", "branch-unread", "result-unread", "base-unread"])
def test_what_main_alone_added_inside_a_field_both_changed_is_lost(repo, make_repo, was, branch, mains, kept, lost):
    r = _three(repo, make_repo, was, branch, mains, kept)
    said = [x for x in mergecheck.only_lost(r) if x["text"].startswith("wi-e")]
    why = mergecheck.UNREAD if lost.startswith("wi-e status") else mergecheck.ALONE
    assert [x["text"] for x in said] == [lost + why] and mergecheck.loses(r)
    assert said[0]["both"] and said[0]["mains"] and mergecheck.by_eye(r) == ""
    assert not [x for x in mergecheck._lost(r) if "wi-e" in x]   # the push guard let it through: it still does


@pytest.mark.parametrize("was, branch, mains, kept", [
    ("props: {open: [q0]}", "props: {open: [q0, ours]}", "props: {open: [q0, mains]}",
     "props: {open: [q0, ours, mains]}"),                                                         # both kept
    ("props: {open: [q0]}", "props: {open: [q0, ours]}", "props: {open: []}", "props: {open: [q0, ours]}"),
    ("props: {cost: {est: 1}}", "props: {cost: {est: 2, real: 2}}", "props: {cost: {est: 3}}",
     "props: {cost: {est: 2, real: 2}}"),                                                         # the same key
    ("props: {open: [q0]}", "props: {open: ours}", "props: {open: [q0, mains]}",
     'props: {open: "ours; mains"}'),                                                             # rewritten as a text
    ("props: {cost: {est: 1}}", "props: {cost: {est: 1, real: 2}}", "props: {cost: {est: 1, main_est: 3}}",
     "props: {cost: {est: 1, real: 2, main_est: 3}}"),                                            # both keys kept
    ("props: {cost: {est: 1, k: 1}}", "props: {cost: {est: 1, k: 2}}", "props: {cost: {est: 1, k: 3}}",
     "props: {cost: {k: 2}}"),                                                                    # est: no side's
    ("props: {open: [q0]}", "props: {open: []}", "props: {open: [q0, mains]}", "props: {open: [mains]}"),
    ("props: {open: [q0]}", "props: {open: [q0, same, ours]}", "props: {open: [q0, same]}",
     "props: {open: [q0, ours]}"),
    (None, "status: done", "status: doing", "status: done"),                                      # both added the node
], ids=["union", "main-removed-an-entry", "same-key", "another-type", "mapping-union", "key-of-the-base",
        "entry-the-branch-removed", "entry-both-added", "node-both-added"])
def test_a_list_or_a_mapping_that_keeps_what_main_added_is_by_eye(repo, make_repo, was, branch, mains, kept):
    r = _three(repo, make_repo, was, branch, mains, kept)
    assert not mergecheck.loses(r) and "both sides changed" in mergecheck.by_eye(r), r


def test_a_lost_id_alone_fails_and_is_the_last_thing_said(repo, make_repo, capsys, monkeypatch):
    _resolve(repo, make_repo, {**GOOD, NODES: A_BOTH + B})   # wi-c, main's new node, dropped
    r = _check(repo)
    assert r["lost"] == [] and [x["id"] for x in r["lost_ids"]] == ["wi-c"] and mergecheck.loses(r)
    assert mergecheck.render(r)[-2] == f"  lost id  {NODES}: wi-c"
    monkeypatch.setattr(mergecheck, "check", lambda *a, **k: r)
    monkeypatch.chdir(repo)
    assert cli.main(["merge-check", "--base", "main", "--no-fetch"]) == 1


def test_a_field_the_branch_removed_and_main_changed_is_by_eye(repo, make_repo):
    run_git(repo, "checkout", "-q", "-b", "drops", "main")
    make_repo.commit(repo, {NODES: A + D + C}, msg="the branch removes wi-a's priority")
    run_git(repo, "checkout", "-q", "main")
    make_repo.commit(repo, {NODES: A_MAIN.replace("P1", "P2") + D + C}, msg="main changes it")
    run_git(repo, "checkout", "-q", "drops")
    _resolve(repo, make_repo, {NODES: A + D + C})
    r = _check(repo)
    assert not mergecheck.loses(r) and mergecheck.by_eye(r).endswith("to check by eye (wi-a props.priority)")


def test_an_id_with_a_colon_is_said_whole(repo, make_repo):
    code = '- {id: "code:brain:x", type: WorkItem, status: %s, title: "X"}\n'
    run_git(repo, "checkout", "-q", "main")
    make_repo.commit(repo, {NODES: A_MAIN + D + C + code % "todo"}, msg="main adds a node")
    run_git(repo, "checkout", "-q", "-b", "colon", "main")
    make_repo.commit(repo, {NODES: A_MAIN + D + C + code % "done"}, msg="the branch closes it")
    run_git(repo, "checkout", "-q", "main")
    make_repo.commit(repo, {NODES: A_MAIN + D + C + code % "doing"}, msg="main starts it")
    run_git(repo, "checkout", "-q", "colon")
    _resolve(repo, make_repo, {NODES: A_MAIN + D + C + code % "done"})
    r = _check(repo)
    assert mergecheck.by_eye(r) == "; 1 field(s) both sides changed, to check by eye (code:brain:x status)"
    assert mergecheck.by_eye({"lost": r["lost"] * 5}).endswith("status, ...)") and mergecheck.by_eye({"lost": []}) == ""
    assert mergecheck.stale(repo, "HEAD", _project(repo), "main", fetch=False) == ""


def test_an_uncommitted_resolution_is_read_with_worktree(repo):
    run_git(repo, "merge", "-q", "--no-commit", "-s", "ours", "main")
    for path, text in GOOD.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text, encoding="utf-8")
    r = _check(repo, worktree=True)
    assert not r["behind"] and not found(r), r            # main is in MERGE_HEAD
    (repo / JOURN).write_text(JOURNAL + "- two (the branch)\n", encoding="utf-8")
    assert [x["text"] for x in _check(repo, worktree=True)["lost"]] == ["- three (main)"]


def test_a_later_commit_after_the_merge_still_checks_that_merge(repo, make_repo):
    run_git(repo, "merge", "-q", "-s", "ours", "-m", "bad", "main")
    make_repo.commit(repo, {"notes/other.md": "x\n"}, msg="after the merge")
    assert _check(repo)["lost_ids"] == [{"path": NODES, "id": "wi-c"}]


def test_cli_exit_codes(repo, capsys, monkeypatch):
    monkeypatch.chdir(repo)
    assert cli.main(["merge-check", "--base", "main", "--no-fetch"]) == 1
    assert "behind" in capsys.readouterr().out
    run_git(repo, "merge", "-q", "-s", "ours", "-m", "bad", "main")
    assert cli.main(["merge-check", "--base", "main", "--json", "--path", LOG]) == 1   # a local base: not fetched
    assert json.loads(capsys.readouterr().out)["lost"]
    assert cli.main(["merge-check", "--base", "nope", "--no-fetch"]) == 2

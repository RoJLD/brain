"""wi-brain-merge-stale-main-2: brain merge-check shipped, then the lesson les-brain-merge-stale-main regressed because
nothing ran it. The push guard merges:stale checks each pushed branch whose merge of the base is not on the remote
branch yet: against the commit of the base it merged and against a fresh one (fetched again), and it refuses a watched
file the merge itself resolved when the base has moved on it since. Real repos: a bare origin and two clones."""

from __future__ import annotations

import subprocess

import pytest
from conftest import run_git

from brain import guards, mergecheck
from test_guards import bash

LOG = "CHANGELOG.md"


def _log(*lines):
    return "# Changes\n\n- one\n" + "".join(f"- {x}\n" for x in lines)


@pytest.fixture
def two(tmp_path, make_repo):
    """origin (bare), ours (a clone on branch feat) and theirs (another clone that lands PRs on main)."""
    seed = make_repo("seed", {LOG: _log(), "src/a.py": "x = 1\n"})
    origin = tmp_path / "origin.git"
    run_git(tmp_path, "clone", "-q", "--bare", str(seed), str(origin))
    ours, theirs = tmp_path / "ours", tmp_path / "theirs"
    for c in (ours, theirs):
        run_git(tmp_path, "clone", "-q", str(origin), str(c))
    run_git(ours, "checkout", "-q", "-b", "feat")
    return ours, theirs, make_repo


def _land(theirs, make_repo, files):
    """A PR merged on origin's main from the other clone."""
    run_git(theirs, "pull", "-q", "--ff-only")
    make_repo.commit(theirs, files)
    run_git(theirs, "push", "-q", "origin", "HEAD:main")


def _merge(repo, make_repo, ref, resolved=None):
    """git merge ``ref``; the changelog resolved by hand to ``resolved`` (a union: the file then differs from both
    parents) and the merge committed, unless git merged it clean."""
    subprocess.run(["git", "-C", str(repo), "merge", "-q", "--no-edit", ref], capture_output=True)
    if resolved is not None:
        make_repo.write(repo, {LOG: resolved})
        subprocess.run(["git", "-C", str(repo), "commit", "-qam", f"merge {ref}"], capture_output=True)   # clean: none


def _push(repo, command="git push origin feat"):
    return guards.check_merge_stale(guards.calls(command, str(repo), False))


def test_a_branch_with_no_merge_of_main_passes(two):
    ours, theirs, make_repo = two
    make_repo.commit(ours, {LOG: _log("ours")})
    _land(theirs, make_repo, {LOG: _log("theirs")})
    assert _push(ours) is None


def test_a_resolution_that_loses_a_line_of_what_it_merged_is_refused(two):
    ours, theirs, make_repo = two
    make_repo.commit(ours, {LOG: _log("ours")})
    _land(theirs, make_repo, {LOG: _log("theirs")})
    run_git(ours, "fetch", "-q")
    run_git(ours, "merge", "-q", "origin/main", "-X", "ours", "-m", "merge")   # the conflict resolved: theirs gone
    reason = _push(ours)
    assert "lost 1 line(s) or node(s) of the commit of origin/main it merged" in reason and "- theirs" in reason
    assert "lost 1 line(s)" in _push(ours, "git push origin HEAD:feat")   # an explicit refspec
    make_repo.commit(ours, {LOG: _log("ours", "theirs")})   # put back
    assert _push(ours) is None


def test_a_resolution_against_a_stale_local_main_is_refused(two):
    """The lesson: the branch merged the local main ref; a PR had landed since on the file the merge resolved."""
    ours, theirs, make_repo = two
    make_repo.commit(ours, {LOG: _log("ours")})
    _land(theirs, make_repo, {LOG: _log("theirs")})
    run_git(ours, "fetch", "-q")
    run_git(ours, "branch", "-q", "-f", "main", "origin/main")   # the local main, as last fetched
    _land(theirs, make_repo, {LOG: _log("theirs", "later")})   # ours has not fetched it
    _merge(ours, make_repo, "main", _log("ours", "theirs"))
    first = _push(ours, "git push origin main feat")   # main has no merge: feat still gets the fetch (review, A)
    assert first and "has moved since" in first
    reason = _push(ours)
    assert "resolved CHANGELOG.md against a commit of origin/main" in reason and "has moved since" in reason
    _merge(ours, make_repo, "origin/main", _log("ours", "theirs", "later"))   # the guard fetched it
    assert _push(ours) is None


def test_a_clean_merge_then_the_branchs_own_work_passes_when_main_moves(two):
    """Review of the guard, finding 1: the merge resolved nothing; the branch's later change to the changelog is its
    own, and GitHub's merge keeps both sides."""
    ours, theirs, make_repo = two
    make_repo.commit(ours, {"src/a.py": "x = 2\n"})
    _land(theirs, make_repo, {LOG: _log("theirs")})
    run_git(ours, "fetch", "-q")
    _merge(ours, make_repo, "origin/main")
    make_repo.commit(ours, {LOG: _log("theirs", "ours")})
    _land(theirs, make_repo, {LOG: _log("theirs", "later")})
    assert _push(ours) is None


def test_a_merge_already_on_the_remote_branch_is_not_checked_again(two):
    ours, theirs, make_repo = two
    make_repo.commit(ours, {LOG: _log("ours")})
    _land(theirs, make_repo, {LOG: _log("theirs")})
    run_git(ours, "fetch", "-q")
    _merge(ours, make_repo, "origin/main", _log("ours", "theirs"))
    run_git(ours, "push", "-q", "-u", "origin", "feat:feat-remote")   # checked when it went, under another name
    run_git(ours, "config", "push.default", "upstream")
    _land(theirs, make_repo, {LOG: _log("theirs", "later")})
    make_repo.commit(ours, {"src/a.py": "x = 3\n"})
    assert _push(ours, "git push") is None   # its upstream, read by git (review, B)
    assert _push(ours, "git push origin feat:feat-remote") is None   # merge-ready reads main moving under the PR


def test_tags_and_a_deletion_pass_and_the_hook_names_the_guard(two):
    ours, theirs, make_repo = two
    make_repo.commit(ours, {LOG: _log("ours")})
    _land(theirs, make_repo, {LOG: _log("theirs")})
    run_git(ours, "fetch", "-q")
    run_git(ours, "merge", "-q", "origin/main", "-X", "ours", "-m", "merge")
    run_git(ours, "tag", "v1")
    for command in ("git push origin refs/tags/v1", "git push origin v1", "git push origin --delete feat"):
        assert _push(ours, command) is None, command
    assert "lost 1 line(s)" in bash(ours, "git push origin feat")


def test_a_failed_fetch_reads_the_base_as_last_fetched(two, monkeypatch):
    ours, theirs, make_repo = two
    make_repo.commit(ours, {LOG: _log("ours")})
    _land(theirs, make_repo, {LOG: _log("theirs")})
    run_git(ours, "fetch", "-q")
    run_git(ours, "merge", "-q", "origin/main", "-X", "ours", "-m", "merge")
    monkeypatch.setattr(mergecheck, "_fetch", lambda repo, base, timeout: "timed out")
    assert "(git fetch failed: timed out; origin/main as last fetched)" in _push(ours)


def test_a_field_only_main_changed_is_refused_one_both_changed_is_not():
    """Review, C: a node field main changed that the resolution reverts is lost; one the branch changed too stays
    brain merge-check's « check it by eye »."""
    lost = {"path": "graph/nodes/work.yaml", "line": 0, "text": "wi-a status: done"}
    assert mergecheck._lost({"lost_ids": [], "lost": [{**lost, "both": False}]}) == [
        "graph/nodes/work.yaml: wi-a status: done"]
    assert mergecheck._lost({"lost_ids": [], "lost": [{**lost, "both": True}]}) == []


# --- the push guard within its deadline on a branch that merged main often (wi-brain-push-guard-merge-timeout) -----
# On 2026-12-09 a branch that carried merges of main was refused 8 times in a row, out of the push's 25 s deadline:
# the check made two git calls per merge of the branch, parsed the 2.5 MB node file whole four to six times per
# check, and gave its fetch 20 of the 25 s.


def _merges_of_main(two, n):
    """A branch that merged main ``n`` times, main moving between each (lots that merged main to catch up); the last merge
    resolves the changelog by hand."""
    ours, theirs, make_repo = two
    for i in range(n):
        make_repo.commit(ours, {f"src/o{i}.py": "x = 1\n"})
        _land(theirs, make_repo, {f"src/t{i}.py": "x = 1\n"})
        run_git(ours, "fetch", "-q")
        _merge(ours, make_repo, "origin/main")
    make_repo.commit(ours, {LOG: _log("ours")})
    _land(theirs, make_repo, {LOG: _log("theirs")})
    run_git(ours, "fetch", "-q")
    _merge(ours, make_repo, "origin/main", _log("ours", "theirs"))
    return ours


def _git_calls(monkeypatch):
    calls = []
    real = mergecheck.git
    monkeypatch.setattr(mergecheck, "git", lambda repo, *args, **kw: calls.append(args) or real(repo, *args, **kw))
    return calls


@pytest.mark.parametrize("merges", [1, 12])
def test_the_checks_git_calls_do_not_grow_with_the_merges_of_main(two, monkeypatch, merges):
    """Each merge read cost two git calls, for every merge of the branch: 40 merges, 107 calls (26 now, whatever
    their number)."""
    ours = _merges_of_main(two, merges)
    calls = _git_calls(monkeypatch)
    assert _push(ours) is None
    assert len(calls) <= 30, calls
    assert sum(a[:1] == ("merge-base",) for a in calls) <= 8, calls   # not one per merge of the branch


def test_the_newest_merge_that_brought_main_in_is_still_the_one_read(two):
    """The walk now stops at the first merge that brought the base in: the one the whole walk took."""
    ours = _merges_of_main(two, 3)
    base = run_git(ours, "rev-parse", "origin/main").strip()
    newest = run_git(ours, "rev-parse", "HEAD").strip()
    assert mergecheck.sides(ours, base, False)["ours"] == run_git(ours, "rev-parse", f"{newest}^1").strip()
    assert mergecheck.merged_base(ours, base, "HEAD") == (newest, run_git(ours, "rev-parse", f"{newest}^2").strip())


def _store(rows):
    """A node file of flow-style items, as the brain's stores write them."""
    return "# Work layer\n" + "".join(
        "- {id: %s, type: WorkItem, status: %s, title: \"%s\",\n   props: {priority: %s}}\n" % r for r in rows)


def _rows(n=300, **change):
    """``n`` nodes; ``s5=("status", "done")`` sets node 5's status."""
    out = [[f"wi-{i}", "todo", f"item {i}", "P2"] for i in range(n)]
    for i, (k, v) in change.items():
        out[int(i[1:])][{"status": 1, "title": 2, "priority": 3}[k]] = v
    return [tuple(x) for x in out]


NEW = ("wi-new", "todo", "new", "P1")


def _whole(base, mb, ours, result, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(mergecheck, "_blocks", lambda text: None)   # the file read whole, as before
        return mergecheck.lost_nodes(base, mb, ours, result)


@pytest.mark.parametrize("case, want", [
    ("reverted", ([("wi-5", "status", "done")], [])),   # the resolution kept the merge base's status
    ("kept", ([], [])),
    ("dropped", ([], ["wi-7"])),                         # a node both sides had, dropped by the resolution
    ("branch-removed", ([], [])),                        # the branch removed wi-7 on purpose
    ("both", ([("wi-5", "status", "done")], [])),        # the branch changed the same field (merge-check's « by eye »)
    ("added-dropped", ([], ["wi-new"])),                 # main's new node lost
])
def test_a_node_file_read_item_by_item_says_what_the_whole_read_says(case, want, monkeypatch):
    mb = _store(_rows())
    main = _rows(s5=("status", "done"))
    base = _store(main + [NEW])
    ours, result = mb, base
    if case == "reverted":
        result = _store(_rows() + [NEW])
    elif case == "dropped":
        result = _store([r for r in main if r[0] != "wi-7"] + [NEW])
    elif case == "branch-removed":
        ours = _store([r for r in _rows() if r[0] != "wi-7"])
        result = _store([r for r in main if r[0] != "wi-7"] + [NEW])
    elif case == "both":
        ours = _store(_rows(s5=("status", "doing")))
        result = _store(_rows(s5=("status", "doing")) + [NEW])
    elif case == "added-dropped":
        result = _store(main)
    got = mergecheck.lost_nodes(base, mb, ours, result)
    assert got == want
    assert got == _whole(base, mb, ours, result, monkeypatch)


def _real_shaped(rng, ids, status, extra):
    """A node file as the stores write it: a header, flow-style items over several lines, props with lists and
    quoted strings, a comment between two items."""
    out = ["# Work layer of the brain: specs, milestones, work items.", "# Edges in edges/work.yaml.", ""]
    for i, nid in enumerate(ids):
        if i == len(ids) // 2:
            out.append("# --- a section comment ---")
        out.append(f"- {{id: {nid}, type: WorkItem, status: {status.get(nid, 'todo')},")
        out.append(f"   title: \"{nid}: a title, with a comma and a colon: here\",")
        out.append(f"   props: {{priority: P{rng.randint(1, 3) if nid in extra else 2}, created: \"2026-12-0{len(nid) % 9 + 1}\","
                   f" tags: [guard, push], note: '{extra.get(nid, 'none')}'}}}}")
    return "\n".join(out) + "\n"


@pytest.mark.parametrize("seed", range(40))
def test_item_by_item_and_whole_reads_agree_on_a_real_shaped_store(seed, monkeypatch):
    """The coordinator's ask: the narrowed parse finds the same lost fields and node ids as the whole one, on a store
    of the real shape, whatever main, the branch and the resolution did (fields changed, reverted or kept, nodes
    added, dropped or removed on purpose). Each run draws its own case."""
    import random
    rng = random.Random(seed)
    ids = [f"wi-brain-{i}" for i in range(60)]
    main_ids = ids + [f"wi-brain-new-{i}" for i in range(rng.randint(0, 3))]
    main_status = {nid: rng.choice(["done", "doing"]) for nid in rng.sample(ids, 6)}
    main_extra = {nid: f"main {nid}" for nid in rng.sample(ids, 4)}
    ours_ids = [nid for nid in ids if rng.random() > 0.05]   # the branch removes a few on purpose
    ours_status = {nid: "blocked" for nid in rng.sample(ours_ids, 3)}
    # the resolution: main's side, with some of its changes reverted and some nodes dropped
    keep = [nid for nid in main_ids if nid in ours_ids or nid not in ids]
    keep = [nid for nid in keep if rng.random() > 0.05]
    res_status = {nid: s for nid, s in main_status.items() if rng.random() > 0.4} | ours_status
    res_extra = {nid: e for nid, e in main_extra.items() if rng.random() > 0.4}
    texts = [_real_shaped(random.Random(seed), main_ids, main_status, main_extra),
             _real_shaped(random.Random(seed), ids, {}, {}),
             _real_shaped(random.Random(seed), ours_ids, ours_status, {}),
             _real_shaped(random.Random(seed), keep, res_status, res_extra)]
    assert all(mergecheck._blocks(t) is not None for t in texts)   # read item by item, not whole
    assert mergecheck.lost_nodes(*texts) == _whole(*texts, monkeypatch)
    with monkeypatch.context() as m:
        m.setattr(mergecheck, "_blocks", lambda text: None)
        whole = mergecheck._node_losses("n.yaml", texts[:2], texts[2], texts[3])
    assert mergecheck._node_losses("n.yaml", texts[:2], texts[2], texts[3]) == whole


def test_only_the_nodes_main_changed_are_parsed(monkeypatch):
    """The cost: 300 nodes, one changed by main; the parse reads that node's item, never the file."""
    mb, base = _store(_rows()), _store(_rows(s5=("status", "done")))
    parsed = []
    real = mergecheck.graph.load_yaml
    monkeypatch.setattr(mergecheck.graph, "load_yaml", lambda text: parsed.append(len(text)) or real(text))
    assert mergecheck.lost_nodes(base, mb, mb, mb) == ([("wi-5", "status", "done")], [])
    assert parsed and max(parsed) < 200 and len(parsed) <= 3, parsed
    parsed.clear()
    lost, _ = mergecheck._node_losses("n.yaml", [base, mb], mb, mb)
    assert lost[0]["both"] is False and max(parsed) < 200, parsed


def test_a_block_style_file_is_read_item_by_item():
    text = "# nodes\n- id: wi-a\n  status: todo\n- id: wi-b\n  status: done\n"
    assert mergecheck._blocks(text) == {"wi-a": "- id: wi-a\n  status: todo", "wi-b": "- id: wi-b\n  status: done"}


@pytest.mark.parametrize("text", [
    "nodes:\n- {id: wi-a}\n",                         # not a plain list
    "- {id: wi-a, x: &v 1}\n- {id: wi-b, x: *v}\n",   # an anchor and its alias: one node reads another's
    "- {id: wi-a}\n- {id: wi-a}\n",                   # an id twice
    "- {type: WorkItem, id: wi-a}\n",                 # the id not first
    "- {id: true}\n",                                 # a word YAML reads otherwise
    "- {id: 'wi-a'}\n",                               # a quoted id the regex does not read
])
def test_a_file_of_any_other_shape_is_read_whole(text, monkeypatch):
    assert mergecheck._blocks(text) is None
    base = text.replace("wi-a", "wi-c")
    assert mergecheck.lost_nodes(base, text, text, text) == _whole(base, text, text, text, monkeypatch)


class _Clock:
    """A guard run's clock (guards._Clock) with ``left`` seconds to its deadline."""

    def __init__(self, left):
        self.start, self._left = guards.time.perf_counter(), left

    def limit(self):
        return self._left


@pytest.mark.parametrize("left, budget", [(None, 20.0), (25.0, 17.0), (12.0, 4.0), (8.5, 0.0), (-1.0, 0.0)])
def test_the_fetch_gets_what_the_deadline_leaves(monkeypatch, left, budget):
    monkeypatch.setattr(guards._local, "clock", _Clock(left) if left is not None else None, raising=False)
    assert guards._fetch_budget(mergecheck.FETCH_TIMEOUT) == pytest.approx(budget, abs=0.1)


def test_out_of_time_for_the_fetch_the_check_reads_the_base_as_last_fetched(two, monkeypatch):
    """Little time left: no fetch (a slow one ran the push past its deadline, refused again and again); the check
    still judges against the base as last fetched, and says so."""
    ours, theirs, make_repo = two
    make_repo.commit(ours, {LOG: _log("ours")})
    _land(theirs, make_repo, {LOG: _log("theirs")})
    run_git(ours, "fetch", "-q")
    run_git(ours, "merge", "-q", "origin/main", "-X", "ours", "-m", "merge")
    fetches = []
    monkeypatch.setattr(mergecheck, "_fetch", lambda repo, base, timeout: fetches.append(timeout) or "")
    monkeypatch.setattr(guards._local, "clock", _Clock(5.0), raising=False)
    reason = _push(ours)
    assert fetches == [] and "lost 1 line(s)" in reason
    assert "(no git fetch: the push guard's deadline left no time for it; origin/main as last fetched)" in reason
    steps = []
    monkeypatch.setattr(guards.selftime, "step", lambda name, seconds: steps.append(name))
    monkeypatch.setattr(guards._local, "clock", _Clock(25.0), raising=False)
    _push(ours)
    assert len(fetches) == 1 and 16 < fetches[0] <= 17
    assert steps == [mergecheck.FETCH_STEP] == ["merges:fetch"]   # its own step of the exec event (brain perf)

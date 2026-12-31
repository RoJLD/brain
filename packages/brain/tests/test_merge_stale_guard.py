"""wi-brain-merge-stale-main-2: brain merge-check shipped, then the lesson les-brain-merge-stale-main regressed because
nothing ran it. The push guard merges:stale checks each pushed branch whose merge of the base is not on the remote
branch yet: against the commit of the base it merged and against a fresh one (fetched again), and it refuses a watched
file the merge itself resolved when the base has moved on it since. Real repos: a bare origin and two clones."""

from __future__ import annotations

import subprocess
from pathlib import Path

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
    _age_fetch_head(ours)
    monkeypatch.setattr(mergecheck, "_fetch", lambda repo, base, timeout: "timed out")
    assert "(git fetch failed: timed out; origin/main as last fetched)" in _push(ours)


def _age_fetch_head(repo, seconds=None):
    """The checkout's last fetch made ``seconds`` old (default: past FRESH_S): the guard fetches again."""
    import os
    import time
    path = repo / run_git(repo, "rev-parse", "--git-path", "FETCH_HEAD").strip()
    when = time.time() - (mergecheck.FRESH_S + 60 if seconds is None else seconds)
    os.utime(path, (when, when))


def _clean_merge_then_main_moves(two):
    """A branch whose merge of main lost nothing; main moved since, on another file, and the checkout has not
    fetched it: only a fresh origin/main can tell whether the push is safe."""
    ours, theirs, make_repo = two
    make_repo.commit(ours, {LOG: _log("ours")})
    _land(theirs, make_repo, {LOG: _log("theirs")})
    run_git(ours, "fetch", "-q")
    _merge(ours, make_repo, "origin/main", _log("ours", "theirs"))
    _land(theirs, make_repo, {"src/b.py": "y = 1\n"})
    return ours


@pytest.mark.parametrize("how, fetch, left", [
    ("no time left", lambda repo, base, timeout: "", 5.0),
    ("the fetch timed out", lambda repo, base, timeout: "git fetch origin: timed out", 25.0),
    ("the fetch failed", lambda repo, base, timeout: "could not read from remote repository", 25.0),
])
def test_a_base_not_refreshed_never_passes(two, monkeypatch, how, fetch, left):
    """Review, round 1 (HIGH): a push whose check found nothing lost passed against an origin/main never refreshed, a
    false ok. Not refreshed, it is refused, with the way out: fetch in a call of its own, then push again."""
    ours = _clean_merge_then_main_moves(two)
    _age_fetch_head(ours)
    monkeypatch.setattr(mergecheck, "_fetch", fetch)
    monkeypatch.setattr(guards._local, "clock", _Clock(left), raising=False)
    reason = _push(ours)
    assert reason and "origin/main could not be refreshed" in reason, how
    assert "git fetch origin main (in a call of its own), then push again" in reason


def test_a_base_fetched_moments_ago_is_not_fetched_again_and_passes(two, monkeypatch):
    """The way out of that refusal: the fetch the checkout just ran is read (FETCH_HEAD, FRESH_S), no second fetch,
    even with no time left for one."""
    ours = _clean_merge_then_main_moves(two)
    run_git(ours, "fetch", "-q", "origin", "main")
    fetches = []
    monkeypatch.setattr(mergecheck, "_fetch", lambda repo, base, timeout: fetches.append(timeout) or "")
    monkeypatch.setattr(guards._local, "clock", _Clock(5.0), raising=False)
    assert _push(ours) is None and fetches == []
    _age_fetch_head(ours)   # older than FRESH_S: fetched again (here: no time left, so refused)
    assert "could not be refreshed" in _push(ours)
    run_git(ours, "fetch", "-q")   # a plain git fetch: every branch, none for merge; not the way out it names
    assert "could not be refreshed" in _push(ours)
    run_git(ours, "fetch", "-q", "origin", "main")
    assert _push(ours) is None and fetches == []
    monkeypatch.setattr(guards._local, "clock", _Clock(25.0), raising=False)
    assert _push(ours) is None and len(fetches) == 1   # time for its own fetch: it runs it (a PR lands in seconds)


def test_a_fetch_head_of_another_branch_or_remote_is_not_fresh(two):
    ours = _clean_merge_then_main_moves(two)
    run_git(ours, "fetch", "-q", "origin", "main")
    assert mergecheck._fresh(ours, "origin/main")
    assert not mergecheck._fresh(ours, "origin/other")   # not the branch fetched
    run_git(ours, "remote", "add", "mirror", str(ours))
    assert not mergecheck._fresh(ours, "mirror/main")   # not the remote fetched
    _age_fetch_head(ours, mergecheck.FRESH_S - 30)
    assert mergecheck._fresh(ours, "origin/main")
    _age_fetch_head(ours, mergecheck.FRESH_S + 30)
    assert not mergecheck._fresh(ours, "origin/main")


def _fetch_head(repo):
    return repo / run_git(repo, "rev-parse", "--git-path", "FETCH_HEAD").strip()


def test_a_fetch_head_from_the_future_is_not_fresh(two):
    """Review, round 2: the age had no lower bound; a FETCH_HEAD stamped in the future (a skewed clock, a touch) was
    fresh for ever. Two seconds of skew pass, more do not."""
    ours = _clean_merge_then_main_moves(two)
    run_git(ours, "fetch", "-q", "origin", "main")
    _age_fetch_head(ours, -1)
    assert mergecheck._fresh(ours, "origin/main")
    _age_fetch_head(ours, -mergecheck.FRESH_SKEW_S - 10)
    assert not mergecheck._fresh(ours, "origin/main")


def test_an_appended_or_many_ref_fetch_head_is_not_fresh(two):
    """Review, round 2: an old line of main beside a fresh mtime passed. Only a FETCH_HEAD of that one ref counts."""
    ours = _clean_merge_then_main_moves(two)
    run_git(ours, "fetch", "-q", "origin", "main")
    line = _fetch_head(ours).read_text(encoding="utf-8")
    run_git(ours, "fetch", "-q", "--append", "origin", "main")   # two lines: written by more than one fetch
    assert not mergecheck._fresh(ours, "origin/main")
    _fetch_head(ours).write_text(line.replace("\t\t", "\tnot-for-merge\t"), encoding="utf-8")   # not for merge
    assert not mergecheck._fresh(ours, "origin/main")
    _fetch_head(ours).write_text(line, encoding="utf-8")
    assert mergecheck._fresh(ours, "origin/main")


@pytest.mark.parametrize("url, written", [
    ("https://user:t0ken@example.com/o/r.git", "https://example.com/o/r"),   # a fake token gitleaks:allow
    ("ssh://git@example.com/o/r.git", "ssh://example.com/o/r"),
    ("ssh://git@example.com:2222/o/r.git/", "ssh://example.com:2222/o/r"),
    ("git@example.com:o/r.git", "example.com:o/r"),                          # scp-like
    ("https://example.com/o/r", "https://example.com/o/r"),
    ("/srv/git/r.git", "/srv/git/r"),                                          # a local path
])
def test_the_remote_url_is_compared_as_git_writes_it(two, url, written):
    """Review, round 2: git writes FETCH_HEAD with the URL anonymised, so « fetch, then push again » never passed for
    an SSH remote or one with credentials."""
    assert mergecheck._fetch_head_url(url) == written
    ours = _clean_merge_then_main_moves(two)
    run_git(ours, "fetch", "-q", "origin", "main")
    sha = run_git(ours, "rev-parse", "origin/main").strip()
    run_git(ours, "remote", "set-url", "origin", url)
    _fetch_head(ours).write_text(f"{sha}\t\tbranch 'main' of {written}\n", encoding="utf-8")
    assert mergecheck._fresh(ours, "origin/main")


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
    """A branch that merged main ``n`` times, main moving between each (lots that merged main to catch up); the last
    merge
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
        priority = rng.randint(1, 3) if nid in extra else 2
        out.append(f"   props: {{priority: P{priority}, created: \"2026-12-0{len(nid) % 9 + 1}\","
                   f" tags: [guard, push], note: '{extra.get(nid, 'none')}'}}}}")
    return "\n".join(out) + "\n"


def _some(rng, items, share):
    """The items ``rng`` keeps, each with the chance ``share``."""
    return [x for x in items if rng.random() < share]


def _drawn_case(seed):
    """(base, merge base, ours, result) texts of one drawn case: main changes fields and adds nodes, the branch
    changes others and removes a few on purpose, the resolution takes main's side but reverts some of its changes
    and drops some nodes."""
    import random
    rng = random.Random(seed)
    ids = [f"wi-brain-{i}" for i in range(60)]
    main_ids = ids + [f"wi-brain-new-{i}" for i in range(rng.randint(0, 3))]
    main_status = {nid: rng.choice(["done", "doing"]) for nid in rng.sample(ids, 6)}
    main_extra = {nid: f"main {nid}" for nid in rng.sample(ids, 4)}
    ours_ids = _some(rng, ids, 0.95)
    ours_status = {nid: "blocked" for nid in rng.sample(ours_ids, 3)}
    keep = _some(rng, [nid for nid in main_ids if nid in ours_ids or nid not in ids], 0.95)
    res_status = dict(_some(rng, list(main_status.items()), 0.6)) | ours_status
    res_extra = dict(_some(rng, list(main_extra.items()), 0.6))
    return [_real_shaped(random.Random(seed), main_ids, main_status, main_extra),
            _real_shaped(random.Random(seed), ids, {}, {}),
            _real_shaped(random.Random(seed), ours_ids, ours_status, {}),
            _real_shaped(random.Random(seed), keep, res_status, res_extra)]


def _whole_losses(texts, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(mergecheck, "_blocks", lambda text: None)
        return mergecheck._node_losses("n.yaml", texts[:2], texts[2], texts[3])


@pytest.mark.parametrize("seed", range(40))
def test_item_by_item_and_whole_reads_agree_on_a_real_shaped_store(seed, monkeypatch):
    """The coordinator's ask: the narrowed parse finds the same lost fields and node ids as the whole one, on a store
    of the real shape, whatever main, the branch and the resolution did. Each run draws its own case."""
    texts = _drawn_case(seed)
    assert all(mergecheck._blocks(t) is not None for t in texts)   # read item by item, not whole
    assert mergecheck.lost_nodes(*texts) == _whole(*texts, monkeypatch)
    assert mergecheck._node_losses("n.yaml", texts[:2], texts[2], texts[3]) == _whole_losses(texts, monkeypatch)


@pytest.mark.parametrize("nid", ["wi-x y", '"wi-a b"', "'wi-q'", "wi-c#d"])
def test_an_id_the_regex_cannot_read_whole_is_read_whole_and_its_loss_found(nid, monkeypatch):
    """Review, round 1: « wi-x y » was cut to « wi-x », and the item-by-item read missed that the resolution dropped
    it, where the whole read refused. Such an id now sends the file to the whole read."""
    mb = _store(_rows(5))
    base = mb + "- {id: %s, type: WorkItem, status: todo}\n" % nid
    texts = [base, mb, mb, mb]   # main added the node; the resolution dropped it
    assert mergecheck._blocks(base) is None
    got = mergecheck.lost_nodes(*texts)
    assert got == _whole(*texts, monkeypatch) and len(got[1]) == 1, got


def test_only_the_nodes_main_changed_are_parsed(monkeypatch):
    """The cost: 300 nodes, one changed by main; the parse reads that node's item, never the file."""
    mb, base = _store(_rows()), _store(_rows(s5=("status", "done")))
    parsed = []
    real = mergecheck.graph.load_yaml
    monkeypatch.setattr(mergecheck.graph, "load_yaml", lambda text, **kw: parsed.append(len(text)) or real(text, **kw))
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
    "- {id: wi-a b, x: 1}\n",                         # an id with a space (review, round 1)
    "- id: wi-a#b\n  x: 1\n",                         # a block id with a hash in it: not a comment
    "- id: wi-a\n    b\n  x: 1\n",                    # a block id continued on the next line (review, round 2)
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
    _age_fetch_head(ours)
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


@pytest.mark.parametrize("command", ["bash -c 'git push origin feat'", "timeout 60 git push origin feat",
                                     "env GIT_TRACE=0 git push origin feat", "sh -c \"cd . && git push origin feat\""])
def test_a_push_the_call_runs_through_a_shell_or_a_wrapper_is_checked_too(two, command):
    """wi-brain-merge-stale-main-3: every path through the door. A push nested in bash -c or behind a wrapper went
    around merges:stale (it read only the call's own simple commands); the same refusal now reads it."""
    ours, theirs, make_repo = two
    make_repo.commit(ours, {LOG: _log("ours")})
    _land(theirs, make_repo, {LOG: _log("theirs")})
    run_git(ours, "fetch", "-q")
    run_git(ours, "merge", "-q", "origin/main", "-X", "ours", "-m", "merge")   # theirs gone
    reason = guards.check_merge_stale(guards.calls(command, str(ours), False), command=command)
    assert reason and "lost 1 line(s) or node(s)" in reason
    remote = "ssh host 'git push origin feat'"   # another machine's checkout: not this one's to judge
    assert guards.check_merge_stale(guards.calls(remote, str(ours), False), command=remote) is None


@pytest.mark.parametrize("command, powershell, folder", [
    ("git push origin feat", False, "w"),
    ("bash -c 'git push origin feat'", False, "w"),
    ("env -C sub git push origin feat", False, "w/sub"),
    ("env --chdir=sub A=1 git push origin feat", False, "w/sub"),
    ("env A=1 git -C sub push origin feat", False, "w/sub"),
    ("nohup env -C sub git push origin feat", False, "w/sub"),
    ("timeout 60 env -u X -C sub git push origin feat", False, "w/sub"),
    ("sudo -u bob -D sub git push origin feat", False, "w/sub"),
    ("env -Csub env --chdir deep git push origin feat", False, "w/sub/deep"),
    ("env -C sub bash -c 'git push origin feat'", False, "w/sub"),
    ("ansible all -m shell -a 'git push origin feat'", False, None),
    ("Start-Process git -ArgumentList 'push','origin','feat' -WorkingDirectory sub", True, "w/sub"),
    ("ssh host 'git push origin feat'", False, None),
    ("ssh host \"bash -lc 'git push origin feat'\"", False, None),
    ("ssh host 'bash -s' <<'E'\ngit push origin feat\nE", False, None),
    ("ssh host ls; git push origin feat", False, "w"),
    ("timeout 60 ssh host 'bash -c \"git push origin feat\"'", False, None)])
def test_a_push_is_read_in_the_folder_and_on_the_machine_that_run_it(tmp_path, command, powershell, folder):
    """Review of wi-brain-merge-stale-main-3: a push nested in a shell that ssh runs was judged against this checkout,
    and a wrapper's folder (env -C, Start-Process -WorkingDirectory) was not read."""
    here = str(tmp_path / "w")
    got = list(guards._pushes_run(guards.calls(command, here, powershell), powershell, command))
    assert [Path(d).resolve() for _, d, _ in got] == ([] if folder is None else [(tmp_path / folder).resolve()])


@pytest.mark.parametrize("command", ["git push origin feat", "bash -c 'git push origin feat'",
                                     "timeout 60 git push origin feat",
                                     "bash -c 'git commit -m x && git push origin feat'"])
def test_a_nested_push_has_a_push_s_deadline(tmp_path, monkeypatch, command):
    """Review round 2: a nested push was timed as any shell call, its fetch given half a push's time."""
    marks = []
    monkeypatch.setattr(guards, "_mark", lambda category: marks.append(category))
    monkeypatch.setattr(guards, "check_merge_stale", lambda *a, **k: None)
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(tmp_path)}
    list(guards.refusals(payload))
    assert marks[-1] == guards.category(payload) == "shell:push"

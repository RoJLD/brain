"""wi-brain-no-double-work, the third layer (brain.sameitem): gh pr create (the guard's merges:same-item) and brain
merge-ready (its same-item check) refuse a PR when another open PR of the repo names the same item by its changelog
fragment; with claims on only (config.json coordination.claims), off by default. gh is faked from a real
``gh pr list --json`` payload (fixtures/sameitem, the PRs #490 and #487 that built one item twice on 2026-12-19); git
runs on throwaway repos and a bare origin. Every door is tested: gh pr create typed in Bash and PowerShell, nested
in bash -c, gh api's POST on .../pulls and graphql's createPullRequest, the merge gate and the merger's gate."""

import json
import subprocess
from pathlib import Path

import pytest
from brain import config, guards, mergeready, review, sameitem, ship
from conftest import git_init, run_git
from test_guards import bash, pwsh

FIXTURE = Path(__file__).parent / "fixtures" / "sameitem" / "gh-pr-list.json"
FRAG = "packages/brain/changes/wi-brain-tokenguard-prefilter-gaps.md"
ON = {"coordination": {"claims": "on"}}
RULES = "# Rules\n"


def _config(tmp_path, monkeypatch, claims: str | None = "on") -> Path:
    (tmp_path / "rules.md").write_text(RULES, encoding="utf-8")
    data = {"v": 1, "identity": {"owner": "Ada"}, "rules": ["rules.md"]}
    if claims:
        data["coordination"] = {"claims": claims}
    f = tmp_path / "config.json"
    f.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(f))
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    return f


def _real() -> list[sameitem.OpenPR]:
    return sameitem.parse(FIXTURE.read_text(encoding="utf-8"))


# --- what names an item ---

def test_a_fragment_names_its_item_and_guesses_the_id_before_its_suffix():
    assert sameitem.names("packages/brain/changes/wi-brain-x.md") == [("wi-brain-x", True)]
    assert sameitem.names("changes/wi-brain-x-fixes.md") == [("wi-brain-x-fixes", True), ("wi-brain-x", False)]
    assert sameitem.names("packages/brain/changes/wi-brain-x-2.md") == [("wi-brain-x-2", True), ("wi-brain-x", False)]
    assert sameitem.names("packages/brain/changes/wi-brain-night-test-phase.md") == [("wi-brain-night-test-phase", True)]
    for other in ("packages/brain/changes/README.md", "packages/brain/changes/brief-ceiling.md",
                  "packages/brain/docs/wi-brain-x.md", "changes/sub/wi-brain-x.md", "changes/wi-brain-x.txt"):
        assert sameitem.names(other) == [], other   # no fragment, or one that names no item
    # with the graph's ids, a stem that is an item names it alone; a suffix of a known item names that item
    ids = {"wi-brain-x", "wi-brain-x-2"}
    assert sameitem.names("changes/wi-brain-x-2.md", ids) == [("wi-brain-x-2", True)]
    assert sameitem.names("changes/wi-brain-x-fixes.md", ids) == [("wi-brain-x", True)]


def test_two_numbered_items_never_clash_and_an_item_and_its_second_fragment_do():
    def pr(n, frag):
        return sameitem.OpenPR(n, head=f"b{n}", added=[f"packages/brain/changes/{frag}"])
    two = sameitem.items(["packages/brain/changes/wi-brain-merge-stale-main-2.md"])
    assert sameitem.clashes(two, [pr(1, "wi-brain-merge-stale-main-3.md")]) == []   # two guesses: two items
    assert sameitem.clashes(two, [pr(1, "wi-brain-merge-stale-main-2-fixes.md")]) != []
    assert [h[1] for h in sameitem.clashes(two, [pr(1, "wi-brain-merge-stale-main.md")])] == ["wi-brain-merge-stale-main"]
    ids = {"wi-brain-merge-stale-main", "wi-brain-merge-stale-main-2"}   # the graph says they are two items
    assert sameitem.clashes(sameitem.items(["changes/wi-brain-merge-stale-main-2.md"], ids),
                            [pr(1, "wi-brain-merge-stale-main.md")], ids=ids) == []


def test_the_real_gh_payload_reads_what_each_pr_adds():
    prs = {p.number: p for p in _real()}
    assert set(prs) == {487, 488, 490}
    assert set(prs[490].items) == {"wi-brain-tokenguard-prefilter-gaps", "wi-brain-doc-stale-noise"}
    assert prs[490].items["wi-brain-tokenguard-prefilter-gaps"] == (FRAG, True)
    assert prs[490].head == "claude/po6-small-fixes" and prs[490].url.endswith("/pull/490")
    # #487 was recombined on main after #490 merged: its fragment is changed there, no longer added, so it names none
    assert prs[487].items == {}


@pytest.mark.parametrize("text", ["<html>rate limited</html>", "{}", '[{"title": "x"}]',
                                  '[{"number": 1, "files": "a.md"}]'])
def test_garbage_from_gh_is_an_error_never_an_empty_list(text):
    with pytest.raises(sameitem.SameItemError):
        sameitem.parse(text)


def test_gh_missing_failing_slow_or_cut_is_an_error(monkeypatch):
    monkeypatch.setattr(sameitem.shutil, "which", lambda name: None)
    with pytest.raises(sameitem.SameItemError, match="not on the PATH"):
        sameitem.gh_list("ada/lab")
    monkeypatch.setattr(sameitem.shutil, "which", lambda name: "gh")
    answers = iter([subprocess.CompletedProcess([], 1, "", "HTTP 502"),
                    subprocess.TimeoutExpired(["gh"], 3),
                    subprocess.CompletedProcess([], 0, json.dumps([{"number": n} for n in range(sameitem.LIMIT)]), ""),
                    subprocess.CompletedProcess([], 0, FIXTURE.read_text(encoding="utf-8"), "")])

    def run(cmd, **kw):
        assert cmd[:3] == ["gh", "pr", "list"] and "--state" in cmd and kw["timeout"] == 3
        a = next(answers)
        if isinstance(a, BaseException):
            raise a
        return a
    monkeypatch.setattr(sameitem.subprocess, "run", run)
    for match in ("HTTP 502", "did not answer in 3 s", "not read whole"):
        with pytest.raises(sameitem.SameItemError, match=match):
            sameitem.gh_list("ada/lab", timeout=3)
    assert {p.number for p in sameitem.gh_list("ada/lab", timeout=3)} == {487, 488, 490}


def test_clashes_skip_this_pr_its_branch_and_the_one_it_is_stacked_on():
    mine = {"wi-brain-tokenguard-prefilter-gaps": (FRAG, True)}
    prs = _real()
    assert [(p.number, i) for p, i, _ in sameitem.clashes(mine, prs)] == [(490, "wi-brain-tokenguard-prefilter-gaps")]
    assert sameitem.clashes(mine, prs, number=490) == []
    assert sameitem.clashes(mine, prs, head="claude/po6-small-fixes") == []
    assert sameitem.clashes(mine, prs, base="claude/po6-small-fixes") == []   # stacked on #490's branch
    assert sameitem.clashes(mine, prs, number=489, earlier_only=True) == []   # #490 opened after #489
    assert sameitem.clashes(mine, prs, number=491, earlier_only=True) != []
    assert sameitem.clashes({"wi-brain-other": ("changes/wi-brain-other.md", True)}, prs) == []
    reason = sameitem.say(sameitem.clashes(mine, prs), mine)
    assert "#490" in reason and "wi-brain-tokenguard-prefilter-gaps" in reason and "brain claims" in reason


# --- the guard: gh pr create and its siblings ---

@pytest.fixture
def lab(make_repo, tmp_path):
    """A clone of a bare origin, on the branch lot that adds the item's fragment (as #487 did before #490)."""
    origin = git_init(tmp_path / "origin.git", bare=True)
    work = make_repo("work", {"a.txt": "a\n"})
    run_git(work, "remote", "add", "origin", str(origin))
    run_git(work, "push", "-q", "origin", "main")
    run_git(work, "fetch", "-q", "origin")
    run_git(work, "switch", "-q", "-c", "lot")
    make_repo.commit(work, {FRAG: "section: Fixes\n\n- x.\n"})
    return work


@pytest.fixture
def gh(monkeypatch):
    """gh pr list faked: the real payload, each call recorded; ``gh.fail`` makes it raise."""
    calls = []

    def lister(slug, cwd=None, timeout=sameitem.GH_TIMEOUT):
        calls.append(slug)
        if lister.fail:
            raise sameitem.SameItemError(lister.fail)
        return _real()
    lister.fail = ""
    lister.calls = calls
    monkeypatch.setattr(sameitem, "gh_list", lister)
    return lister


def test_gh_pr_create_is_refused_when_an_open_pr_names_the_same_item(lab, gh, tmp_path, monkeypatch):
    _config(tmp_path, monkeypatch)
    reason = bash(lab, 'gh pr create --title "The prefilter" --body x')
    assert reason and "gh pr create refused" in reason and "#490" in reason
    assert "wi-brain-tokenguard-prefilter-gaps" in reason
    assert pwsh(lab, "gh pr create --fill") and bash(lab, "bash -c 'gh pr create --fill'")   # every shell, nested
    assert "gh pr create refused" in bash(lab, "gh pr new --fill")   # create's alias
    assert bash(lab, "gh pr create --fill --base claude/po6-small-fixes") is None   # stacked on #490's branch
    assert bash(lab, "gh pr create --help") is None


def test_the_api_paths_that_open_a_pr_go_through_the_same_door(lab, gh, tmp_path, monkeypatch):
    _config(tmp_path, monkeypatch)
    assert "gh api POST .../pulls refused" in bash(
        lab, "gh api repos/ada/lab/pulls -f title=x -f head=lot -f base=main")
    assert bash(lab, "gh api -X POST '/repos/{owner}/{repo}/pulls' -f head=lot -f base=main")
    assert bash(lab, "gh api repos/ada/lab/pulls -fhead=lot -ftitle=x")   # gh's attached short fields
    assert "cannot read its branch" in bash(lab, "gh api repos/ada/lab/pulls --input pr.json")   # a body: POST, unread
    assert bash(lab, "gh api repos/ada/lab/pulls") is None   # a GET lists them
    reason = bash(lab, "gh api graphql -f query='mutation { createPullRequest(input: {}) { clientMutationId } }'")
    assert reason and "open it with gh pr create" in reason


def test_off_by_default_and_silent_without_a_fragment_or_when_gh_cannot_answer(lab, gh, make_repo, tmp_path,
                                                                                monkeypatch):
    _config(tmp_path, monkeypatch, claims=None)   # claims unset at one seat: off
    assert bash(lab, "gh pr create --fill") is None
    assert bash(lab, "gh api graphql -f query='mutation { createPullRequest(input: {}) { x } }'") is None
    assert gh.calls == []   # nothing read
    _config(tmp_path, monkeypatch, claims="off")
    assert bash(lab, "gh pr create --fill") is None and gh.calls == []
    _config(tmp_path, monkeypatch)
    gh.fail = "HTTP 502"
    assert bash(lab, "gh pr create --fill") is None   # gh down: the gate still stands before the merge
    gh.fail = ""
    run_git(lab, "switch", "-q", "-c", "docs", "main")
    make_repo.commit(lab, {"a.txt": "a, docs\n"})
    calls = len(gh.calls)
    assert bash(lab, "gh pr create --fill") is None and len(gh.calls) == calls   # no fragment: gh not asked


# --- the merge gate and the merger ---

@pytest.fixture
def pr(lab):
    head = run_git(lab, "rev-parse", "HEAD").strip()
    run_git(lab, "push", "-q", "origin", "lot")
    run_git(lab, "fetch", "-q", "origin")
    data = {"number": 491, "state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "headRefName": "lot",
            "headRefOid": head, "baseRefName": "main", "body": "x", "title": "x",
            "statusCheckRollup": [{"__typename": "CheckRun", "name": "t", "status": "COMPLETED",
                                   "conclusion": "SUCCESS"}]}
    review.stamp(head, 0, 0)
    return lab, data


def _gate(repo, data, cfg_data, lister):
    cfg = config.Config(None, Path("."), cfg_data)
    return mergeready.gate(repo, str(data["number"]), "ada/lab", view=lambda *a: dict(data), cfg=cfg, lister=lister)


def test_merge_ready_blocks_the_later_pr_of_one_item_and_lets_the_earlier_through(pr):
    repo, data = pr
    g = _gate(repo, data, ON, lambda slug, cwd: _real())
    same = next(c for c in g.checks if c["check"] == "same-item")
    assert not same["ok"] and "#490" in same["detail"] and not g.ready
    g = _gate(repo, {**data, "number": 489}, ON, lambda slug, cwd: _real())   # opened before #490: it merges first
    assert g.ready, g.checks
    g = _gate(repo, {**data, "baseRefName": "main"}, ON, lambda slug, cwd: [])
    assert g.ready and "no earlier open PR names wi-brain-tokenguard-prefilter-gaps" in str(g.checks)


def test_merge_ready_fails_closed_when_the_open_prs_cannot_be_read_and_is_unchanged_off(pr):
    repo, data = pr

    def down(slug, cwd):
        raise sameitem.SameItemError("gh pr list did not answer in 20 s")
    g = _gate(repo, data, ON, down)
    assert {c["check"] for c in g.blocks} == {"same-item"} and "fail closed" in str(g.blocks)
    g = _gate(repo, data, {}, down)   # claims off: the check is not there, nothing read
    assert g.ready and "same-item" not in [c["check"] for c in g.checks]


def test_the_mergers_gate_is_the_same_door(pr, gh, tmp_path, monkeypatch):
    repo, data = pr
    _config(tmp_path, monkeypatch)
    g = ship.default_gate(repo, 491, "ada/lab", "origin", lambda *a: dict(data))
    assert "same-item" in {c["check"] for c in g.blocks} and gh.calls == ["ada/lab"]

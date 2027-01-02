"""brain merge-ready <pr> (wi-brain-merge-gate): exit 0 or the list of what blocks: open, fresh against the base on
the files the PR touches, merge-check, CI green on the head, the review's stamp, the public check's stamp, nothing
private in the body."""

import json
import os
import subprocess
from pathlib import Path

import pytest
from brain import cli, config, mergeready, review
from conftest import git_init, run_git

GREEN = [{"__typename": "CheckRun", "name": "tests", "status": "COMPLETED", "conclusion": "SUCCESS"},
         {"__typename": "CheckRun", "name": "release-tag", "status": "COMPLETED", "conclusion": "SKIPPED"}]
CFG = config.Config(None, Path("."), {"public": {"deny": {"people": ["Zebulon"]}}})
PUBLIC = config.Config(None, Path("."), {"public": {"repos": ["owner/lab"], "deny": {"people": ["Zebulon"]}}})


@pytest.fixture
def pr(make_repo, tmp_path):
    """A clone of an origin whose PR branch feat changes a.txt; ``pr.view`` is gh pr view's answer for it."""
    origin = git_init(tmp_path / "origin.git", bare=True)
    work = make_repo("work", {"a.txt": "a\n", "b.txt": "b\n"})
    run_git(work, "remote", "add", "origin", str(origin))
    run_git(work, "push", "-q", "origin", "main")
    run_git(work, "switch", "-q", "-c", "feat")
    head = make_repo.commit(work, {"a.txt": "a, changed\n"})
    run_git(work, "push", "-q", "origin", "feat")
    run_git(work, "fetch", "-q", "origin")

    class P:
        repo = work
        data = {"number": 7, "state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "headRefName": "feat",
                "headRefOid": head, "baseRefName": "main", "body": "Adds a line.", "statusCheckRollup": GREEN}

        @staticmethod
        def view(number, slug, cwd=None):
            return dict(P.data)

        @staticmethod
        def on_main(files):
            """A commit pushed to origin's main from another clone."""
            other = make_repo("other-" + "-".join(sorted(files)).replace(".", "_"), {})
            run_git(other, "fetch", "-q", str(origin), "main")
            run_git(other, "reset", "-q", "--hard", "FETCH_HEAD")
            make_repo.commit(other, files)
            run_git(other, "push", "-q", str(origin), "HEAD:main")

    return P


def _gate(p, **kw):
    return mergeready.gate(p.repo, "7", "owner/lab", view=p.view, cfg=CFG, **kw)


def _blocks(g):
    return {c["check"] for c in g.blocks}


def test_a_reviewed_green_fresh_pr_is_ready_and_stamped(pr):
    review.stamp(pr.data["headRefOid"], 2, 2)
    g = _gate(pr)
    assert g.ready, g.checks
    assert [c["check"] for c in g.checks] == ["open", "fresh", "merge-check", "ci", "review", "public", "body", "pins"]
    f = mergeready.stamp(g)
    assert json.loads(f.read_text(encoding="utf-8"))["head"] == pr.data["headRefOid"]


def test_main_moved_under_a_file_the_pr_touches_blocks_and_elsewhere_does_not(pr):
    review.stamp(pr.data["headRefOid"], 0, 0)
    pr.on_main({"b.txt": "b, on main\n"})
    g = _gate(pr)
    assert g.ready, g.checks
    assert "other files only" in g.checks[1]["detail"]
    pr.on_main({"a.txt": "a, on main\n"})
    g = _gate(pr)
    assert _blocks(g) == {"fresh"} and "a.txt" in g.checks[1]["detail"]


def test_ci_running_or_failed_blocks(pr):
    review.stamp(pr.data["headRefOid"], 0, 0)
    pr.data["statusCheckRollup"] = [*GREEN, {"__typename": "CheckRun", "name": "brain (3.12)", "status": "IN_PROGRESS",
                                             "conclusion": ""}]
    g = _gate(pr)
    assert _blocks(g) == {"ci"} and "running: brain (3.12)" in g.checks[3]["detail"]
    pr.data["statusCheckRollup"] = [*GREEN, {"__typename": "StatusContext", "context": "lint", "state": "FAILURE"}]
    assert _blocks(_gate(pr)) == {"ci"}
    pr.data["statusCheckRollup"] = []
    assert _blocks(_gate(pr)) == {"ci"}


def test_no_review_stamp_or_findings_left_open_block(pr):
    assert _blocks(_gate(pr)) == {"review"}
    review.stamp(pr.data["headRefOid"], 3, 1, 1)
    g = _gate(pr)
    assert _blocks(g) == {"review"} and "1 finding(s) left open" in g.checks[4]["detail"]


LOW = "- high correctness fixed: a cut write\n- low tests open: wi-lab-empty-note, an empty note is not tested\n"


def test_an_open_low_filed_as_an_item_does_not_hold_the_merge(pr):
    """wi-brain-mergeready-low-follow-up: only its own line, low, open and naming its item, lets a finding go."""
    head = pr.data["headRefOid"]
    review.stamp(head, 2, 1, note=LOW)
    g = _gate(pr)
    assert g.ready, g.checks
    assert g.checks[4]["detail"] == "reviewed: 2 finding(s), 1 fixed, 1 low filed as follow-up"
    review.stamp(head, 2, 1, note=LOW.replace("wi-lab-empty-note, ", ""))
    g = _gate(pr)
    assert _blocks(g) == {"review"} and g.checks[4]["detail"].startswith("1 finding(s) left open (1 low: file each")
    for severity in ("medium", "high"):
        review.stamp(head, 2, 1, note=LOW.replace("low", severity))
        g = _gate(pr)
        assert _blocks(g) == {"review"} and g.checks[4]["detail"] == "1 finding(s) left open"
    review.stamp(head, 3, 1, note=LOW)   # an open finding the note does not describe: nothing is let go
    g = _gate(pr)
    assert _blocks(g) == {"review"} and g.checks[4]["detail"] == "2 finding(s) left open"


def test_a_filed_low_reads_the_same_by_the_status_of_another_machine(pr, monkeypatch):
    _posted_statuses(monkeypatch, {**SIGNED, "description": "reviewed: 2 finding(s), 1 fixed, 0 contested, 0 open"})
    g = _gate(pr)
    assert g.ready, g.checks
    assert g.checks[4]["detail"] == ("reviewed: 2 finding(s), 1 fixed, 1 low filed as follow-up "
                                     "(GitHub's brain/review status by owner)")


def test_a_draft_a_conflict_or_a_private_name_in_a_public_repos_pr_blocks(pr, monkeypatch):
    review.stamp(pr.data["headRefOid"], 0, 0)
    pr.data.update(isDraft=True)
    g = _gate(pr)
    assert _blocks(g) == {"open"} and "a draft" in g.checks[0]["detail"]
    pr.data.update(isDraft=False, mergeable="CONFLICTING")
    g = _gate(pr)
    assert _blocks(g) == {"open"} and "a conflict" in g.checks[0]["detail"]
    pr.data.update(mergeable="MERGEABLE", body="Asked by Zebulon on his laptop.")
    monkeypatch.setattr(mergeready.public, "stamp_refusal", lambda slug, sha, c: "")   # the head stamped
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC)
    assert _blocks(g) == {"body"} and "body line 1: people term" in g.checks[6]["detail"]
    pr.data.update(body="Fine.", title="For Zebulon")
    assert "title: people term" in mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC).checks[6][
        "detail"]


def test_a_private_repos_pr_body_may_name_its_owner_but_never_holds_a_secret(pr):
    """wi-brain-gate-body-terms-public-only: the public terms are checked in a public repo's PR body only; a secret
    blocks in any repo's."""
    review.stamp(pr.data["headRefOid"], 0, 0)
    pr.data.update(title="For Zebulon", body="Asked by Zebulon on his laptop.")
    g = _gate(pr)   # owner/lab is not in public.repos
    assert g.ready, g.checks
    assert g.checks[6]["detail"] == "no secret (a private repo: names allowed)"
    pr.data.update(body="token ghp_" + "a1B2c3D4e5" * 4)
    g = _gate(pr)
    assert _blocks(g) == {"body"} and "looks like a secret" in g.checks[6]["detail"]


def test_public_rules_that_do_not_load_block_a_public_repos_body_only_and_secrets_are_still_scanned(pr, monkeypatch):
    review.stamp(pr.data["headRefOid"], 0, 0)
    monkeypatch.setattr(mergeready.public, "stamp_refusal", lambda slug, sha, c: "")
    bad = {"deny": {"people": ["Zebulon"]}, "patterns": {"broken": "(unclosed"}}
    pub = config.Config(None, Path("."), {"public": {**bad, "repos": ["owner/lab"]}})
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=pub)
    assert _blocks(g) == {"body"} and "the public rules do not load" in g.checks[6]["detail"]
    private = config.Config(None, Path("."), {"public": bad})
    assert mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=private).ready
    pr.data.update(body="token ghp_" + "a1B2c3D4e5" * 4)
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=private)
    assert _blocks(g) == {"body"} and "looks like a secret" in g.checks[6]["detail"]


def test_a_repo_that_declares_no_ci_blocks_as_local_and_one_that_does_not_stays_blocked(pr):
    """wi-brain-gate-local-checks-no-ci: no check on the head of a repo whose config says it has no CI is a block the
    merger's local checks answer (marked local); a repo that has a CI, or says nothing, still needs a reported check,
    and a no-CI repo's head that reports checks is judged by them."""
    review.stamp(pr.data["headRefOid"], 0, 0)
    pr.data["statusCheckRollup"] = []
    g = _gate(pr)
    assert _blocks(g) == {"ci"} and g.checks[3]["detail"] == "no check reported on the head"
    assert not g.checks[3].get(mergeready.LOCAL)
    cfg = config.Config(None, Path("."), {"merge": {"repos": {"Owner/Lab": {"ci": False}}}})
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=cfg)
    assert _blocks(g) == {"ci"} and g.checks[3][mergeready.LOCAL] is True
    assert "merge.repos.owner/lab.ci is false" in g.checks[3]["detail"] and not g.ready   # merge-ready alone: blocked
    pr.data["statusCheckRollup"] = [{"__typename": "CheckRun", "name": "lint", "status": "COMPLETED",
                                     "conclusion": "FAILURE"}]
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=cfg)
    assert _blocks(g) == {"ci"} and "lint (failure)" in g.checks[3]["detail"] and not g.checks[3].get("local")
    cfg = config.Config(None, Path("."), {"merge": {"repos": {"owner/lab": {"ci": True}}}})
    pr.data["statusCheckRollup"] = []
    assert not mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=cfg).checks[3].get("local")


def test_a_records_or_docs_pr_needs_no_review_stamp_and_a_code_pr_still_does(pr, make_repo):
    """wi-brain-gate-review-scope: every file under merge.repos.<repo>.review_exempt: no stamp asked; one file
    outside: a code PR, the stamp asked (fail closed); no glob: every PR."""
    cfg = config.Config(None, Path("."), {"merge": {"repos": {"owner/lab": {"review_exempt": ["*.txt", "notes/**"]}}}})
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=cfg)   # the PR changes a.txt alone
    assert g.ready, g.checks
    assert g.checks[4]["detail"].startswith("n/a: 1 file(s), each under merge.repos.owner/lab.review_exempt")
    assert _blocks(_gate(pr)) == {"review"}   # the same PR, no exemption configured
    review.stamp(pr.data["headRefOid"], 2, 1)   # a stamp given anyway is judged: its open finding blocks
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=cfg)
    assert _blocks(g) == {"review"} and "1 finding(s) left open" in g.checks[4]["detail"]
    head = make_repo.commit(pr.repo, {"notes/graph/nodes/work.yaml": "x: 1\n", "src/tool.py": "x = 1\n"})
    run_git(pr.repo, "push", "-q", "origin", "feat")
    pr.data["headRefOid"] = head
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=cfg)
    assert _blocks(g) == {"review"} and "no review stamp" in g.checks[4]["detail"]


def test_review_exempt_and_has_ci_read_the_config_fail_closed():
    cfg = config.Config(None, Path("."), {"merge": {"repos": {"a/b": {"review_exempt": ["docs/**", "", 3],
                                                                       "ci": "no"}}}})
    assert mergeready.review_exempt("A/B", cfg, {"docs/x.md", "docs/y/z.md"}).startswith("n/a: 2 file(s)")
    assert mergeready.review_exempt("a/b", cfg, ["docs/x.md", "README.md"]) == ""
    assert mergeready.review_exempt("a/b", cfg, []) == ""   # no file: nothing proves it is no code
    assert mergeready.review_exempt("c/d", cfg, ["docs/x.md"]) == ""
    assert mergeready.has_ci("a/b", cfg) and mergeready.has_ci("c/d", CFG)   # only false says no CI
    bad = config.Config(None, Path("."), {"merge": {"repos": ["a/b"]}})
    assert mergeready.repo_settings("a/b", bad) == {} and mergeready.has_ci("a/b", bad)


def test_a_public_repo_needs_the_public_checks_stamp(pr, monkeypatch):
    review.stamp(pr.data["headRefOid"], 0, 0)
    cfg = config.Config(None, Path("."), {"public": {"repos": ["owner/lab"]}})
    ran = []
    monkeypatch.setattr(mergeready.public, "check_head", lambda *a: ran.append(a) or ("1 finding(s): x", ""))
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=cfg)
    assert _blocks(g) == {"public"} and "the check run here on its commits beyond main: 1 finding(s)" in \
        g.checks[5]["detail"]
    assert ran[0][3] == "refs/remotes/origin/main"   # the base as a full ref: no tag or branch named origin/main
    monkeypatch.setattr(mergeready.public, "stamp_refusal", lambda slug, sha, c: "")   # a valid stamp
    assert mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=cfg).ready and len(ran) == 1


def _worktrees(repo):
    return [x for x in run_git(repo, "worktree", "list", "--porcelain").splitlines() if x.startswith("worktree ")]


def _pushed_commits(pr, *changes):
    """Commits on feat, pushed (a PR's commits are on its remote before any merger reads them); the new head."""
    run_git(pr.repo, "switch", "-q", "feat")
    for files in changes:
        for rel, text in files.items():
            if text is None:
                (pr.repo / rel).unlink()
            elif isinstance(text, bytes):
                (pr.repo / rel).parent.mkdir(parents=True, exist_ok=True)
                (pr.repo / rel).write_bytes(text)
            else:
                (pr.repo / rel).parent.mkdir(parents=True, exist_ok=True)
                (pr.repo / rel).write_text(text, encoding="utf-8")
        run_git(pr.repo, "add", "-A")
        run_git(pr.repo, "commit", "-q", "-m", "a change")
    run_git(pr.repo, "push", "-q", "origin", "feat")
    run_git(pr.repo, "fetch", "-q", "origin")
    head = run_git(pr.repo, "rev-parse", "HEAD").strip()
    pr.data["headRefOid"] = head
    review.stamp(head, 0, 0)
    return head


def test_a_public_head_stamped_on_another_machine_is_checked_here_and_stamped(pr):
    """wi-brain-ship-stamps-across-machines: a stamp is one machine's file; the merger holding none runs the check
    itself on the head, its commits beyond the base only (already pushed: the manual check's range would read none),
    in a scratch worktree it removes, and stamps it here when green."""
    head = pr.data["headRefOid"]
    review.stamp(head, 0, 0)
    assert mergeready.public.stamp_refusal("owner/lab", head, PUBLIC)   # no stamp on this machine
    before = _worktrees(pr.repo)
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC)
    assert g.ready, g.checks
    assert g.checks[5]["detail"].startswith("checked here and stamped (no valid stamp of this machine)")
    assert mergeready.public.stamp_refusal("owner/lab", head, PUBLIC) == ""   # the push guard's question too
    rec = json.loads(mergeready.public.stamp_path("owner/lab", head).read_text(encoding="utf-8"))
    assert rec["commits"] == 1   # feat's one commit: not main's, not none
    assert _worktrees(pr.repo) == before   # the scratch worktree is gone
    assert mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC).checks[5]["detail"] == \
        "the head is stamped"   # the stamp written here answers the next gate


def test_a_pushed_private_line_removed_from_the_tree_still_blocks_when_checked_here(pr):
    head = _pushed_commits(pr, {"c.txt": "Zebulon wrote this\n"}, {"c.txt": None})
    before = _worktrees(pr.repo)
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC)
    assert _blocks(g) == {"public"}, g.checks
    assert "the check run here on its commits beyond main: 1 finding(s): " in g.checks[5]["detail"]
    assert "c.txt:1: denied" in g.checks[5]["detail"]
    assert mergeready.public.stamp_refusal("owner/lab", head, PUBLIC)   # nothing stamped
    assert _worktrees(pr.repo) == before


def test_the_prs_attributes_hide_no_line_of_its_history_from_the_check_run_here(pr):
    """A PR that adds a private line, then removes it and marks the file -diff: git log -p would say « Binary files
    differ »; the check run here reads every patch as text."""
    _pushed_commits(pr, {"c.txt": "Zebulon wrote this\n"}, {"c.txt": None, ".gitattributes": "*.txt -diff\n"})
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC)
    assert _blocks(g) == {"public"} and "c.txt:1: denied" in g.checks[5]["detail"], g.checks


POINTER = ("version https://git-lfs.github.com/spec/v1\n"
           "oid sha256:4d7a214614ab2935c943f9e0ff69d22eadbb8f32b1258daaa5e2ca24d17e2393\nsize 12345\n")
POINTER2 = POINTER.replace("4d7a", "5e8b")
BASE = "refs/remotes/origin/main"


def _git_240() -> bool:
    """``git check-attr --source`` (git 2.40), which names the files an attribute covers, runs here."""
    import re
    import subprocess
    said = re.search(r"(\d+)\.(\d+)", subprocess.run(["git", "--version"], capture_output=True, text=True).stdout)
    return said is None or (int(said[1]), int(said[2])) >= (2, 40)


needs_git_240 = pytest.mark.skipif(not _git_240(), reason="names files with git check-attr --source: git 2.40")


@needs_git_240
def test_an_lfs_file_is_never_stamped_by_the_check_run_here_and_the_merger_is_named(pr, monkeypatch):
    """The scratch skips the LFS smudge: an LFS file's content is on a server the merger never calls, so the check
    would read its pointer only and stamp a private text green. Its attribute in the tree refuses; only a stamp made
    on the merger counts, so the why names it (the repo's own merger first), and says what that stamp skips; nothing
    is stamped and the worktree is gone."""
    monkeypatch.setenv("BRAIN_MACHINE", "the-merger")
    head = _pushed_commits(pr, {".gitattributes": "*.bin filter=lfs diff=lfs merge=lfs -text\n", "x.bin": POINTER})
    before = _worktrees(pr.repo)
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC)
    assert _blocks(g) == {"public"}, g.checks
    detail = g.checks[5]["detail"]
    assert "1 LFS file(s) in the head: x.bin: the check reads their pointers only, so the owner decides" in detail
    assert "on the merger (the-merger)" in detail and "git lfs pull" in detail and "only in the" not in detail
    assert "text files under 1 MB with their LFS content, and the PR's commits with the pointers only" in detail
    assert mergeready.public.stamp_refusal("owner/lab", head, PUBLIC)   # nothing stamped
    assert _worktrees(pr.repo) == before
    central = config.Config(None, Path("."), {**PUBLIC.data, "merge": {"merger": "central-box"}})
    assert "on the merger (central-box)" in mergeready.public._lfs_refusal(["x.bin"], [], central, "owner/lab", BASE)
    own = config.Config(None, Path("."), {**PUBLIC.data, "merge": {"merger": "central-box",
                                                                   "repos": {"owner/lab": {"merger": "repo-box"}}}})
    assert "on the merger (repo-box)" in mergeready.public._lfs_refusal(["x.bin"], [], own, "owner/lab", "main")


@needs_git_240
def test_lfs_objects_only_in_the_prs_history_refuse_as_no_check_reads_them(pr):
    """The coordinator's case: a commit adds the attribute and pointers (one canonical, one after a no-break space,
    one past git-lfs's 1024 bytes) and a file no pointer at all, under the attribute (a checkout converts it before
    git-lfs reads it); the next commit removes them all. No stamp holds a commit's LFS object: the PR's branch must be
    rebuilt without them."""
    padded = POINTER + " " * 1100 + "X"   # git-lfs reads 1024 bytes and trims: a pointer; the blob is 1245 bytes
    _pushed_commits(pr, {".gitattributes": "*.bin filter=lfs\n", "a.bin": POINTER, "b.bin": "\u00a0" + POINTER,
                         "c.bin": padded, "d.bin": "not a pointer as stored\n"},
                    {".gitattributes": None, "a.bin": None, "b.bin": None, "c.bin": None, "d.bin": None})
    tree, history = mergeready.public.lfs_files(pr.repo, BASE)
    assert tree == [] and sorted(history) == ["a.bin", "b.bin", "c.bin", "d.bin"], (tree, history)
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC)
    detail = g.checks[5]["detail"]
    assert _blocks(g) == {"public"} and "4 LFS object(s) only in the PR's history: " in detail, g.checks
    assert "(and 1 more): no check reads" in detail and "commits added on top never clear it" in detail
    assert "rebuilt without the commits that add them (a new branch from main, a new PR)" in detail
    assert "in the head" not in detail


@needs_git_240
def test_a_history_lfs_object_at_a_path_the_head_holds_is_named_with_its_blob(pr):
    """x.bin's first pointer is replaced by a second: the head holds the second, the history still the first, whose
    content no check reads; both are listed, the history's with its blob's short sha."""
    _pushed_commits(pr, {".gitattributes": "*.bin filter=lfs\n", "x.bin": POINTER}, {"x.bin": POINTER2})
    old = run_git(pr.repo, "rev-parse", "HEAD~1:x.bin").strip()
    assert mergeready.public.lfs_files(pr.repo, BASE) == (["x.bin"], [f"x.bin@{old[:8]}"])


def test_the_refusal_lists_three_names_then_a_count_and_joins_both_kinds(pr):
    refusal = mergeready.public._lfs_refusal
    assert ": a, b, c: the check" in refusal(["a", "b", "c"], [], PUBLIC, "owner/lab", "main")
    assert ": a, b, c (and 1 more): the check" in refusal(["a", "b", "c", "d"], [], PUBLIC, "owner/lab", "main")
    both = refusal(["x.bin"], ["y.bin"], PUBLIC, "owner/lab", "main")
    assert "1 LFS file(s) in the head: x.bin" in both and "; 1 LFS object(s) only in the PR's history: y.bin" in both


def test_the_refusal_names_a_base_branch_whose_name_holds_a_slash(pr, monkeypatch):
    monkeypatch.setattr(mergeready.public, "lfs_files", lambda scratch, base: ([], ["y.bin"]))
    run_git(pr.repo, "update-ref", "refs/remotes/origin/release/1.0", BASE)
    why, _ = mergeready.public.check_head(pr.repo, "owner/lab", pr.data["headRefOid"],
                                          "refs/remotes/origin/release/1.0", "", PUBLIC, "origin")
    assert "a new branch from release/1.0, a new PR" in why, why


def test_a_pointer_without_its_attribute_in_the_tree_is_a_file_of_the_head(pr):
    """A pointer blob the head still holds counts as the head's file, in a subfolder too, whatever the attributes say
    (a later attribute, or a clone's, smudges it)."""
    _pushed_commits(pr, {"y.dat": POINTER, "sub/z.dat": POINTER2})
    assert mergeready.public.lfs_files(pr.repo, BASE) == (["sub/z.dat", "y.dat"], [])


@needs_git_240
def test_an_attribute_a_case_insensitive_clone_matches_is_an_lfs_file(pr):
    """*.DAT matches x.dat in a clone on a case-insensitive file system (core.ignorecase): the filter applies there."""
    _pushed_commits(pr, {".gitattributes": "*.DAT filter=lfs\n", "x.dat": "plain\n"})
    assert mergeready.public.lfs_files(pr.repo, BASE) == (["x.dat"], [])


def test_lfs_files_never_takes_a_quoted_pointer_and_fails_closed(pr):
    """A text that merely quotes the pointer's first words is no pointer; git failing refuses."""
    run_git(pr.repo, "switch", "-q", "feat")
    (pr.repo / "note.txt").write_text("a pointer reads: version https://git-lfs.github.com/spec/v1\n",
                                      encoding="utf-8")
    run_git(pr.repo, "add", "-A")
    run_git(pr.repo, "commit", "-q", "-m", "a note")
    assert mergeready.public.lfs_files(pr.repo, BASE) == ([], [])
    with pytest.raises(mergeready.public.PublicError):
        mergeready.public.lfs_files(pr.repo, "refs/remotes/origin/no-such-base")


UNTOLD = " (names filter and lfs: its files not all told here)"


def test_the_merger_checkouts_own_attributes_never_hide_a_prs_lfs_file(pr):
    """info/attributes outranks every .gitattributes here, never in a clone: the decision reads the PR's attribute
    files themselves, so a merger's ``* -filter`` changes nothing."""
    _pushed_commits(pr, {".gitattributes": "*.dat filter=lfs\n", "x.dat": "plain\n"})
    (pr.repo / ".git" / "info").mkdir(exist_ok=True)
    (pr.repo / ".git" / "info" / "attributes").write_text("* -filter\n[attr]x -filter\n", encoding="utf-8")
    tree, history = mergeready.public.lfs_files(pr.repo, BASE)
    assert tree and history == [], tree


@needs_git_240
def test_a_base_file_a_pr_puts_under_lfs_is_refused_in_the_head_and_in_the_history(pr):
    """b.txt is the base's: a PR's attribute alone makes a clone smudge it. In the head, check-attr names it; an
    attribute only in the history (removed after) names no new file there, so the attribute file itself is named."""
    _pushed_commits(pr, {".gitattributes": "b.txt filter=lfs\n"})
    assert mergeready.public.lfs_files(pr.repo, BASE) == (["b.txt"], [])
    first = run_git(pr.repo, "rev-parse", "HEAD").strip()
    _pushed_commits(pr, {".gitattributes": None})
    assert mergeready.public.lfs_files(pr.repo, BASE) == ([], [f".gitattributes@{first[:8]}" + UNTOLD])


def test_an_attribute_file_git_cannot_read_here_still_refuses(pr):
    """A UTF-16 .gitattributes, a ``Docs/`` folder's for ``docs/x.dat`` (one folder on a case-insensitive file
    system), a ``.GitAttributes``: check-attr here sees no filter, a clone may; the bytes name it, so it refuses, the
    attribute file named."""
    _index_commit(pr, {".gitattributes": "*.dat filter=lfs\n".encode("utf-16"), "x.dat": b"plain\n"})
    assert mergeready.public.lfs_files(pr.repo, BASE) == ([".gitattributes" + UNTOLD], [])
    _index_commit(pr, {".gitattributes": None, "Docs/.gitattributes": b"*.dat filter=lfs\n",
                       "docs/x.dat": b"plain\n"})
    tree, _ = mergeready.public.lfs_files(pr.repo, BASE)
    assert tree == ["Docs/.gitattributes" + UNTOLD], tree
    _index_commit(pr, {"Docs/.gitattributes": None, ".GitAttributes": b"* filter=lfs\n"})
    tree, _ = mergeready.public.lfs_files(pr.repo, BASE)
    assert tree == [".GitAttributes" + UNTOLD], tree


def _index_commit(pr, files):
    """A commit on feat made in the index alone (names a case-insensitive file system would merge stay apart)."""
    run_git(pr.repo, "switch", "-q", "feat")
    for rel, data in files.items():
        if data is None:
            run_git(pr.repo, "update-index", "--force-remove", rel)
            continue
        data, mode = data if isinstance(data, tuple) else (data, "100644")
        blob = pr.repo.parent / "blob.tmp"
        blob.write_bytes(data)
        sha = run_git(pr.repo, "hash-object", "-w", "--no-filters", str(blob)).strip()
        run_git(pr.repo, "update-index", "--add", "--cacheinfo", f"{mode},{sha},{rel}")
    run_git(pr.repo, "commit", "-q", "-m", "an index change")
    return run_git(pr.repo, "rev-parse", "HEAD").strip()


ENCODED = " (names an encoding: what a checkout makes of the files is not told here)"


def _utf16_disguise(text):
    """``text``'s ASCII read as UTF-16LE, stored as UTF-8: no ASCII left, and a checkout that encodes it back to
    UTF-16LE writes ``text``."""
    raw = text.encode("ascii") + (b" " if len(text) % 2 else b"")
    return raw.decode("utf-16-le").encode("utf-8")


def test_an_encoding_that_turns_bytes_into_an_lfs_attribute_or_pointer_refuses(pr):
    """r8-bypass-1: the root file only re-encodes SUB/.GITATTRIBUTES, whose blob holds no ASCII; a checkout writes
    '*.bin filter=lfs working-tree-encoding=UTF-16LE' there (read from the worktree where the index misses, a folder
    differing by case), and sub/x.bin becomes a pointer. The one file git reads as it is names an encoding: it
    refuses."""
    head = _index_commit(pr, {
        ".gitattributes": b"SUB/.GITATTRIBUTES working-tree-encoding=UTF-16LE\n",
        "SUB/.GITATTRIBUTES": _utf16_disguise("\n*.bin filter=lfs working-tree-encoding=UTF-16LE\n"),
        "sub/x.bin": _utf16_disguise(POINTER)})
    blob = subprocess.run(["git", "-C", str(pr.repo), "cat-file", "blob", "HEAD:sub/x.bin"], capture_output=True,
                          check=True).stdout   # bytes: no locale decodes them
    assert not mergeready.public.lfs_pointer(blob)
    assert mergeready.public.lfs_files(pr.repo, BASE) == ([".gitattributes" + ENCODED], [])
    _index_commit(pr, {".gitattributes": None, "SUB/.GITATTRIBUTES": None, "sub/x.bin": None})
    assert mergeready.public.lfs_files(pr.repo, BASE) == ([], [f".gitattributes@{head[:8]}" + ENCODED])


@needs_git_240
def test_a_history_attribute_file_git_cannot_read_is_named_even_when_another_tells_head_files(pr):
    """r8-robust-2: c1's sub/.git\u200cattributes (a name git never reads, a checkout on HFS+ may) puts sub/z under
    lfs; c1's .gitattributes tells a.bin, a file of the head. The odd file is named in the history all the same; a
    .gitattributes git reads whose files the head holds adds nothing there."""
    odd = "sub/.git\u200cattributes"
    c1 = _index_commit(pr, {".gitattributes": b"*.bin filter=lfs\n", "a.bin": b"plain\n",
                            odd: b"* filter=lfs\n", "sub/z": b"private\n"})
    _index_commit(pr, {odd: None, "sub/z": None})
    assert mergeready.public.lfs_files(pr.repo, BASE) == (["a.bin"], [f"{odd}@{c1[:8]}" + UNTOLD])
    _index_commit(pr, {".gitattributes": b"*.bin filter=lfs diff=lfs\n"})
    assert mergeready.public.lfs_files(pr.repo, BASE) == (["a.bin"], [f"{odd}@{c1[:8]}" + UNTOLD])
    _index_commit(pr, {"sub/.gitattributes": "* filter=lfs\n".encode("utf-16"), "sub/y": b"private\n"})
    tree, _ = mergeready.public.lfs_files(pr.repo, BASE)   # git names a.bin, never the UTF-16 file's own
    assert tree == ["a.bin", "sub/.gitattributes" + UNTOLD], tree


def test_an_attribute_file_in_many_commits_is_named_at_the_newest_and_each_tree_read_once(pr, monkeypatch):
    """The same .gitattributes in c1 and c2, gone in c3: named at c2. Thirty empty commits share one tree: it is
    listed once (memory and time follow the trees, not the commits)."""
    _index_commit(pr, {".gitattributes": b"b.txt filter=lfs\n"})
    c2 = _index_commit(pr, {"y.txt": b"plain\n"})
    _index_commit(pr, {".gitattributes": None})
    assert mergeready.public.lfs_files(pr.repo, BASE) == ([], [f".gitattributes@{c2[:8]}" + UNTOLD])
    for _ in range(30):
        run_git(pr.repo, "commit", "-q", "--allow-empty", "-m", "empty")
    reads = []
    real = mergeready.public._tree_blobs
    monkeypatch.setattr(mergeready.public, "_tree_blobs", lambda repo, t: reads.append(t) or real(repo, t))
    mergeready.public.lfs_files(pr.repo, BASE)
    assert len(set(reads)) == 6 and max(map(reads.count, reads)) <= 2, reads   # HEAD, the base, 4 trees, a flagged one twice


@needs_git_240
def test_what_check_attr_says_beyond_lfs_and_an_executable_attribute_file(pr, monkeypatch):
    """-filter names no file; an executable .gitattributes is no link; a check-attr failing otherwise than git's own
    error is never taken for an old git."""
    _index_commit(pr, {".gitattributes": b"*.dat filter=lfs\n*.txt -filter\n", "x.dat": b"plain\n"})
    assert mergeready.public.lfs_files(pr.repo, BASE) == (["x.dat"], [])
    _index_commit(pr, {".gitattributes": (b"*.txt text\n", "100755"), "x.dat": None})
    assert mergeready.public.lfs_files(pr.repo, BASE) == ([], ["x.dat"])   # the history's, not the head's
    _index_commit(pr, {".gitattributes": b"*.dat filter=lfs\n"})

    def broken(repo, paths, source):
        raise OSError("no git")
    monkeypatch.setattr(mergeready.public, "_attr_lfs", broken)
    with pytest.raises(OSError):
        mergeready.public.lfs_files(pr.repo, BASE)


def test_a_history_object_behind_an_attribute_file_the_head_keeps_is_still_the_historys(pr):
    """r9-bypass-1: c adds SUB/.GITATTRIBUTES (a name check-attr never reads here) and sub/x.bin, which a checkout
    turns into a pointer; the head drops sub/x.bin only. Its object is the history's: named there, not only in the
    head's line."""
    attr = b"*.bin filter=lfs working-tree-encoding=UTF-16LE\n"
    c = _index_commit(pr, {"SUB/.GITATTRIBUTES": attr, "sub/x.bin": _utf16_disguise(POINTER)})
    _index_commit(pr, {"sub/x.bin": None})
    assert mergeready.public.lfs_files(pr.repo, BASE) == (["SUB/.GITATTRIBUTES" + ENCODED],
                                                          [f"SUB/.GITATTRIBUTES@{c[:8]}" + ENCODED])


@needs_git_240
def test_attribute_files_check_attr_reads_otherwise_than_a_clone_are_named_beside_what_it_tells(pr):
    """r9-robust-docs-1: git names a.bin, so the attribute files would go unnamed: a folder's .gitattributes whose
    files sit in a folder differing by case (one folder on a case-insensitive file system), a top one whose line git
    2.39 and later skip (older ones apply it), and a symbolic link of that name."""
    long = b"*.bin filter=lfs\ny" + b" " * mergeready.public.ATTR_LINE + b"filter=lfs\n"
    _index_commit(pr, {".gitattributes": long, "a.bin": b"plain\n", "SUB/.gitattributes": b"x filter=lfs\n",
                       "sub/x": b"private\n", "y": b"private\n", "z/.gitattributes": (b"elsewhere", "120000")})
    tree, history = mergeready.public.lfs_files(pr.repo, BASE)
    assert tree == ["a.bin", ".gitattributes" + UNTOLD, "SUB/.gitattributes" + UNTOLD,
                    "z/.gitattributes (a symbolic link)"] and history == [], tree
    _index_commit(pr, {".gitattributes": (b"elsewhere", "120000"), "SUB/.gitattributes": None,
                       "sub/.gitattributes": b"x filter=lfs\n", "z/.gitattributes": None})
    tree, _ = mergeready.public.lfs_files(pr.repo, BASE)   # a top link beside a folder's file git reads
    assert tree == ["sub/x", ".gitattributes (a symbolic link)", "sub/.gitattributes" + UNTOLD], tree


def test_a_flagged_tree_many_commits_share_is_read_twice_and_named_at_the_newest(pr, monkeypatch):
    _index_commit(pr, {".gitattributes": b"b.txt filter=lfs\n"})
    for _ in range(5):
        run_git(pr.repo, "commit", "-q", "--allow-empty", "-m", "empty")
    newest = run_git(pr.repo, "rev-parse", "HEAD").strip()
    _index_commit(pr, {".gitattributes": None})
    reads = []
    real = mergeready.public._tree_blobs
    monkeypatch.setattr(mergeready.public, "_tree_blobs", lambda repo, t: reads.append(t) or real(repo, t))
    assert mergeready.public.lfs_files(pr.repo, BASE) == ([], [f".gitattributes@{newest[:8]}" + UNTOLD])
    assert max(map(reads.count, reads)) <= 2, reads


@pytest.mark.parametrize("out", [b"commit abc\n", b"tree abc def\n"])
def test_a_rev_list_answer_out_of_shape_fails_closed(pr, monkeypatch, out):
    monkeypatch.setattr(mergeready.public, "_git_out", lambda repo, *args: out)
    with pytest.raises(mergeready.public.PublicError, match="rev-list --format"):
        mergeready.public._commit_trees(pr.repo, BASE)


def test_a_stacked_pr_checked_against_its_parent_branch_is_checked_again_once_retargeted(pr):
    """M2 of the delta review of 8333dacc: feat holds a private line (added, then removed); feat-b, stacked on it,
    is checked against feat and stamped. Retargeted to main, its stamp read none of feat's commits: it is checked
    again, against main, and blocks."""
    _pushed_commits(pr, {"c.txt": "Zebulon wrote this\n"}, {"c.txt": None})
    run_git(pr.repo, "switch", "-q", "-c", "feat-b")
    (pr.repo / "d.txt").write_text("plain\n", encoding="utf-8")
    run_git(pr.repo, "add", "-A")
    run_git(pr.repo, "commit", "-q", "-m", "stacked")
    run_git(pr.repo, "push", "-q", "origin", "feat-b")
    run_git(pr.repo, "fetch", "-q", "origin")
    head = run_git(pr.repo, "rev-parse", "HEAD").strip()
    pr.data.update(headRefName="feat-b", headRefOid=head, baseRefName="feat")
    review.stamp(head, 0, 0)
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC)
    assert "public" not in _blocks(g) and "checked here and stamped" in g.checks[5]["detail"], g.checks
    pr.data["baseRefName"] = "main"
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC)
    detail = g.checks[5]["detail"]
    assert _blocks(g) == {"public"} and "was stamped by a check against another base" in detail, g.checks
    assert "c.txt:1: denied" in detail


def _stamped(head, **extra):
    """A stamp of ``head`` on this machine, valid for the push guard under PUBLIC, with ``extra``."""
    public = mergeready.public
    f = public.stamp_path("owner/lab", head)
    f.parent.mkdir(parents=True, exist_ok=True)
    key = public.stamp_key(PUBLIC, public.gitleaks_exe() is not None)
    f.write_text(json.dumps({"v": public.STAMP_V, "key": key, **extra}), encoding="utf-8")
    return f


def _sha(pr, rev):
    return run_git(pr.repo, "rev-parse", rev).strip()


def test_the_stamp_answers_when_its_range_holds_every_commit_of_the_pr(pr):
    """wi-brain-public-stamp-says-its-range: the commits of the head its base holds were not read; none of them may be
    the PR's (beyond the PR's base)."""
    parent = _pushed_commits(pr, {"c.txt": "plain\n"})
    pr.on_main({"m.txt": "main moves on\n"})
    old = _sha(pr, BASE)
    run_git(pr.repo, "fetch", "-q", "origin")
    head = _pushed_commits(pr, {"d.txt": "plain\n"})
    assert old != _sha(pr, BASE)

    def refusal(ref=BASE, **extra):
        _stamped(head, **extra)
        return mergeready.public.base_refusal(pr.repo, "owner/lab", head, ref)
    assert refusal(base="") == ""   # the whole history
    assert refusal(base=old) == ""   # a strict ancestor of the base as it is now
    assert refusal(base=_sha(pr, BASE)) == ""   # the base itself, which the head has not merged
    assert refusal("refs/remotes/origin/feat", base=old) == ""   # an empty PR: nothing left unread
    run_git(pr.repo, "update-ref", "refs/remotes/origin/parent", parent)
    assert refusal("refs/remotes/origin/parent", base=old) == ""   # stacked: main's side read it all, and more
    why = refusal(base=parent)
    assert "was stamped by a check against another base" in why and "2 commit(s) beyond main were not read" in why, why
    assert "does not say which commits it read" in refusal()   # a manual check's stamp before it said its range
    assert "cannot be read" in refusal(base="main; rm -rf /") and "cannot be read" in refusal(base=0)
    assert "git cannot compare" in refusal(base="0" * 40)
    f = _stamped(head)
    f.write_text("{", encoding="utf-8")
    assert "unreadable" in mergeready.public.base_refusal(pr.repo, "owner/lab", head, BASE)
    f.unlink()
    assert mergeready.public.base_refusal(pr.repo, "owner/lab", head, BASE) == ""   # none: stamp_refusal says so


def test_the_stamps_refusal_names_the_whole_base_branch(pr):
    head = _pushed_commits(pr, {"c.txt": "plain\n"})
    _stamped(head, base=head)
    for remote in ("origin", "up/stream"):
        ref = f"refs/remotes/{remote}/release/1.0"
        run_git(pr.repo, "update-ref", ref, BASE)
        why = mergeready.public.base_refusal(pr.repo, "owner/lab", head, ref, remote)
        assert "beyond release/1.0 were not read" in why, why


def test_a_git_that_does_not_answer_on_the_stamps_base_is_a_refusal_never_a_traceback(pr, monkeypatch):
    head = _pushed_commits(pr, {"c.txt": "plain\n"})
    _stamped(head, base=_sha(pr, BASE))

    def slow(*a, **kw):
        raise subprocess.TimeoutExpired(["git", "merge-base"], 60)
    monkeypatch.setattr(mergeready.public, "_git", slow)
    why = mergeready.public.base_refusal(pr.repo, "owner/lab", head, BASE)
    assert "git cannot compare" in why and "TimeoutExpired" in why


def test_a_base_git_cannot_count_from_or_a_stamp_nested_too_deep_refuses(pr):
    head = _pushed_commits(pr, {"c.txt": "plain\n"})
    f = _stamped(head, base=_sha(pr, BASE))
    why = mergeready.public.base_refusal(pr.repo, "owner/lab", head, "refs/remotes/origin/gone")
    assert "git cannot compare with gone here (PublicError)" in why   # merge-base answers, rev-list fails
    f.write_text("[" * 200000 + "]" * 200000, encoding="utf-8")
    assert "unreadable stamp (RecursionError)" in mergeready.public.base_refusal(pr.repo, "owner/lab", head, BASE)


def test_every_merge_base_of_a_criss_cross_counts(pr):
    """The head and the stamp's base each merged the same two branches: both are commits the check left out, and only
    one of them is in the PR's base, whichever it is."""
    root, tree = _sha(pr, BASE), _sha(pr, f"{BASE}^{{tree}}")

    def commit(msg, *parents):
        return run_git(pr.repo, "commit-tree", tree, "-m", msg, *(a for p in parents for a in ("-p", p))).strip()
    x, y = commit("x", root), commit("y", root)
    head, old = commit("the head", x, y), commit("the stamp's base", y, x)
    assert set(run_git(pr.repo, "merge-base", "--all", head, old).split()) == {x, y}
    _stamped(head, base=old)
    for name, sha in (("x", x), ("y", y)):
        run_git(pr.repo, "update-ref", f"refs/remotes/origin/{name}", sha)
        why = mergeready.public.base_refusal(pr.repo, "owner/lab", head, f"refs/remotes/origin/{name}")
        assert f"1 commit(s) beyond {name} were not read" in why, why


def test_a_shallow_clone_neither_stamps_nor_takes_a_stamp_that_names_a_base(pr, tmp_path):
    """Its history is cut, so what the head shares with a base cannot be told there: the gate refuses and says why."""
    public = mergeready.public
    _pushed_commits(pr, {"c.txt": "Zebulon wrote this\n"}, {"c.txt": None}, {"d.txt": "plain\n"})
    head = _pushed_commits(pr, {"e.txt": "plain\n"})
    url = Path(run_git(pr.repo, "remote", "get-url", "origin").strip()).as_uri()
    shallow = tmp_path / "shallow"
    run_git(tmp_path, "clone", "-q", "--depth", "1", "--no-single-branch", "-b", "feat", url, str(shallow))
    _stamped(head, base=_sha(pr, "HEAD~1"))
    assert "a shallow clone" in public.base_refusal(shallow, "owner/lab", head, BASE)
    _stamped(head, base="")
    assert public.base_refusal(shallow, "owner/lab", head, BASE) == ""   # the whole history: nothing to compare
    public.stamp_path("owner/lab", head).unlink()
    why, _ = public.check_head(shallow, "owner/lab", head, BASE, "", PUBLIC)
    assert "a shallow clone" in why and "git fetch --unshallow" in why, why
    assert public.stamp_refusal("owner/lab", head, PUBLIC)


def test_a_stamp_that_does_not_say_its_range_never_answers_for_a_pushed_head(pr):
    """What brain check --public --history wrote on a head already pushed: it had read no commit."""
    head = _pushed_commits(pr, {"c.txt": "Zebulon wrote this\n"}, {"c.txt": None})
    _stamped(head, commits=0)
    assert mergeready.public.stamp_refusal("owner/lab", head, PUBLIC) == ""
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC)
    assert _blocks(g) == {"public"} and "c.txt:1: denied" in g.checks[5]["detail"], g.checks


def test_a_manual_check_of_a_pushed_head_reads_its_commits_and_its_stamp_answers_the_gate(pr):
    public = mergeready.public
    _pushed_commits(pr, {"c.txt": "Zebulon wrote this\n"}, {"c.txt": None})
    data = public.check(pr.repo, PUBLIC, history=True, slug="owner/lab", pr_body="")
    assert data["commits"] == 3 and [f["path"] for f in data["findings"]] == ["c.txt"]
    assert public.stamp(data, PUBLIC) is None
    run_git(pr.repo, "reset", "-q", "--hard", "HEAD~2")
    head = _sha(pr, "HEAD")
    pr.data["headRefOid"] = head
    data = public.check(pr.repo, PUBLIC, history=True, slug="owner/lab", pr_body="")
    assert data["commits"] == 1 and public.stamp(data, PUBLIC)
    review.stamp(head, 0, 0)
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC)
    assert g.ready and g.checks[5]["detail"] == "the head is stamped", g.checks


def test_a_caught_up_stacked_head_is_read_whole_not_its_merge_commit_alone(pr):
    """The check brain ship runs on a head it caught up with its base, before the push: every other commit of it is on
    the remote. Its stamp must not answer, once the PR is retargeted to main, for a parent's commit nobody read."""
    public = mergeready.public
    _pushed_commits(pr, {"c.txt": "Zebulon wrote this\n"}, {"c.txt": None})
    run_git(pr.repo, "switch", "-q", "-c", "feat-b", "HEAD")
    (pr.repo / "d.txt").write_text("plain\n", encoding="utf-8")
    run_git(pr.repo, "add", "-A")
    run_git(pr.repo, "commit", "-q", "-m", "stacked")
    run_git(pr.repo, "push", "-q", "origin", "feat-b")
    _pushed_commits(pr, {"e.txt": "plain\n"})   # the parent moves on
    run_git(pr.repo, "switch", "-q", "feat-b")
    run_git(pr.repo, "merge", "-q", "--no-edit", "origin/feat")   # the catch-up, not pushed yet
    data = public.check(pr.repo, PUBLIC, history=True, slug="owner/lab", pr_body="")
    assert data["base"] == _sha(pr, BASE) and [f["path"] for f in data["findings"]] == ["c.txt"]
    assert public.stamp(data, PUBLIC) is None


def test_a_type_check_git_fails_never_lets_a_pointer_through(pr, monkeypatch):
    """M3: git cat-file --batch-check failing (its answer empty) would leave every blob unread: it raises."""
    _pushed_commits(pr, {"x.bin": POINTER})
    real = subprocess.run

    def failing(args, *a, **k):
        if any(str(x).startswith("--batch-check") for x in args):
            return subprocess.CompletedProcess(args, 128, b"", b"fatal: broken")
        return real(args, *a, **k)
    monkeypatch.setattr(mergeready.public.subprocess, "run", failing)
    with pytest.raises(mergeready.public.PublicError, match="broken"):
        mergeready.public.lfs_files(pr.repo, BASE)


def test_the_scratch_checkout_runs_no_hook_and_no_lfs_smudge_of_the_merger(pr, tmp_path):
    """M4: the scratch's checkout of a PR head runs none of the merger checkout's hooks (an empty core.hooksPath)
    and asks git-lfs's smudge to skip (GIT_LFS_SKIP_SMUDGE): a smudge stand-in that writes unless asked to skip, and
    a post-checkout hook that writes, leave nothing."""
    hooked, smudged = tmp_path / "hooked", tmp_path / "smudged"
    hook = pr.repo / ".git" / "hooks" / "post-checkout"
    hook.write_text(f"#!/bin/sh\necho x > '{hooked.as_posix()}'\n", encoding="utf-8")
    hook.chmod(0o755)
    run_git(pr.repo, "config", "filter.lfs.smudge",
            f"test -n \"$GIT_LFS_SKIP_SMUDGE\" || echo x > '{smudged.as_posix()}'; cat")
    run_git(pr.repo, "config", "filter.lfs.clean", "cat")
    run_git(pr.repo, "switch", "-q", "feat")
    run_git(pr.repo, "checkout", "-q", "feat")   # the hook works here: it is the scratch that must not run it
    assert hooked.exists()
    hooked.unlink()
    head = _pushed_commits(pr, {".gitattributes": "*.bin filter=lfs\n", "x.bin": "content\n"})
    smudged.unlink(missing_ok=True)   # the commits' own checkout here
    hooked.unlink(missing_ok=True)
    why, _ = mergeready.public.check_head(pr.repo, "owner/lab", head, BASE, "", PUBLIC, "origin")
    assert "LFS file(s) in the head" in why and not hooked.exists() and not smudged.exists(), why


@needs_git_240
def test_a_head_already_in_the_base_is_read_from_its_own_tree(pr):
    head = _pushed_commits(pr, {".gitattributes": "*.dat filter=lfs\n", "x.dat": "plain\n"})
    assert mergeready.public.lfs_files(pr.repo, head) == (["x.dat"], [])


def test_a_git_too_old_to_tell_the_files_still_refuses_and_names_the_attribute_file(pr, monkeypatch):
    def old_git(repo, paths, source):
        raise mergeready.public.PublicError("git check-attr: unknown option `source'")
    monkeypatch.setattr(mergeready.public, "_attr_lfs", old_git)
    _pushed_commits(pr, {"sub/.gitattributes": "*.dat filter=lfs\n", "sub/x.dat": "plain\n"})
    assert mergeready.public.lfs_files(pr.repo, BASE) == (["sub/.gitattributes" + UNTOLD], [])


@needs_git_240
@pytest.mark.skipif(os.name == "nt", reason="symbolic links need a privilege on Windows")
def test_a_symlinked_attribute_file_refuses_and_a_symlink_under_lfs_is_no_file(pr):
    """Where a .gitattributes link leads is not read: it refuses. A link a filter=lfs pattern matches is no LFS
    file (filters never apply to links)."""
    run_git(pr.repo, "switch", "-q", "feat")
    (pr.repo / ".gitattributes").symlink_to("elsewhere")
    run_git(pr.repo, "add", "-A")
    run_git(pr.repo, "commit", "-q", "-m", "a link")
    assert mergeready.public.lfs_files(pr.repo, BASE) == ([".gitattributes (a symbolic link)"], [])
    (pr.repo / ".gitattributes").unlink()
    (pr.repo / ".gitattributes").write_text("*.dat filter=lfs\n", encoding="utf-8")
    (pr.repo / "x.dat").symlink_to("a.txt")
    (pr.repo / "y.dat").write_text("plain\n", encoding="utf-8")
    run_git(pr.repo, "add", "-A")
    run_git(pr.repo, "commit", "-q", "-m", "a link under lfs")
    tree, history = mergeready.public.lfs_files(pr.repo, BASE)
    assert tree == ["y.dat"] and history == [f".gitattributes@{run_git(pr.repo, 'rev-parse', 'HEAD~1').strip()[:8]}"
                                              " (a symbolic link)"], (tree, history)


def test_no_attribute_naming_the_filter_reads_no_attribute_at_all(pr, monkeypatch):
    """An attribute file naming other attributes (or a filter for another tool) leaves check-attr unrun."""
    def never(*a):
        raise AssertionError("check-attr run")
    monkeypatch.setattr(mergeready.public, "_attr_lfs", never)
    _pushed_commits(pr, {".gitattributes": "*.txt text eol=lf\n*.ipynb filter=nbstripout\n"},
                    {".gitattributes": "*.psd diff=lfs\n"})
    assert mergeready.public.lfs_files(pr.repo, BASE) == ([], [])


@pytest.mark.parametrize("name, yes", [
    (b".gitattributes", True), (b"sub/.GITATTRIBUTES", True), (b".gitattributes.", True),
    (b".gitattributes ", True), (b".gitattributes::$DATA", True), (".git\u200cattributes".encode(), True),
    ("\uff0egitattributes".encode(), True), (b"GITATT~1", True), (b"GITATT~2", True), (b"gi7d29~1", True),
    (b"sub\\.gitattributes", True), (".g\u0131tattributes".encode(), True), (".gitattr\u0131butes".encode(), True),
    (b"gitattributes", False), (b"x.gitattributes", False), (b"attributes", False), (b".gitignore", False),
    (b"x~1", False), (b"g~1", False), (b".gitattribute", False), (b"1gi~", False),
])
def test_attr_file_takes_every_name_a_checkout_may_read_as_gitattributes(name, yes):
    assert mergeready.public.attr_file(name) is yes


def test_the_attribute_words_are_found_across_chunks_any_case_and_in_utf16():
    def words(*chunks):
        r = mergeready.public._AttrWords()
        for c in chunks:
            r.feed(c)
        return r.result()
    lfs, enc = frozenset({b"filter", b"lfs"}), frozenset({b"encoding"})
    assert words(b"*.bin fil", b"ter=l", b"fs\n") == (lfs, False) == words(b"* filte", b"r=lfs\n")
    assert words("* FILTER=LFS".encode("utf-16-le")) == (lfs, True)
    assert words(b"x working-tree-encod", b"ing=UTF-16\n") == (enc, False) == words(b"x encodin", b"g=UTF-16\n")
    assert words(b"*.bin filter=nbstripout\n")[0] == {b"filter"} and words(b"")[0] == frozenset()
    assert words(b"# enc", b"oding filter lfs\n *.x text\n") == words(b" ", b"\t# filter=lfs\n") == (frozenset(), False)
    assert words(b"*.x a # encoding\n") == words(b"# a\r* encoding\n") == words(b"# a\n", b"* encod", b"ing\n") == (
        enc, False)   # git ends no line at a #, another reader may at a carriage return
    assert words(b"# encoding\n\0") == (enc, True)   # read otherwise than as it is: every word counts
    assert words(b"a\0", b"* filter=lfs\n")[1] and not words(b"x" * 100 + b"\n", b"y" * 100 + b"\n")[1]
    line = mergeready.public.ATTR_LINE
    assert words(b"x" * (line - 10), b"y" * 20 + b"\n")[1] and words(b"a\n" + b"x" * line + b"\nb\n")[1]
    assert not words(b"x" * (line - 10), b"\n", b"y" * 20 + b"\n")[1]


def test_the_history_names_each_lfs_object_a_path_held_twice_and_every_path_of_one_blob(pr):
    """x.bin holds two pointers in turn, then goes: both listed with their blob's short sha; one pointer blob at two
    paths of the head lists both."""
    _pushed_commits(pr, {"x.bin": POINTER}, {"x.bin": POINTER2}, {"x.bin": None})
    _, history = mergeready.public.lfs_files(pr.repo, BASE)
    assert len(history) == 2 and all(h.startswith("x.bin@") for h in history), history
    _pushed_commits(pr, {"a.dat": POINTER, "b.dat": POINTER})
    tree, _ = mergeready.public.lfs_files(pr.repo, BASE)
    assert tree == ["a.dat", "b.dat"], tree


@needs_git_240
def test_each_pass_splits_the_head_from_the_history_by_blob(pr):
    """A pointer replaced (no attribute), a file under the attribute changed, an LFS file renamed: the head names its
    file, the history the old blob only, a rename's blob not at all (the head's list names it)."""
    _pushed_commits(pr, {"x.dat": POINTER}, {"x.dat": POINTER2})
    old = run_git(pr.repo, "rev-parse", "HEAD~1:x.dat").strip()
    assert mergeready.public.lfs_files(pr.repo, BASE) == (["x.dat"], [f"x.dat@{old[:8]}"])
    _pushed_commits(pr, {"x.dat": None, ".gitattributes": "*.bin filter=lfs\n", "x.bin": "v1\n"}, {"x.bin": "v2\n"})
    old = run_git(pr.repo, "rev-parse", "HEAD~1:x.bin").strip()
    tree, history = mergeready.public.lfs_files(pr.repo, BASE)
    assert tree == ["x.bin"] and f"x.bin@{old[:8]}" in history, (tree, history)
    run_git(pr.repo, "mv", "x.bin", "y.bin")
    run_git(pr.repo, "commit", "-q", "-m", "a rename")
    tree, history = mergeready.public.lfs_files(pr.repo, BASE)
    assert tree == ["y.bin"] and [h for h in history if h.startswith("x.bin")] == ["x.bin"], history   # v1 only


@needs_git_240
def test_a_history_attribute_names_the_prs_new_files_never_the_bases(pr):
    """The base's own LFS file and attribute, merged into the PR, then deleted by it: the merge commit holds the
    attribute, but its x.bin is the base's, no object of the PR's: nothing to name. A file the PR adds under that
    same attribute, then deletes, is named itself; an attribute file the PR changed is its own."""
    pr.on_main({".gitattributes": "*.bin filter=lfs\n", "x.bin": POINTER})
    run_git(pr.repo, "fetch", "-q", "origin")
    run_git(pr.repo, "switch", "-q", "feat")
    run_git(pr.repo, "merge", "-q", "--no-edit", "origin/main")
    _pushed_commits(pr, {".gitattributes": None, "x.bin": None, "y.txt": "plain\n"})
    assert mergeready.public.lfs_files(pr.repo, BASE) == ([], [])
    _pushed_commits(pr, {".gitattributes": "*.bin filter=lfs\n", "z.bin": "big\n"},
                    {".gitattributes": None, "z.bin": None})
    assert mergeready.public.lfs_files(pr.repo, BASE) == ([], ["z.bin"])
    own = _pushed_commits(pr, {".gitattributes": "*.dat filter=lfs\n"})
    _pushed_commits(pr, {".gitattributes": None})
    assert mergeready.public.lfs_files(pr.repo, BASE)[1] == ["z.bin", f".gitattributes@{own[:8]}" + UNTOLD]


def test_the_bases_attribute_file_is_still_named_when_git_cannot_tell_its_files(pr, monkeypatch):
    """An older git, or a folder's attribute file (another clone's case rule may match more): over a new file of the
    PR, the base's own attribute file is named, never passed over."""
    pr.on_main({".gitattributes": "*.bin filter=lfs\n", "sub/.gitattributes": "*.dat filter=lfs\n"})
    run_git(pr.repo, "fetch", "-q", "origin")
    run_git(pr.repo, "switch", "-q", "feat")
    run_git(pr.repo, "merge", "-q", "--no-edit", "origin/main")
    c = _pushed_commits(pr, {"y.txt": "plain\n"})
    _pushed_commits(pr, {".gitattributes": None, "sub/.gitattributes": None, "y.txt": None})
    assert f"sub/.gitattributes@{c[:8]}" + UNTOLD in mergeready.public.lfs_files(pr.repo, BASE)[1]

    def old(*a):
        raise mergeready.public.PublicError("git check-attr: unknown option --source")
    monkeypatch.setattr(mergeready.public, "_attr_lfs", old)
    assert f".gitattributes@{c[:8]}" + UNTOLD in mergeready.public.lfs_files(pr.repo, BASE)[1]


def test_an_attribute_added_then_removed_over_a_file_the_head_keeps_is_the_heads(pr):
    """The blob under the attribute is still in the head: git-lfs has no object of the history to send for it, and
    the head's own content is read. An attribute file git cannot read is named all the same when its commit holds a
    new blob the head does not."""
    _pushed_commits(pr, {".gitattributes": "*.bin filter=lfs\n", "x.bin": "kept\n"}, {".gitattributes": None})
    first = mergeready.public.lfs_files(pr.repo, BASE)
    odd = _pushed_commits(pr, {".gitattributes": "*.dat filter=lfs\n" + "x" * mergeready.public.ATTR_LINE + "\n",
                               "gone.txt": "a new blob\n"})
    _pushed_commits(pr, {".gitattributes": None, "gone.txt": None})
    assert first[0] == [] and first[1], first   # refused: the commit's tree puts x.bin under lfs
    assert f".gitattributes@{odd[:8]}" + UNTOLD in mergeready.public.lfs_files(pr.repo, BASE)[1]


def test_a_comment_of_an_attribute_file_refuses_nothing(pr):
    """The words of a comment set no attribute: neither ``encoding`` nor ``filter ... lfs`` there refuses a PR."""
    _pushed_commits(pr, {".gitattributes": "# encoding: utf-8\n  # no filter=lfs here\n*.txt text\n", "x.txt": "a\n"})
    assert mergeready.public.lfs_files(pr.repo, BASE) == ([], [])


def test_a_shallow_checkout_on_the_merger_is_refused_never_stamped(pr, tmp_path):
    """The PR's older commits are missing from a cut history: the check run here states no range, stamps nothing."""
    _pushed_commits(pr, {"note.txt": "one\n"}, {"note.txt": "two\n"})
    shallow = tmp_path / "shallow"
    run_git(tmp_path, "clone", "-q", "--depth", "1", "--no-single-branch", "--branch", "feat",
            Path(run_git(pr.repo, "remote", "get-url", "origin").strip()).as_uri(), str(shallow))
    head = run_git(shallow, "rev-parse", "HEAD").strip()
    why, _ = mergeready.public.check_head(shallow, "owner/lab", head, BASE, "", PUBLIC, "origin")
    assert "shallow" in why, why


def test_the_refusal_names_the_base_of_another_remote(pr, monkeypatch):
    monkeypatch.setattr(mergeready.public, "lfs_files", lambda scratch, base: ([], ["y.bin"]))
    run_git(pr.repo, "update-ref", "refs/remotes/upstream/release/1.0", BASE)
    why, _ = mergeready.public.check_head(pr.repo, "owner/lab", pr.data["headRefOid"],
                                          "refs/remotes/upstream/release/1.0", "", PUBLIC, "upstream")
    assert "a new branch from release/1.0, a new PR" in why, why


@pytest.mark.parametrize("harm", ["scratch", "thread", "memory"])
def test_a_scratch_or_a_thread_that_fails_to_start_is_a_check_that_could_not_run(pr, monkeypatch, harm):
    if harm == "scratch":
        def broken(repo, head):
            raise OSError("no room")
        monkeypatch.setattr(mergeready.public, "_scratch", broken)
    elif harm == "memory":
        def huge(scratch, base):
            raise MemoryError()
        monkeypatch.setattr(mergeready.public, "lfs_files", huge)
    else:
        import threading
        real_start = threading.Thread.start

        def refused(self):   # the beat's thread only: subprocess starts threads of its own on Windows
            if getattr(self, "_target", None) is mergeready.public._beat:
                raise RuntimeError("can't start new thread")
            return real_start(self)
        monkeypatch.setattr(threading.Thread, "start", refused)
    before = _worktrees(pr.repo)
    with pytest.raises(mergeready.public.PublicError, match="could not run here"):
        mergeready.public.check_head(pr.repo, "owner/lab", pr.data["headRefOid"], BASE, "", PUBLIC, "origin")
    assert _worktrees(pr.repo) == before


class _StuckCatFile:
    """A git cat-file --batch that answers nothing until it is killed."""

    def __init__(self):
        import threading
        self.gone = threading.Event()
        outer = self

        class Out:
            def readline(self):
                outer.gone.wait(10)
                return b""

            def close(self):
                pass
        self.stdout = Out()

    def kill(self):
        self.gone.set()

    def wait(self, timeout=None):
        return -9 if self.gone.is_set() else 0


def test_blob_heads_says_a_cat_file_killed_at_its_timeout(pr, monkeypatch):
    monkeypatch.setattr(mergeready.public, "CAT_TIMEOUT", 0.05)
    monkeypatch.setattr(mergeready.public.subprocess, "Popen", lambda *a, **k: _StuckCatFile())
    with pytest.raises(mergeready.public.PublicError, match=r"over 0\.05 s reading 1 blob\(s\)"):
        mergeready.public._blob_heads(pr.repo, ["1" * 40])


def test_the_beat_tries_again_after_a_failed_touch_and_ends_with_its_folder(tmp_path, monkeypatch):
    import threading
    monkeypatch.setattr(mergeready.public, "SCRATCH_BEAT", 0.01)
    calls, real = [], os.utime

    def flaky(path, *a):
        calls.append(path)
        if len(calls) == 1:
            raise OSError("busy")
        if len(calls) == 3:
            Path(path).rmdir()
            raise OSError("gone")
        return real(path, *a)
    monkeypatch.setattr(mergeready.public.os, "utime", flaky)
    folder = tmp_path / "public-x"
    folder.mkdir()
    t = threading.Thread(target=mergeready.public._beat, args=(folder, threading.Event()))
    t.start()
    t.join(5)
    assert not t.is_alive() and len(calls) == 3, calls   # retried after "busy", ended once the folder went


@needs_git_240
def test_lfs_files_reads_a_subfolders_attributes_a_macro_and_a_name_with_a_line_separator(pr):
    """A subfolder's .gitattributes and a macro (defined in the top file: git reads macros there only) set the filter
    as much as the top one; a file name may hold a line separator; a large blob is streamed past, not held."""
    _pushed_commits(pr, {"odd\u2028name.dat": POINTER, "big.txt": "plain text\n" * 400_000})
    (pr.repo / ".gitattributes").write_text("[attr]big filter=lfs\n", encoding="utf-8")
    (pr.repo / "sub").mkdir()
    (pr.repo / "sub" / ".gitattributes").write_text("*.raw big\n", encoding="utf-8")
    (pr.repo / "sub" / "x.raw").write_text("plain\n", encoding="utf-8")
    run_git(pr.repo, "add", "-A")
    run_git(pr.repo, "commit", "-q", "-m", "a macro")
    tree, history = mergeready.public.lfs_files(pr.repo, BASE)
    assert sorted(tree) == ["odd\u2028name.dat", "sub/x.raw"] and history == [], tree
    big = run_git(pr.repo, "rev-parse", "HEAD:big.txt").strip()
    assert len(mergeready.public._blob_heads(pr.repo, [big])[big]) == mergeready.public.LFS_READ


class _FakeCatFile:
    """A git cat-file --batch whose output is given, and its exit code."""

    def __init__(self, out, rc=0):
        import io
        self.stdout, self.rc = io.BytesIO(out), rc

    def kill(self):
        pass

    def wait(self, timeout=None):
        return self.rc


def test_blob_heads_fails_closed_on_a_missing_object_a_cut_output_or_git_failing(pr, monkeypatch):
    with pytest.raises(mergeready.public.PublicError, match="missing"):
        mergeready.public._blob_heads(pr.repo, ["0" * 40])
    sha = "1" * 40
    monkeypatch.setattr(mergeready.public.subprocess, "Popen", lambda *a, **k: _FakeCatFile(
        f"{sha} blob 10\nabc".encode()))
    with pytest.raises(mergeready.public.PublicError, match="cut"):
        mergeready.public._blob_heads(pr.repo, [sha])
    monkeypatch.setattr(mergeready.public.subprocess, "Popen", lambda *a, **k: _FakeCatFile(
        f"{sha} blob 3\nabc\n".encode(), rc=1))
    with pytest.raises(mergeready.public.PublicError, match=r"failed \(1\)"):
        mergeready.public._blob_heads(pr.repo, [sha])


NBSP, NEL, EN_QUAD, IDEOGRAPHIC = "\u00a0", "\u0085", "\u2000", "\u3000"


@pytest.mark.parametrize("text", [
    POINTER,
    POINTER.replace("https://git-lfs.github.com/spec/v1", "https://hawser.github.com/spec/v1"),
    POINTER.replace("https://git-lfs.github.com/spec/v1", "http://git-media.io/v/2"),
    "\n\n  " + POINTER, NBSP + POINTER, NEL + POINTER, EN_QUAD + POINTER, IDEOGRAPHIC + POINTER + IDEOGRAPHIC,
    POINTER.replace("\n", "\r\n"),
    "ext-0-foo sha256:" + "a" * 64 + "\n" + POINTER,   # git-lfs takes an extension's line before the version too
    POINTER.replace("\noid", "\next-1-bar sha256:" + "b" * 64 + "\noid"),
    POINTER + " " * 1100 + "X",   # git-lfs reads the first 1024 bytes only
    "\n" * 800 + POINTER,   # within the 1024 bytes git-lfs reads, once trimmed
    "ext-0-foo sha256:" + "a" * 64 + "\n\n" + POINTER,   # its blank lines skipped
    ("ext-0-foo sha256:" + "a" * 64 + "\r\n\r\n" + POINTER).replace("\n", "\r\n").replace("\r\r", "\r"),
    "version https://git-lfs.github.com/spec/v1\n",   # no oid: git-lfs refuses it, refused here all the same
])
def test_lfs_pointer_reads_what_git_lfs_reads_as_a_pointer(text):
    assert mergeready.public.lfs_pointer(text.encode("utf-8"))


@pytest.mark.parametrize("text", [
    "", "   \n", "a pointer reads: version https://git-lfs.github.com/spec/v1\n",
    "a" * 1100 + POINTER,   # past the 1024 bytes git-lfs reads
    " " * 1100 + POINTER,   # only spaces in the 1024 bytes git-lfs reads
    POINTER.replace("spec/v1", "spec/v2"),   # no version git-lfs knows
    "version 2.0\noid sha256:x\nsize 1\n",   # none of git-lfs's header words
    "oid sha256:" + "a" * 64 + "\n" + POINTER,   # its first line not the version
])
def test_lfs_pointer_leaves_what_git_lfs_never_reads_as_a_pointer(text):
    assert not mergeready.public.lfs_pointer(text.encode("utf-8"))


def _swept_check(monkeypatch, harm, after=False):
    """public.check wrapped: ``harm`` done to the scratch before the real check runs, or ``after`` it (a sweep)."""
    real = mergeready.public.check

    def swept(root, *a, **k):
        if not after:
            harm(Path(root))
        data = real(root, *a, **k)
        if after:
            harm(Path(root))
        return data
    monkeypatch.setattr(mergeready.public, "check", swept)


def test_a_scratch_that_loses_a_file_during_the_check_is_never_stamped(pr, monkeypatch):
    """A sweep removing a gate's scratch under its check: a file gone is unread, no finding; the check refuses."""
    head = _pushed_commits(pr, {"c.txt": "plain\n"})
    _swept_check(monkeypatch, lambda root: (root / "b.txt").unlink())
    before = _worktrees(pr.repo)
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC)
    assert _blocks(g) == {"public"}, g.checks
    assert "the scratch worktree lost files during the check (b.txt)" in g.checks[5]["detail"]
    assert mergeready.public.stamp_refusal("owner/lab", head, PUBLIC)
    assert _worktrees(pr.repo) == before


def test_a_scratch_that_loses_its_git_link_or_whose_git_fails_is_never_stamped(pr, monkeypatch):
    """A real sweep removes the .git link too, and git cannot list the scratch: both refuse (git would otherwise
    answer for a folder above, or not at all)."""
    head = _pushed_commits(pr, {"c.txt": "plain\n"})
    with monkeypatch.context() as m:
        _swept_check(m, lambda root: (root / ".git").unlink(), after=True)
        g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC)
    assert _blocks(g) == {"public"} and "lost its .git link" in g.checks[5]["detail"], g.checks
    real = mergeready.public._git

    def failing(repo, *args, **k):
        if args[:2] == ("ls-files", "--deleted"):
            return subprocess.CompletedProcess(args, 128, b"", b"fatal: not a git repository")
        return real(repo, *args, **k)
    monkeypatch.setattr(mergeready.public, "_git", failing)
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC)
    assert _blocks(g) == {"public"} and "the scratch worktree lost files during the check" in \
        g.checks[5]["detail"], g.checks
    assert mergeready.public.stamp_refusal("owner/lab", head, PUBLIC)


def test_a_prs_gitleaks_files_the_base_lacks_are_taken_out_and_no_lost_file(pr, monkeypatch):
    """The base's gitleaks files replace the PR's (taken out where the base has none, so a PR's .gitleaksignore never
    silences its own leak): gitleaks sees neither, and neither counts as a file lost."""
    seen = []
    monkeypatch.setattr(mergeready.public, "gitleaks_exe", lambda: "gitleaks")   # a machine without it too

    def leaks(repo, rev_range):
        seen.append(sorted(n for n in mergeready.public.GITLEAKS_FILES if (Path(repo) / n).exists()))
        return []
    monkeypatch.setattr(mergeready.public, "gitleaks_history", leaks)
    head = _pushed_commits(pr, {".gitleaks.toml": "title = 'the PR'\n", ".gitleaksignore": "abc:c.txt:generic:1\n"})
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC)
    assert "public" not in _blocks(g), g.checks
    assert seen == [[]] and set(mergeready.public.GITLEAKS_FILES) == {".gitleaks.toml", ".gitleaksignore"}
    assert mergeready.public.stamp_refusal("owner/lab", head, PUBLIC) == ""


def test_a_live_check_renews_its_scratch_folders_time_for_the_sweep(pr, monkeypatch):
    """brain.ship's sweep removes a public- folder by its age: a check running longer keeps renewing it."""
    import time
    monkeypatch.setattr(mergeready.public, "SCRATCH_BEAT", 0.05)
    seen = []

    def slow(root):
        os.utime(root, (1_000_000, 1_000_000))   # as old as a killed gate's
        time.sleep(0.5)
        seen.append(Path(root).stat().st_mtime)
    _pushed_commits(pr, {"c.txt": "plain\n"})
    _swept_check(monkeypatch, slow)
    stops = []
    real = mergeready.public._beat
    monkeypatch.setattr(mergeready.public, "_beat", lambda scratch, stop: stops.append(stop) or real(scratch, stop))
    mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC)
    assert seen and seen[0] > time.time() - 60, seen
    assert stops and stops[0].is_set()   # the beat ends with the check


@pytest.mark.skipif(os.name == "nt", reason="symbolic links need a privilege on Windows")
def test_a_tracked_symlink_is_scanned_as_its_target_never_followed(pr, tmp_path):
    secret = tmp_path / "outside.txt"
    secret.write_text("Zebulon\n", encoding="utf-8")
    run_git(pr.repo, "switch", "-q", "feat")
    (pr.repo / "link").symlink_to(secret)
    found, unread = mergeready.public.scan_tree(pr.repo, ["link"], mergeready.public.rules(PUBLIC))
    assert unread == [] and all("Zebulon" not in f.what for f in found), found   # the link text, not the file
    (pr.repo / "link2").symlink_to("/dev/zero")
    found, unread = mergeready.public.scan_tree(pr.repo, ["link2"], mergeready.public.rules(PUBLIC))
    assert unread == []   # its target's name read, the device never opened


@pytest.mark.skipif(os.name == "nt", reason="symbolic links need a privilege on Windows")
def test_gitleaks_reads_the_bases_config_and_every_patch_as_text_never_writing_through_a_prs_link(pr, tmp_path,
                                                                                                  monkeypatch):
    pr.on_main({".gitleaks.toml": "title = 'the base'\n"})
    run_git(pr.repo, "fetch", "-q", "origin")
    run_git(pr.repo, "switch", "-q", "feat")
    run_git(pr.repo, "merge", "-q", "--no-edit", "origin/main")
    outside = tmp_path / "outside.toml"
    outside.write_text("untouched\n", encoding="utf-8")
    (pr.repo / ".gitleaks.toml").unlink()
    (pr.repo / ".gitleaks.toml").symlink_to(os.path.relpath(outside, pr.repo))   # relative: no home folder in it
    seen = []

    def leaks(repo, rev_range):
        seen.append((rev_range, (Path(repo) / ".gitleaks.toml").read_text(encoding="utf-8"),
                     (Path(repo) / ".gitleaks.toml").is_symlink()))
        return []
    monkeypatch.setattr(mergeready.public, "gitleaks_history", leaks)
    _pushed_commits(pr, {"a.txt": "a, again\n"})
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC)
    assert "public" not in _blocks(g), g.checks
    assert seen and seen[0][0][:2] == ["--text", "HEAD"] and seen[0][1:] == ("title = 'the base'\n", False)
    assert outside.read_text(encoding="utf-8") == "untouched\n"   # the PR's link was never written through


def test_a_public_check_that_cannot_run_here_blocks_and_leaves_no_worktree(pr, monkeypatch):
    review.stamp(pr.data["headRefOid"], 0, 0)

    def broken(*a, **k):
        raise mergeready.public.PublicError("the deny terms cannot be derived")
    monkeypatch.setattr(mergeready.public, "check", broken)
    before = _worktrees(pr.repo)
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=PUBLIC)
    assert _blocks(g) == {"public"} and "the check could not run here" in g.checks[5]["detail"]
    assert _worktrees(pr.repo) == before
    assert mergeready.public.stamp_refusal("owner/lab", pr.data["headRefOid"], PUBLIC)


def _posted_statuses(monkeypatch, *rows):
    """The head's brain/review statuses as gh api reads them (review.review_statuses)."""
    seen = []

    def read(slug, head, cwd=None):
        seen.append((slug, head))
        return [dict(r) for r in rows]
    monkeypatch.setattr(review, "review_statuses", read)
    return seen


SIGNED = {"state": "success", "description": "reviewed: 2 finding(s), 2 fixed, 0 contested, 0 open",
          "created_at": "2026-12-22T10:00:00Z", "creator": "owner"}


def test_a_head_reviewed_on_another_machine_passes_by_its_review_status_from_a_signer(pr, monkeypatch):
    """wi-brain-ship-stamps-across-machines: no stamp of this machine; the head's brain/review status, posted by the
    repo's owner (the default signer) or a login of merge.review_signers, answers the review check."""
    head = pr.data["headRefOid"]
    seen = _posted_statuses(monkeypatch, SIGNED)
    g = _gate(pr)
    assert g.ready, g.checks
    assert g.checks[4]["detail"] == ("reviewed: 2 finding(s), 2 fixed (GitHub's brain/review status by owner)")
    assert seen == [("owner/lab", head)]
    _posted_statuses(monkeypatch, {**SIGNED, "state": "failure",
                         "description": "reviewed: 2 finding(s), 1 fixed, 0 contested, 1 open"})
    assert _blocks(_gate(pr)) == {"review"} and _gate(pr).checks[4]["detail"] == "1 finding(s) left open"
    _posted_statuses(monkeypatch, {**SIGNED, "creator": "mallory"})
    g = _gate(pr)
    assert _blocks(g) == {"review"}
    assert g.checks[4]["detail"] == ("no review stamp for the head (brain review stamp); a brain/review status by "
                                     "mallory, not a signer (config.json merge.review_signers: owner)")
    signed = config.Config(None, Path("."), {**CFG.data, "merge": {"review_signers": ["Mallory"]}})
    assert mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=signed).ready   # the owner's list
    _posted_statuses(monkeypatch, SIGNED)
    assert _blocks(mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=signed)) == {"review"}
    review.stamp(head, 1, 0)   # this machine's own stamp wins: GitHub is not read
    seen = _posted_statuses(monkeypatch, SIGNED)
    assert _gate(pr).checks[4]["detail"] == "1 finding(s) left open" and seen == []


def test_statuses_that_cannot_be_read_blocks_the_review_and_an_exempt_pr_never_reads_it(pr, monkeypatch):
    def down(slug, head, cwd=None):
        raise review.ReviewError("gh: HTTP 502")
    monkeypatch.setattr(review, "review_statuses", down)
    g = _gate(pr)
    assert _blocks(g) == {"review"} and "could not be read (gh: HTTP 502)" in g.checks[4]["detail"]
    seen = _posted_statuses(monkeypatch, SIGNED)
    cfg = config.Config(None, Path("."), {**CFG.data, "merge": {"repos": {"owner/lab": {"review_exempt": ["*.txt"]}}}})
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=cfg)
    assert g.ready and g.checks[4]["detail"].startswith("n/a:") and seen == []


def test_a_catch_up_merge_carries_the_review_status_of_its_first_parent_unless_the_heads_own_is_unread(pr,
                                                                                                    monkeypatch):
    """brain ship's catch-up on a merger that never stamped the PR: the review the first parent's brain/review
    status records is carried, as a local stamp is; a signer's status on the head itself that cannot be read or does
    not say its counts blocks instead of being carried past."""
    stamped = pr.data["headRefOid"]
    pr.on_main({"b.txt": "b, on main\n"})
    head = _merge_main(pr)
    by_sha = {stamped: [SIGNED]}
    monkeypatch.setattr(review, "review_statuses", lambda slug, sha, cwd=None: [dict(r) for r in by_sha.get(sha, [])])
    g = _gate(pr)
    assert g.ready and f"carried from {stamped[:8]}" in g.checks[4]["detail"], g.checks
    by_sha[stamped] = [{**SIGNED, "state": "failure", "description": "reviewed: 2 finding(s), 1 fixed, 0 contested, "
                                                                      "1 open"}]
    assert _gate(pr).checks[4]["detail"] == "1 finding(s) left open"
    by_sha[stamped] = [{**SIGNED, "creator": "mallory"}]
    assert _blocks(_gate(pr)) == {"review"}
    by_sha.update({stamped: [SIGNED], head: [{**SIGNED, "description": "LGTM"}]})
    g = _gate(pr)
    assert _blocks(g) == {"review"} and "does not say its counts" in g.checks[4]["detail"]
    by_sha[head] = [{**SIGNED, "creator": "mallory"}]   # a stranger's status on the head: the parent's still counts
    assert _gate(pr).ready and head != stamped


def test_the_review_status_is_no_ci_check(pr, monkeypatch):
    """The status brain review stamp posts never counts as a CI check: neither green alone, nor failed, nor awaited."""
    review.stamp(pr.data["headRefOid"], 0, 0)
    status = {"__typename": "StatusContext", "context": "brain/review", "state": "FAILURE", "targetUrl": "",
              "startedAt": "2026-12-11T03:27:42Z"}
    pr.data["statusCheckRollup"] = [*GREEN, status]
    g = _gate(pr)
    assert g.ready and g.checks[3]["detail"] == "2 check(s) green", g.checks
    pr.data["statusCheckRollup"] = [{**status, "state": "SUCCESS"}]
    assert _blocks(_gate(pr)) == {"ci"} and _gate(pr).checks[3]["detail"] == "no check reported on the head"
    assert mergeready.ci_checks([status, *GREEN]) == GREEN and mergeready.ci_checks("garbage") == "garbage"
    assert not mergeready._running_only([status]) and mergeready._running_only([status, RUNNING])
    cfg = config.Config(None, Path("."), {**CFG.data, "merge": {"repos": {"owner/lab": {"ci": False}}}})
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=pr.view, cfg=cfg)   # no CI declared, only the status
    assert _blocks(g) == {"ci"} and g.checks[3].get("local"), g.checks


def test_merge_check_runs_on_the_prs_head_once_it_merged_the_base(pr, make_repo):
    pr.on_main({"CHANGELOG.md": "# Changes\n\n- main's line\n"})
    run_git(pr.repo, "fetch", "-q", "origin")
    run_git(pr.repo, "merge", "-q", "--no-edit", "origin/main")
    make_repo.commit(pr.repo, {"CHANGELOG.md": "# Changes\n"}, msg="drop main's line")   # a bad resolution
    run_git(pr.repo, "push", "-q", "origin", "feat")
    pr.data["headRefOid"] = run_git(pr.repo, "rev-parse", "HEAD").strip()
    review.stamp(pr.data["headRefOid"], 0, 0)
    run_git(pr.repo, "switch", "-q", "main")   # the gate reads the PR's head, not this checkout's HEAD
    g = _gate(pr)
    assert _blocks(g) == {"merge-check"}, g.checks
    # main moves on another file: the head merged an older main, and what it lost of it still blocks
    pr.on_main({"b.txt": "b, on main\n"})
    g = _gate(pr)
    assert _blocks(g) == {"merge-check"} and "other files only" in g.checks[1]["detail"]


def test_a_rename_by_the_pr_of_a_file_main_changed_is_not_fresh(pr, make_repo):
    run_git(pr.repo, "mv", "b.txt", "c.txt")
    make_repo.commit(pr.repo, {}, msg="rename b")
    run_git(pr.repo, "push", "-q", "origin", "feat")
    pr.data["headRefOid"] = run_git(pr.repo, "rev-parse", "HEAD").strip()
    review.stamp(pr.data["headRefOid"], 0, 0)
    pr.on_main({"b.txt": "b, on main\n"})
    g = _gate(pr)
    assert _blocks(g) == {"fresh"} and "b.txt" in g.checks[1]["detail"]


def test_a_pending_status_blocks_as_running():
    ok, why = mergeready.ci([*GREEN, {"__typename": "StatusContext", "context": "deploy", "state": "PENDING"}])
    assert not ok and why == "running: deploy"


def test_gh_or_a_missing_head_exits_2_and_the_slug_comes_from_the_url(pr, monkeypatch, capsys):
    def broken(*a):
        raise mergeready.GateError("gh pr view 7: no such PR")
    monkeypatch.setattr(mergeready, "gh_view", broken)
    assert cli.main(["merge-ready", "7", "--repo-dir", str(pr.repo), "--slug", "owner/lab"]) == 2
    assert "no such PR" in capsys.readouterr().err
    gone = {**pr.data, "headRefOid": "0" * 40, "url": "https://github.com/owner/lab/pull/7"}
    monkeypatch.setattr(mergeready, "gh_view", lambda *a: dict(gone))
    run_git(pr.repo, "remote", "set-url", "origin", str(pr.repo.parent / "origin.git"))   # no GitHub URL: the PR's
    assert cli.main(["merge-ready", "7", "--repo-dir", str(pr.repo), "--no-fetch"]) == 2
    assert "is not in" in capsys.readouterr().err
    assert mergeready.slug_of_url(gone["url"]) == "owner/lab"


def test_brain_merge_ready_exits_1_with_the_blocks_and_0_when_ready(pr, monkeypatch, capsys):
    monkeypatch.setattr(mergeready, "gh_view", pr.view)
    args = ["merge-ready", "7", "--repo-dir", str(pr.repo), "--slug", "owner/lab"]
    assert cli.main(args) == 1
    assert "BLOCK review" in capsys.readouterr().out
    review.stamp(pr.data["headRefOid"], 0, 0)
    assert cli.main(args) == 0
    assert f"READY: gh pr merge 7 --match-head-commit {pr.data['headRefOid']}" in capsys.readouterr().out
    assert cli.main([*args, "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ready"] and out["stamp"].endswith(f"{pr.data['headRefOid']}.json")


def _merge_main(pr, hand: dict | None = None) -> str:
    """origin/main merged into feat in the work clone (``hand``: files changed before the merge is committed),
    pushed; the PR's head is the merge."""
    run_git(pr.repo, "fetch", "-q", "origin")
    run_git(pr.repo, "merge", "-q", "--no-ff", "--no-commit", "origin/main")
    for rel, text in (hand or {}).items():
        (pr.repo / rel).write_text(text, encoding="utf-8")
    run_git(pr.repo, "add", "-A")
    run_git(pr.repo, "commit", "-q", "--no-edit", "-m", "Merge origin/main into feat")
    pr.data["headRefOid"] = run_git(pr.repo, "rev-parse", "HEAD").strip()   # the gate reads it in this clone
    return pr.data["headRefOid"]


def test_a_head_that_only_merges_main_into_the_reviewed_head_carries_its_review(pr):
    stamped = pr.data["headRefOid"]
    review.stamp(stamped, 2, 2)
    pr.on_main({"b.txt": "b, on main\n"})
    head = _merge_main(pr)
    g = _gate(pr)
    assert g.ready, g.checks
    assert f"carried from {stamped[:8]}" in g.checks[4]["detail"] and review.check(head) is None


def test_a_merge_with_a_change_by_hand_or_a_commit_after_it_needs_its_own_review(pr, make_repo):
    review.stamp(pr.data["headRefOid"], 0, 0)
    pr.on_main({"b.txt": "b, on main\n"})
    _merge_main(pr, hand={"a.txt": "a, changed by hand in the merge\n"})
    assert _blocks(_gate(pr)) == {"review"}
    run_git(pr.repo, "reset", "-q", "--hard", "HEAD^1")
    head = _merge_main(pr)
    assert "review" not in _blocks(_gate(pr))
    after = make_repo.commit(pr.repo, {"a.txt": "a, after the merge\n"})
    pr.data["headRefOid"] = after
    assert "review" in _blocks(_gate(pr)) and after != head


def test_a_merge_of_a_branch_that_is_not_the_base_carries_nothing(pr, make_repo):
    stamped = pr.data["headRefOid"]
    review.stamp(stamped, 0, 0)
    run_git(pr.repo, "switch", "-q", "-c", "side", "main")
    make_repo.commit(pr.repo, {"c.txt": "c\n"})
    run_git(pr.repo, "switch", "-q", "feat")
    run_git(pr.repo, "merge", "-q", "--no-ff", "--no-edit", "side")
    head = run_git(pr.repo, "rev-parse", "HEAD").strip()
    pr.data["headRefOid"] = head
    assert mergeready.carried_review(pr.repo, head, run_git(pr.repo, "rev-parse", "origin/main").strip()) == (None, "")
    assert "review" in _blocks(_gate(pr))


# --- a check still running on the head, awaited (wi-brain-gate-wait-running-ci) ----------------------------------

# gh pr view's statusCheckRollup as gh prints it (its fields copied from a real answer; names and URLs invented): a
# job done, a job still running (gh's zero time for completedAt, an empty conclusion) and a commit status pending.
DONE = {"__typename": "CheckRun", "completedAt": "2026-12-11T03:28:02Z", "conclusion": "SUCCESS",
        "detailsUrl": "https://example.invalid/runs/1/job/1", "name": "test (3.12)",
        "startedAt": "2026-12-11T03:27:42Z", "status": "COMPLETED", "workflowName": "ci"}
RUNNING = {**DONE, "completedAt": "0001-01-01T00:00:00Z", "conclusion": "", "name": "release-check",
           "status": "IN_PROGRESS"}
QUEUED = {**RUNNING, "name": "brain (3.12)", "status": "QUEUED", "startedAt": "0001-01-01T00:00:00Z"}
PENDING = {"__typename": "StatusContext", "context": "deploy", "state": "PENDING", "targetUrl": "",
           "startedAt": "2026-12-11T03:27:42Z"}


class Clock:
    """The injected clock: ``sleep`` advances it, never a real sleep."""

    def __init__(self):
        self.t, self.slept = 1000.0, []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


class Gh:
    """A fake gh pr view: the gate's first read answers ``pr.data``, each read after it the next step of ``script``
    (a dict merged into the PR, an exception raised, or a callable run whose answer is the step); the last step
    repeats."""

    def __init__(self, pr, *script):
        self.pr, self.script, self.reads = pr, list(script), 0

    def __call__(self, number, slug, cwd=None):
        self.reads += 1
        if self.reads > 1 and self.script:
            step = self.script[min(self.reads - 2, len(self.script) - 1)]
            if isinstance(step, Exception):
                raise step
            if callable(step):
                step = step()
            if step is not None:
                self.pr.data = {**self.pr.data, **step}
        return dict(self.pr.data)


def _waiting(pr, *script, seconds=60, poll=20):
    clock, gh, lines = Clock(), Gh(pr, *script), []
    w = mergeready.CiWait(seconds, poll, clock=clock, sleep=clock.sleep, say=lines.append)
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=gh, cfg=CFG, wait=w)
    return g, gh, clock, lines


def _ci(g):
    return next(c for c in g.checks if c["check"] == "ci")


def test_a_running_check_is_awaited_until_it_succeeds(pr):
    review.stamp(pr.data["headRefOid"], 0, 0)
    pr.data["statusCheckRollup"] = [DONE, RUNNING]
    g, gh, clock, lines = _waiting(pr, None, {"statusCheckRollup": [DONE, {**DONE, "name": "release-check"}]})
    assert g.ready, g.checks
    assert _ci(g)["detail"] == "2 check(s) green (gated again after waiting 40 s for the CI)"
    assert clock.slept == [20, 20] and gh.reads == 4   # the gate's read, one per poll, the gate run again
    assert lines and "running: release-check" in lines[0] and "waiting for it (0 s of 60)" in lines[0]


def test_main_moving_under_the_prs_file_during_the_wait_blocks_after_it(pr):
    """Every other check is as old as the wait: a wait that ends green runs the whole gate again."""
    review.stamp(pr.data["headRefOid"], 0, 0)
    pr.data["statusCheckRollup"] = [DONE, RUNNING]

    def main_moves():
        pr.on_main({"a.txt": "a, on main meanwhile\n"})
        return {"statusCheckRollup": [DONE]}
    g, gh, clock, _ = _waiting(pr, main_moves, None)   # main moves once, at the first poll
    assert _blocks(g) == {"fresh"} and "a.txt" in g.checks[1]["detail"], g.checks
    assert _ci(g)["ok"] and "gated again after waiting 20 s" in _ci(g)["detail"]


def test_a_running_check_that_fails_during_the_wait_blocks_at_once(pr):
    review.stamp(pr.data["headRefOid"], 0, 0)
    pr.data["statusCheckRollup"] = [DONE, RUNNING, QUEUED]
    failed = {**DONE, "name": "release-check", "conclusion": "FAILURE"}
    g, gh, clock, _ = _waiting(pr, {"statusCheckRollup": [DONE, failed, QUEUED]})
    assert _blocks(g) == {"ci"}
    assert _ci(g)["detail"] == "running: brain (3.12); failed: release-check (failure) (after waiting 20 s)"
    assert clock.slept == [20] and gh.reads == 2   # no read after the failure: it never waits on the others


def test_a_check_still_running_at_the_deadline_blocks_naming_it_and_the_wait(pr):
    review.stamp(pr.data["headRefOid"], 0, 0)
    pr.data["statusCheckRollup"] = [DONE, RUNNING, PENDING]
    g, gh, clock, lines = _waiting(pr, None, seconds=50, poll=20)
    assert _blocks(g) == {"ci"}
    assert _ci(g)["detail"] == ("running: release-check, deploy: still running after waiting 50 s "
                                "(merge.ci_wait_seconds 50)")
    assert clock.slept == [20, 20, 10] and gh.reads == 4   # the last sleep cut to the deadline
    assert len(lines) == 3


def test_a_head_that_changes_during_the_wait_blocks(pr):
    review.stamp(pr.data["headRefOid"], 0, 0)
    pr.data["statusCheckRollup"] = [DONE, RUNNING]
    old = pr.data["headRefOid"]
    g, gh, clock, _ = _waiting(pr, {"headRefOid": "c" * 40, "statusCheckRollup": [DONE]})
    assert _blocks(g) == {"ci"} and g.head == old
    assert _ci(g)["detail"] == f"the head moved from {old[:8]} to cccccccc while its CI was awaited (20 s): gate " \
                               "the new head"
    assert gh.reads == 2


def test_a_failed_check_never_waits_nor_does_a_gate_that_blocks_elsewhere(pr):
    failed = {**DONE, "name": "lint", "conclusion": "FAILURE"}
    review.stamp(pr.data["headRefOid"], 0, 0)
    pr.data["statusCheckRollup"] = [failed, RUNNING]
    g, gh, clock, _ = _waiting(pr, {"statusCheckRollup": [failed, DONE]})
    assert _blocks(g) == {"ci"} and gh.reads == 1 and clock.slept == []
    assert _ci(g)["detail"] == "running: release-check; failed: lint (failure)"
    pr.data.update(statusCheckRollup=[DONE, RUNNING], isDraft=True)   # open blocks: the wait would change nothing
    g, gh, clock, _ = _waiting(pr, {"statusCheckRollup": [DONE]})
    assert _blocks(g) == {"ci", "open"} and gh.reads == 1 and clock.slept == []


def test_no_wait_or_a_zero_wait_blocks_a_running_check_at_once(pr):
    review.stamp(pr.data["headRefOid"], 0, 0)
    pr.data["statusCheckRollup"] = [DONE, RUNNING]
    gh = Gh(pr, {"statusCheckRollup": [DONE]})
    g = mergeready.gate(pr.repo, "7", "owner/lab", view=gh, cfg=CFG)   # --no-wait: no CiWait
    assert _blocks(g) == {"ci"} and _ci(g)["detail"] == "running: release-check" and gh.reads == 1
    g, gh, clock, _ = _waiting(pr, {"statusCheckRollup": [DONE]}, seconds=0)
    assert _blocks(g) == {"ci"} and gh.reads == 1 and clock.slept == []


def test_gh_down_or_answering_garbage_during_the_wait_is_retried_then_named(pr):
    review.stamp(pr.data["headRefOid"], 0, 0)
    pr.data["statusCheckRollup"] = [DONE, RUNNING]
    down = mergeready.GateError("gh pr view 7: HTTP 502")
    g, gh, clock, _ = _waiting(pr, down, {"statusCheckRollup": "garbage"}, {"statusCheckRollup": [DONE]})
    assert g.ready and gh.reads == 5, g.checks   # down, garbage, then green: retried; then the gate again
    pr.data["statusCheckRollup"] = [DONE, RUNNING]
    g, gh, clock, _ = _waiting(pr, down, seconds=40)
    assert _blocks(g) == {"ci"}
    assert _ci(g)["detail"] == ("running: release-check: still running after waiting 40 s (merge.ci_wait_seconds "
                                "40); the last read: gh pr view 7: HTTP 502")


def test_the_wait_reads_merge_ci_wait_seconds_and_ci_poll_seconds_bad_values_default():
    w = mergeready.ci_wait_of(CFG)
    assert (w.seconds, w.poll) == (mergeready.CI_WAIT, mergeready.CI_POLL) == (2700, 20)   # the engine's Windows CI
    cfg = config.Config(None, Path("."), {"merge": {"ci_wait_seconds": 0, "ci_poll_seconds": 5}})
    assert (mergeready.ci_wait_of(cfg).seconds, mergeready.ci_wait_of(cfg).poll) == (0, 5)
    for bad in ("600", True, -1, 10 ** 6, None):
        cfg = config.Config(None, Path("."), {"merge": {"ci_wait_seconds": bad, "ci_poll_seconds": bad}})
        assert (mergeready.ci_wait_of(cfg).seconds, mergeready.ci_wait_of(cfg).poll) == (2700, 20), bad



def test_brain_merge_ready_awaits_a_running_check_and_no_wait_refuses_at_once(pr, monkeypatch, capsys):
    review.stamp(pr.data["headRefOid"], 0, 0)
    pr.data["statusCheckRollup"] = [DONE, RUNNING]
    gh, clock = Gh(pr, {"statusCheckRollup": [DONE]}), Clock()
    monkeypatch.setattr(mergeready, "gh_view", gh)
    real = mergeready.ci_wait_of
    monkeypatch.setattr(mergeready, "ci_wait_of", lambda cfg=None, **kw: real(
        CFG, **{**kw, "clock": clock, "sleep": clock.sleep}))
    args = ["merge-ready", "7", "--repo-dir", str(pr.repo), "--slug", "owner/lab", "--no-fetch"]
    assert cli.main([*args, "--no-wait"]) == 1 and gh.reads == 1
    assert "running: release-check" in capsys.readouterr().out
    gh.reads = 0
    assert cli.main(args) == 0 and clock.slept == [20]
    captured = capsys.readouterr()
    assert "READY" in captured.out and "waiting for it" in captured.err


STORE = "notes/graph/nodes/work.yaml"
WI_A = '- {{id: wi-a, type: WorkItem, status: {}, title: "A", props: {{{}}}}}\n'


def test_a_field_both_sides_changed_stops_no_merge_and_a_real_loss_still_does(pr, make_repo, tmp_path, monkeypatch):
    """wi-brain-mergeready-loses: the resolution had to choose a status, so it is said, to check by eye; the priority
    main alone set is lost when the head does not hold it."""
    reg = tmp_path / "projects.yaml"
    reg.write_text(f"lab: {{root: {pr.repo.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    pr.on_main({"notes/graph/schema.yaml": "node_types: [WorkItem]\n", STORE: WI_A.format("todo", "")})
    run_git(pr.repo, "fetch", "-q", "origin")
    run_git(pr.repo, "merge", "-q", "--no-edit", "origin/main")
    make_repo.commit(pr.repo, {STORE: WI_A.format("done", "")}, msg="the branch closes wi-a")
    wi_b = WI_A.format("todo", "").replace("wi-a", "wi-b")
    pr.on_main({STORE: WI_A.format("doing", "priority: P1") + wi_b})
    run_git(pr.repo, "fetch", "-q", "origin")
    run_git(pr.repo, "merge", "-q", "--no-commit", "-s", "ours", "origin/main")
    said = []
    # main's two changes kept, then the field dropped, then the node
    for props, new in (("priority: P1", wi_b), ("", wi_b), ("priority: P1", "")):
        pr.data["headRefOid"] = make_repo.commit(pr.repo, {STORE: WI_A.format("done", props) + new}, msg="resolved")
        run_git(pr.repo, "push", "-q", "origin", "feat")
        review.stamp(pr.data["headRefOid"], 0, 0)
        g = _gate(pr)
        said.append((_blocks(g), next(c["detail"] for c in g.checks if c["check"] == "merge-check")))
    assert said[0] == (set(), "nothing the base brought is lost; 1 field(s) both sides changed, to check by eye "
                              "(wi-a status)")
    assert said[1] == ({"merge-check"}, "1 line(s) or node change(s) and 0 node id(s) of the base lost; 1 field(s) "
                                        "both sides changed, to check by eye (wi-a status)")
    assert said[2] == ({"merge-check"}, "0 line(s) or node change(s) and 1 node id(s) of the base lost; 1 field(s) "
                                        "both sides changed, to check by eye (wi-a status)")
    g = mergeready.Gate(7, "owner/lab", "a" * 40, "main")   # what the merger repeats in a merge's reason
    assert mergeready.by_eye(g) == ""
    g.add("merge-check", True, said[0][1])
    assert mergeready.by_eye(g) == "; 1 field(s) both sides changed, to check by eye (wi-a status)"


def _run(run, conclusion, at, name="tests", flow="CI", trigger="pull_request #7"):
    return {"trigger": trigger, "__typename": "CheckRun", "workflowName": flow, "name": name, "conclusion": conclusion,
            "status": "COMPLETED" if conclusion else "IN_PROGRESS", "startedAt": f"2026-12-25T{at}:00Z",
            "detailsUrl": f"https://github.com/owner/lab/actions/runs/{run}/job/9{run}"}


OLD_RED = _run(1, "FAILURE", "00:01")


@pytest.mark.parametrize("later, left", [
    (_run(2, "SUCCESS", "03:00"), ["SUCCESS"]),            # the PR reopened: the same commit, green since
    (_run(2, "", "03:00"), [""]),                          # running: awaited, not refused at once
    (_run(2, "SKIPPED", "03:00"), ["FAILURE", "SKIPPED"]),   # it ran nothing: it answers nothing
    (_run(2, "FAILURE", "03:00"), ["FAILURE", "FAILURE"]),
    (_run(1, "SUCCESS", "03:00"), ["FAILURE", "SUCCESS"]),   # two jobs of one name in one run
    (_run(2, "SUCCESS", "00:00"), ["FAILURE", "SUCCESS"]),   # green first, red since
    (_run(0, "SUCCESS", "03:00"), ["FAILURE", "SUCCESS"]),   # an older run run again: its merge commit is the old one
    (_run(2, "SUCCESS", "03:00", trigger="push #7"), ["FAILURE", "SUCCESS"]),   # it tested the head alone
    (_run(2, "SUCCESS", "03:00", trigger="pull_request #8"), ["FAILURE", "SUCCESS"]),   # another base
    (_run(2, "SUCCESS", "03:00", trigger=""), ["FAILURE", "SUCCESS"]),
    (_run(2, "SUCCESS", "03:00", name="lint"), ["FAILURE", "SUCCESS"]),
    (_run(2, "SUCCESS", "03:00", flow="Nightly"), ["FAILURE", "SUCCESS"]),
    ({**_run(2, "SUCCESS", "03:00"), "detailsUrl": "https://ci.example/2"}, ["FAILURE", "SUCCESS"])])
def test_an_old_red_run_is_left_out_once_a_later_run_of_the_same_commit_answers_it(later, left):
    """wi-brain-merge-gate-superseded-run, in either order of GitHub's list."""
    for rollup in ([OLD_RED, later], [later, OLD_RED]):
        assert sorted(c["conclusion"] for c in mergeready.ci_checks(rollup)) == sorted(left)
        assert mergeready.ci(rollup)[0] is (left == ["SUCCESS"])
        assert mergeready._running_only(rollup) is (left == [""])


def test_the_trigger_of_a_run_is_read_only_where_a_later_run_may_answer_and_the_gate_says_what_it_left_out(pr):
    def data(*rows):
        return {"url": "https://github.com/owner/lab/pull/7",
                "statusCheckRollup": [{k: v for k, v in r.items() if k != "trigger"} for r in rows]}
    asked = []

    def read(slug, run, cwd):
        asked.append((slug, run))
        return "pull_request #7"
    green = _run(12, "SUCCESS", "03:00")
    red, lint = _run(9, "FAILURE", "00:01"), _run(9, "FAILURE", "00:01", name="lint")
    assert mergeready.ci(data(red, green)["statusCheckRollup"])[0] is False   # unread: it still counts
    d = mergeready.with_triggers(data(red, green, lint), "", read=read)
    assert asked == [("owner/lab", 9), ("owner/lab", 12)]
    assert mergeready.ci(d["statusCheckRollup"])[1] == (
        "failed: lint (failure); left out: tests (failure in run 9), answered by run 12")
    asked.clear()
    mergeready.with_triggers(data(lint, green), "owner/lab", read=read)
    assert asked == []
    pr.data["statusCheckRollup"] = mergeready.with_triggers(data(red, green), "owner/lab",
                                                            read=read)["statusCheckRollup"]
    review.stamp(pr.data["headRefOid"], 0, 0)
    g = _gate(pr)
    assert g.ready and {c["check"]: c["detail"] for c in g.checks}["ci"] == (
        "1 check(s) green; left out: tests (failure in run 9), answered by run 12")


@pytest.mark.parametrize("out, rc, said", [
    ('{"event": "pull_request", "pull_requests": [{"number": 7}]}', 0, "pull_request #7"),
    ('{"event": "pull_request", "pull_requests": []}', 0, ""),
    ('{"event": "push", "pull_requests": [{"number": 7}, {"number": 8}]}', 0, ""),
    ('[]', 0, ""), ("not json", 0, ""), ("", 1, "")])
def test_what_started_a_run_is_its_event_and_its_one_pr_or_nothing(monkeypatch, out, rc, said):
    import subprocess
    monkeypatch.setattr(mergeready.subprocess, "run", lambda a, **k: subprocess.CompletedProcess(a, rc, out, ""))
    assert mergeready._trigger("owner/lab", 3, None) == said

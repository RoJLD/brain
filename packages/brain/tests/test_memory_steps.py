"""The memory sync's pass over the notes and its export, step by step (brain.memory_pass), with a fake Sync: the
branches test_memory's end-to-end runs do not reach (a conflict a PR someone else works on already carries, gh failing
while that is checked, a branch whose tree already holds the files, the PR the last run opened)."""

from brain import memory, memory_pass

DAY = "2026-11-02"
MAIN = "m" * 40


class FakeSync:
    """The parts of memory.Sync the pass and the export call; every git and gh call recorded."""

    def __init__(self, prs=None, prs_error=None, heads=None, trees=None, push_ok=(True,)):
        self.machine = "box"
        self.day = DAY
        self.day_branch = f"memory/box/{DAY}"
        self.branch = self.day_branch
        self.heads = heads or {}
        self.trees = trees or {}
        self.prs = prs or {}
        self.prs_error = prs_error
        self.push_ok = list(push_ok)
        self.calls = []

    def conflict_open(self, branch):
        return True

    def conflict_merged(self, branch):
        return False

    def open_prs(self):
        self.calls.append("open_prs")
        if self.prs_error:
            raise self.prs_error
        return self.prs

    def own_head(self, branch, pr, state):
        return memory.Sync.own_head(self, branch, pr, state)

    def build(self, main, files):
        self.calls.append("build")
        return "tree-1"

    def commit(self, tree, main, message):
        self.calls.append(("commit", message))
        return "c" * 40

    def push(self, commit, state):
        self.calls.append(("push", self.branch))
        return self.push_ok.pop(0)

    def git(self, *args):
        self.calls.append(("git",) + args)

    def pick_branch(self, state, skip=()):
        left = [b for b in (self.day_branch, f"{self.day_branch}-2") if b in skip]
        self.branch = f"{self.day_branch}-{len(left) + 1}" if left else self.day_branch
        return left

    def open_pr(self, title, body, state, report=None):
        self.calls.append(("open_pr", title))
        return "https://example.invalid/pr/1"


def _pass(s, local, on_main=None, entries=None, left=None, exporting=True, state=None):
    report = memory.Report(s.machine, s.day, s.branch, left=list(left or []))
    state = state if state is not None else {}
    return memory_pass.Pass(s, state, report, entries if entries is not None else {}, local, on_main or {}, {}, {},
                            {}, {"k1"}, list(left or []), sorted(set(local) | set(on_main or {})),
                            exporting=exporting)


def _conflict(branch):
    """A note both sides changed since the base, flagged on ``branch`` at these versions."""
    local = {"k1/a.md": b"mine\n"}
    lb, mb = memory.blob_id(local["k1/a.md"]), "b" * 40
    entries = {"k1/a.md": {"base": "0" * 40, "conflict": {"local": lb, "main": mb, "branch": branch}}}
    return local, {"k1/a.md": mb}, entries


def test_a_conflict_a_pr_someone_else_pushed_to_carries_is_not_carried_again():
    s = FakeSync(prs={"memory/box/2026-11-01": {"number": 3, "headRefOid": "x"}})
    local, on_main, entries = _conflict("memory/box/2026-11-01")
    run = _pass(s, local, on_main, entries, left=["memory/box/2026-11-01"])
    run.note("k1/a.md")
    assert run.report.actions["k1/a.md"] == "conflict"
    assert run.report.conflicts == ["k1/a.md"]
    assert run.files == {} and run.conflicts == []
    assert entries["k1/a.md"]["conflict"]["branch"] == "memory/box/2026-11-01"   # the flag kept as it was


def test_a_conflict_whose_pr_gh_cannot_list_is_carried_on_this_branch():
    s = FakeSync(prs_error=memory.SyncError("gh: not logged in"))
    local, on_main, entries = _conflict("memory/box/2026-11-01")
    run = _pass(s, local, on_main, entries)
    run.note("k1/a.md")
    side = "memory/k1/a.conflict-box.md"
    assert run.files == {side: b"mine\n"}
    assert run.conflicts == [("k1/a.md", f"`box`'s version is `{side}`")]
    assert entries["k1/a.md"]["conflict"]["branch"] == s.branch


def test_a_conflict_flagged_on_this_runs_own_branch_is_carried_again_without_asking_gh():
    s = FakeSync()
    local, on_main, entries = _conflict(f"memory/box/{DAY}")
    run = _pass(s, local, on_main, entries)
    run.note("k1/a.md")
    assert "open_prs" not in s.calls
    assert list(run.files) == ["memory/k1/a.conflict-box.md"]


def test_a_note_with_a_secret_stays_here_and_its_hit_is_reported_without_the_line():
    s = FakeSync()
    secret = "token ghp_" + "a1B2c3D4e5" * 4
    run = _pass(s, {"k1/a.md": f"line\n{secret}\n".encode()})
    run.note("k1/a.md")
    assert run.report.actions["k1/a.md"] == "secret"
    assert run.files == {}
    assert run.report.hits and all(secret not in h for h in run.report.hits)


def test_a_branch_whose_tree_already_holds_the_files_is_not_pushed_again():
    ref = f"refs/heads/memory/box/{DAY}"
    s = FakeSync(heads={ref: "h" * 40}, trees={ref: "tree-1"})
    run = _pass(s, {"k1/a.md": b"mine\n"})
    run.note("k1/a.md")
    assert memory_pass.push(run, MAIN, None) == (True, ())
    assert s.calls == ["build"]
    assert run.report.pushed is False


def test_the_branch_already_pushed_with_these_files_reuses_the_pr_the_last_run_opened():
    ref = f"refs/heads/memory/box/{DAY}"
    s = FakeSync(heads={ref: "h" * 40})
    run = _pass(s, {"k1/a.md": b"mine\n"})
    run.note("k1/a.md")
    digest = memory.blob_id(memory_pass.json.dumps(sorted((p, memory.blob_id(d)) for p, d in run.files.items()))
                            .encode("utf-8"))
    run.state.update(pushed={s.branch: {"commit": "h" * 40, "main": MAIN, "files": digest}},
                     prs={s.branch: "https://example.invalid/pr/7"})
    memory_pass.export(run, MAIN, None)
    assert run.report.pr == "https://example.invalid/pr/7"
    assert s.calls == []   # no git, no gh


def test_a_lost_lease_moves_the_export_and_its_conflicts_to_the_next_branch():
    s = FakeSync(push_ok=(False, True))
    local, on_main, entries = _conflict("memory/box/2026-11-01")
    s.prs_error = ValueError("bad json")
    run = _pass(s, local, on_main, entries)
    run.note("k1/a.md")
    saved = []
    memory_pass.export(run, MAIN, saved.append)
    second = f"memory/box/{DAY}-2"
    assert [c for c in s.calls if c[0] == "push"] == [("push", f"memory/box/{DAY}"), ("push", second)]
    assert run.report.left == [f"memory/box/{DAY}"] and run.report.branch == second and run.report.pushed
    assert entries["k1/a.md"]["conflict"]["branch"] == second
    assert run.state["pushed"][second]["commit"] == "c" * 40 and saved == [run.state]
    assert ("open_pr", f"Memory from box, {DAY} (1 conflict(s) kept on both sides)") in s.calls


def test_the_commit_message_lists_each_change_then_each_conflict():
    s = FakeSync()
    run = _pass(s, {})
    run.changes = [("memory/k1/a.md", "new")]
    run.conflicts = [("k1/b.md", "x")]
    assert memory_pass.commit_message(run) == (f"Memory from box, {DAY} (1 conflict(s) kept on both sides)\n\n"
                                               "memory/k1/a.md (new)\nmemory/k1/b.md (conflict)\n")


def test_prune_keeps_two_weeks_of_branches_and_imports():
    s = FakeSync()
    run = _pass(s, {}, state={"prs": {"memory/box/2026-10-01": 1, f"memory/box/{DAY}-2": 2},
                              "imports": {"k1/a.md": {"at": "2026-10-01T00:00"}, "k1/b.md": {"at": f"{DAY}T01:00"}}})
    run.notes = {"k1/a.md": None, "k9/c.md": None}
    memory_pass.prune(run)
    assert run.state["prs"] == {f"memory/box/{DAY}-2": 2}
    assert list(run.state["imports"]) == ["k1/b.md"]
    assert run.state["unmapped"] == ["k9"] and run.state["pushed"] == {} and run.state["bodies"] == {}

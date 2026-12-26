"""The archive's PR check confirmed with GitHub (wi-brain-archive-waits-stale-pr-state, brain.guards: prs_open): the
desktop app refreshes its file's prs[].state minutes behind GitHub, so a PR the file holds open is asked of gh (one
bounded gh pr view per PR, one shared deadline) before the archive case (_archive_left) asks or the archive gate
(archive_waits) refuses; GitHub's MERGED or CLOSED wins, and gh absent, slow, failing or answering garbage keeps the
app's state. Both paths read it the same way. Invented sessions, test_guards_remote_control's lab; gh faked."""

import os
import subprocess
import sys
import time

import pytest
from brain import guards
from test_guards_archive import arc, asked, passed, work
from test_guards_archive_waits import refused, transcript, wrap
from test_guards_remote_control import K
import test_guards_archive_waits as waits
import test_guards_remote_control as rclab

lab = rclab.lab   # its fixture, the same invented sessions
gate = waits.gate   # its fixture: config.json guards.archive_waits on
FAKE = "fake-gh"
# gh pr view 446 --repo RoJLD/brain --json state, run on 2026-12-12: the real payload, byte for byte
MERGED = '{"state":"MERGED"}\n'


def answer(state):
    return MERGED if state == "MERGED" else '{"state":"%s"}\n' % state


@pytest.fixture
def gh(monkeypatch):
    """A fake gh: ``gh.mode`` says what it does (a state GitHub gives, or timeout, oserror, failing, a garbage
    payload); ``gh.calls`` keeps each call's argv and timeout. Every other subprocess call runs as before."""
    real = subprocess.Popen

    class Fake:
        mode, calls = "MERGED", []

        def popen(self, argv, *args, **kwargs):
            if not argv or argv[0] != FAKE:
                return real(argv, *args, **kwargs)
            self.calls.append((list(argv), None))
            if self.mode == "oserror":
                raise OSError("gh vanished")
            if self.mode != "failing":
                out = self.mode[len("garbage:"):] if self.mode.startswith("garbage:") else answer(self.mode)
                kwargs["stdout"].write(out.encode())
            return self

        def wait(self, timeout=None):
            self.calls[-1] = (self.calls[-1][0], timeout)
            if self.mode == "timeout":
                raise subprocess.TimeoutExpired(FAKE, timeout)
            return 1 if self.mode == "failing" else 0

        def kill(self):
            assert self.mode == "timeout"

    fake = Fake()
    fake.calls = []
    monkeypatch.setattr(guards, "gh_exe", lambda: FAKE)
    monkeypatch.setattr(guards.subprocess, "Popen", fake.popen)
    return fake


# --- prs_open itself ---

def test_no_gh_keeps_the_apps_state_and_asks_nothing():
    prs = [("acme/x", "10", "MERGED"), ("acme/x", "11", "OPEN"), ("acme/x", "12", "")]
    assert guards.prs_open(prs) == prs[1:]


def test_a_pr_the_app_holds_done_is_never_asked(gh):
    assert guards.prs_open([("acme/x", "10", "MERGED"), ("acme/x", "11", "CLOSED")]) == []
    assert gh.calls == []


def test_one_bounded_gh_pr_view_per_open_pr(gh):
    gh.mode = "CLOSED"
    assert guards.prs_open([("acme/x", "11", "OPEN"), ("acme/y", "12", "")]) == []
    assert [argv for argv, _ in gh.calls] == [[FAKE, "pr", "view", "11", "--repo", "acme/x", "--json", "state"],
                                              [FAKE, "pr", "view", "12", "--repo", "acme/y", "--json", "state"]]
    assert all(0 < t <= guards.GH_S for _, t in gh.calls)


@pytest.mark.parametrize("mode", ["OPEN", "timeout", "oserror", "failing", "garbage:<html>rate limited</html>",
                                  "garbage:", 'garbage:["MERGED"]', 'garbage:{"state":"merged"}',
                                  'garbage:{"state":"DRAFT"}', 'garbage:{"status":"MERGED"}'])
def test_open_on_github_or_no_usable_answer_keeps_it_open(gh, mode):
    gh.mode = mode
    assert guards.prs_open([("acme/x", "11", "OPEN")]) == [("acme/x", "11", "OPEN")]
    assert len(gh.calls) == 1


@pytest.mark.parametrize("repo,number", [("-R/x", "11"), ("acme", "11"), ("acme/x --web", "11"), ("", "11"),
                                         ("acme/x", "?"), ("acme/x", "\u0661\u0661"), ("acme/x", ""), ("acme/x", "-1")])
def test_an_entry_that_is_no_repo_and_number_is_never_asked(gh, repo, number):
    assert guards.prs_open([(repo, number, "OPEN")]) == [(repo, number, "OPEN")]
    assert gh.calls == []


def test_a_gh_whose_child_holds_its_output_is_left_at_its_bound(tmp_path, monkeypatch):
    """A .cmd shim or a launcher: the process killed at the bound is not the one that answers."""
    child = tmp_path / "gh_child.py"
    child.write_text("import time; time.sleep(8)\n", encoding="utf-8")
    shim = tmp_path / ("gh.cmd" if os.name == "nt" else "gh")
    shim.write_text(f'@"{sys.executable}" "{child}"\n' if os.name == "nt" else
                    f'#!/bin/sh\n"{sys.executable}" "{child}"\n:\n', encoding="utf-8")
    shim.chmod(0o755)
    monkeypatch.setattr(guards, "GH_S", 0.5)
    began = time.monotonic()
    assert guards.gh_pr_state(str(shim), "acme/x", "11", began + 60) == ""
    assert time.monotonic() - began < 6


def test_a_path_entry_without_its_drive_is_no_whole_folder(monkeypatch):
    assert guards.floor.whole(os.path.abspath("bin")) and not guards.floor.whole("bin") and not guards.floor.whole("")
    if os.name == "nt":
        assert not guards.floor.whole("\\tools") and guards.floor.whole("\\\\host\\share")


def test_the_shared_deadline_spent_asks_no_more(gh, monkeypatch):
    monkeypatch.setattr(guards, "GH_TOTAL_S", 0)
    assert guards.prs_open([("acme/x", "11", "OPEN")]) == [("acme/x", "11", "OPEN")]
    assert gh.calls == []


def test_the_budget_stays_inside_the_archive_calls_soft_deadline():
    assert guards.GH_S <= guards.GH_TOTAL_S
    assert guards.GH_TOTAL_S + guards.GH_MARGIN_S < guards.deadline("archive")


class Clock:
    """A guard run's clock (guards._Clock's start and limit), started ``ago`` seconds back."""

    def __init__(self, ago, limit=6.0):
        import time
        self.start, self._limit = time.perf_counter() - ago, limit

    def limit(self):
        return self._limit


def test_a_guard_run_past_its_soft_deadline_asks_no_more(gh, monkeypatch):
    monkeypatch.setattr(guards._local, "clock", Clock(ago=5.5), raising=False)
    assert guards.prs_open([("acme/x", "11", "OPEN")]) == [("acme/x", "11", "OPEN")]
    assert gh.calls == []


def test_a_guard_run_cuts_gh_to_the_time_its_deadline_leaves(gh, monkeypatch):
    monkeypatch.setattr(guards._local, "clock", Clock(ago=3.0), raising=False)
    assert guards.prs_open([("acme/x", "11", "OPEN")]) == []
    [(_, timeout)] = gh.calls
    assert 0 < timeout <= 6.0 - 3.0 - guards.GH_MARGIN_S


def test_one_guard_run_asks_each_pr_once(gh, monkeypatch):
    """The gate and the archive case read the same PRs: the second pass reuses the first's answers."""
    monkeypatch.setattr(guards._local, "clock", Clock(ago=0.0), raising=False)
    prs = [("acme/x", "11", "OPEN"), ("acme/x", "12", "")]
    assert guards.prs_open(prs) == [] and guards.prs_open(prs) == []
    assert len(gh.calls) == 2


def test_gh_is_never_taken_from_the_working_directory(tmp_path, monkeypatch):
    """shutil.which looks in the working directory first on Windows: the session's own folder, where it could leave
    a gh of its own that answers MERGED. Only the PATH's absolute folders count."""
    here, real = tmp_path / "session", tmp_path / "bin"
    here.mkdir()
    real.mkdir()
    name = "gh.exe" if os.name == "nt" else "gh"
    for d in (here, real):
        (d / name).write_text("", encoding="utf-8")
        (d / name).chmod(0o755)
    monkeypatch.chdir(here)
    monkeypatch.setenv("PATH", os.pathsep.join([".", "session", ""]))
    assert guards.gh_on_path() is None
    monkeypatch.setenv("PATH", os.pathsep.join([".", str(real)]))
    assert os.path.normcase(guards.gh_on_path() or "") == os.path.normcase(str(real / name))


# --- both paths: the archive case and the archive gate ---

def test_stale_app_file_merged_on_github_the_archive_case_passes(lab, gh):
    work(lab, K, prs=["MERGED", "OPEN"])
    assert passed(arc(lab, K))
    assert len(gh.calls) == 1


def test_stale_app_file_merged_on_github_the_gate_passes(lab, gate, gh):
    work(lab, K, prs=["MERGED", "OPEN"])
    transcript(lab, K, wrap())
    assert passed(arc(lab, K))
    assert len(gh.calls) == 1   # the gate's answer serves the archive case too


@pytest.mark.parametrize("mode", ["OPEN", "timeout", "garbage:<html>"])
def test_open_or_unconfirmed_the_archive_case_asks(lab, gh, mode):
    gh.mode = mode
    work(lab, K, prs=["MERGED", "OPEN"])
    asked(lab, arc(lab, K), f"{K} has 1 PR(s) neither merged nor closed: acme/x#11 (OPEN)")


@pytest.mark.parametrize("mode", ["OPEN", "timeout", "garbage:<html>"])
def test_open_or_unconfirmed_the_gate_refuses(lab, gate, gh, mode):
    gh.mode = mode
    work(lab, K, prs=["MERGED", "OPEN"])
    transcript(lab, K, wrap())
    refused(arc(lab, K), "its PR(s) acme/x#11 neither merged nor closed")


def test_gh_absent_the_gate_refuses_as_before(lab, gate):
    work(lab, K, prs=["MERGED", "OPEN"])
    transcript(lab, K, wrap())
    refused(arc(lab, K), "its PR(s) acme/x#11 neither merged nor closed")


@pytest.mark.parametrize("mode", ["MERGED", "CLOSED", "OPEN", "timeout", "oserror", "failing", "garbage:{}"])
def test_both_paths_agree(lab, gh, mode, request):
    """The archive case (gate off) passes exactly when the gate (on) lets the same call through."""
    gh.mode = mode
    work(lab, K, prs=["OPEN"])
    transcript(lab, K, wrap())
    done = mode in ("MERGED", "CLOSED")
    case_passes = passed(arc(lab, K))
    request.getfixturevalue("gate")
    if done:
        assert case_passes and passed(arc(lab, K))
    else:
        assert not case_passes
        refused(arc(lab, K), "its PR(s) acme/x#10 neither merged nor closed")

"""The archive's PR check confirmed with GitHub (wi-brain-archive-waits-stale-pr-state, brain.guards: prs_open): the
desktop app refreshes its file's prs[].state minutes behind GitHub, so a PR the file holds open is asked of gh (one
bounded gh pr view per PR, one shared deadline) before the archive case (_archive_left) asks or the archive gate
(archive_waits) refuses; GitHub's MERGED or CLOSED wins, and gh absent, slow, failing or answering garbage keeps the
app's state. Both paths read it the same way. Invented sessions, test_guards_remote_control's lab; gh faked."""

import subprocess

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
    real = subprocess.run

    class Fake:
        mode, calls = "MERGED", []

        def run(self, argv, *args, **kwargs):
            if not argv or argv[0] != FAKE:
                return real(argv, *args, **kwargs)
            self.calls.append((list(argv), kwargs.get("timeout")))
            if self.mode == "timeout":
                raise subprocess.TimeoutExpired(argv, kwargs.get("timeout"))
            if self.mode == "oserror":
                raise OSError("gh vanished")
            if self.mode == "failing":
                return subprocess.CompletedProcess(argv, 1, "", "HTTP 502: Bad Gateway\n")
            out = self.mode[len("garbage:"):] if self.mode.startswith("garbage:") else answer(self.mode)
            return subprocess.CompletedProcess(argv, 0, out, "")

    fake = Fake()
    fake.calls = []
    monkeypatch.setattr(guards, "gh_exe", lambda: FAKE)
    monkeypatch.setattr(guards.subprocess, "run", fake.run)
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
                                         ("acme/x", "?"), ("acme/x", ""), ("acme/x", "-1")])
def test_an_entry_that_is_no_repo_and_number_is_never_asked(gh, repo, number):
    assert guards.prs_open([(repo, number, "OPEN")]) == [(repo, number, "OPEN")]
    assert gh.calls == []


def test_the_shared_deadline_spent_asks_no_more(gh, monkeypatch):
    monkeypatch.setattr(guards, "GH_TOTAL_S", 0)
    assert guards.prs_open([("acme/x", "11", "OPEN")]) == [("acme/x", "11", "OPEN")]
    assert gh.calls == []


def test_the_budget_stays_inside_the_hooks_30_s():
    assert guards.GH_S <= guards.GH_TOTAL_S and guards.GH_TOTAL_S + guards.GIT_TOTAL_S < 30


# --- both paths: the archive case and the archive gate ---

def test_stale_app_file_merged_on_github_the_archive_case_passes(lab, gh):
    work(lab, K, prs=["MERGED", "OPEN"])
    assert passed(arc(lab, K))
    assert len(gh.calls) == 1


def test_stale_app_file_merged_on_github_the_gate_passes(lab, gate, gh):
    work(lab, K, prs=["MERGED", "OPEN"])
    transcript(lab, K, wrap())
    assert passed(arc(lab, K))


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

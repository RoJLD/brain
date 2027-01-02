"""The green PRs no one merges (brain.greenprs, wi-brain-green-pr-waiting): which open PRs wait, since when, on whose
word, and what one alert says of them; a gh that fails is said, never « none waiting »."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timedelta, timezone

import pytest
from brain import alerts, branches, config, greenprs, projects, review, status
from conftest import git_init, run_git

NOW = datetime(2026, 11, 2, 12, 0, tzinfo=timezone.utc)
SITE, LAB = "acme/site", "acme/lab"


def at(**ago) -> str:
    return (NOW - timedelta(**ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def check(conclusion="SUCCESS", status="COMPLETED", **ago):
    return {"__typename": "CheckRun", "name": "test", "status": status, "conclusion": conclusion,
            "completedAt": at(**(ago or {"hours": 7}))}


def pr(n, checks=None, **kw):
    """An open PR as gh pr list gives it: green for 7 h, no conflict, its head reviewed by no one here."""
    return {"number": n, "title": f"Change {n}", "isDraft": False, "mergeable": "MERGEABLE", "headRefOid": f"{n:040x}",
            "createdAt": at(days=3), "statusCheckRollup": [check()] if checks is None else checks,
            "files": [{"path": "src/x.py"}], **kw}


@pytest.fixture
def world(tmp_path, monkeypatch, brain_home):
    """Ada's brain and her two repos on GitHub, a gh that answers from ``world.prs`` (a list, or what it fails with)."""
    monkeypatch.setattr(alerts, "_now", lambda: NOW)
    monkeypatch.setattr(greenprs, "_LATEST", {})
    monkeypatch.setattr(greenprs, "AGAIN", 0)
    cfg = tmp_path / "config.json"
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    reg = {}
    for name, slug in (("brain", SITE), ("lab", LAB)):
        root = git_init(tmp_path / name)
        (root / "a.txt").write_text("a\n", encoding="utf-8")
        run_git(root, "add", "-A")
        run_git(root, "commit", "-qm", "base")
        run_git(root, "remote", "add", "origin", f"https://github.com/{slug}.git")
        reg[name] = {"root": root.as_posix()}
    (tmp_path / "projects.yaml").write_text(json.dumps(reg), encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))

    class World:
        prs = {SITE: [], LAB: []}
        calls: list = []

        def settings(self, **data):
            cfg.write_text(json.dumps({"v": 1, "identity": {"owner": "Ada", "kind": "person"}, **data}),
                           encoding="utf-8")

        def gh(self, args, cwd):
            slug = args[args.index("--repo") + 1]
            self.calls.append(slug)
            said = self.prs[slug]
            if isinstance(said, BaseException):
                raise said
            if isinstance(said, str):
                return subprocess.CompletedProcess(args, 1, "", said)
            if isinstance(said, tuple):   # what it answers first, then
                self.prs[slug] = said[1]
                said = said[0]
            return subprocess.CompletedProcess(args, 0, json.dumps(said), "")

        def read(self, now=NOW):
            return greenprs.alert(greenprs.run(now=now), now)
    w = World()
    w.calls = []
    w.prs = {SITE: [], LAB: []}
    w.settings()
    monkeypatch.setattr(branches, "_gh", w.gh)
    return w


def stamped(n, findings=0, fixed=0, note=""):
    review.stamp(f"{n:040x}", findings, fixed, note=note)
    f = review.stamp_file(f"{n:040x}")
    f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "at": at(hours=5)}), encoding="utf-8")


def test_a_green_reviewed_pr_is_listed_with_its_wait_and_whose_word_it_needs(world):
    stamped(12, findings=2, fixed=2)
    world.prs[SITE] = [pr(12)]
    level, text, since = world.read()
    assert (level, since) == ("warn", at(hours=5))   # the review came last
    assert text == "1 green PR(s) without conflict wait for a merge: acme/site#12 (5 h; Ada's word)"


@pytest.mark.parametrize("other", [
    pr(3, isDraft=True), pr(3, mergeable="CONFLICTING"), pr(3, checks=[check("FAILURE")]),
    pr(3, checks=[check(), check(status="IN_PROGRESS", conclusion="")]), pr(3, checks=[])])
def test_a_pr_that_waits_on_something_else_is_not_listed(world, other):
    world.prs[SITE] = [other]
    assert world.read() is None


def test_a_finding_left_open_waits_on_its_author(world):
    stamped(12, findings=2, fixed=1)
    world.prs[SITE] = [pr(12)]
    assert world.read() is None


def test_a_low_filed_as_an_item_leaves_the_pr_waiting_for_its_merge(world):
    stamped(12, findings=1, note="- low docs open: wi-site-typo, a word twice\n")
    world.prs[SITE] = [pr(12)]
    assert "acme/site#12" in world.read()[1]


def test_no_stamp_here_is_unknown_never_dropped_nor_called_unreviewed(world):
    """A stamp is a file of the machine that made it: this one cannot say that the review did not run."""
    world.prs[SITE] = [pr(12)]
    text = world.read()[1]
    assert "acme/site#12 (7 h; Ada's word; review: unknown on this machine)" in text and "unreviewed" not in text
    f = review.stamp_file(f"{12:040x}")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text('{"open": ', encoding="utf-8")   # cut: it says nothing either
    greenprs._LATEST.clear()
    greenprs.state_file().unlink()
    assert "review: unknown on this machine" in world.read()[1]


def test_the_longest_wait_comes_first_and_a_fresh_one_alone_raises_nothing(world):
    world.prs[SITE] = [pr(1, checks=[check(minutes=20)])]
    assert world.read() is None                                     # its merger may be at it
    world.prs[LAB] = [pr(n, checks=[check(hours=n)]) for n in range(2, 13)]
    level, text, _ = world.read(NOW + greenprs.EVERY)
    assert text.startswith("12 green PR(s)") and text.index("acme/lab#12") < text.index("acme/lab#11")
    assert "and 4 more" in text and "acme/site#1 " not in text


def test_what_is_not_known_yet_or_not_asked_is_said(world):
    world.settings(merge={"repos": {SITE: {"ci": False, "review_exempt": ["records/**"]}}})
    world.prs[SITE] = [pr(1, checks=[], files=[{"path": "records/x.yaml"}]),
                       pr(2, checks=[], mergeable="UNKNOWN", files=[{"path": "records/x.yaml"}, {"path": "a.py"}])]
    text = world.read()[1]
    assert "acme/site#1 (3 days; Ada's word; no CI in this repo)" in text   # records alone: no review asked
    assert ("acme/site#2 (3 days; Ada's word; review: unknown on this machine; no CI in this repo; conflicts: not "
            "computed yet by GitHub)") in text


def test_conflicts_github_had_not_computed_are_asked_about_again(world):
    """The first answer on a PR no one looked at lately is « unknown »: read on a real registry, five old PRs in
    conflict were listed as green ones that wait."""
    unknown = [pr(1, mergeable="UNKNOWN"), pr(2, mergeable="UNKNOWN")]
    world.prs[SITE] = (unknown, [pr(1, mergeable="CONFLICTING"), pr(2)])
    text = world.read()[1]
    assert "acme/site#2 (7 h" in text and "acme/site#1 " not in text and "not computed" not in text
    assert world.calls.count(SITE) == 2 and world.calls.count(LAB) == 1
    world.prs[SITE] = (unknown, "HTTP 502")   # the second read fails: the first stands, and says what it lacks
    assert "conflicts: not computed yet by GitHub" in world.read(NOW + greenprs.EVERY)[1]


def test_a_standing_authorization_and_another_machines_merger_are_named(world, monkeypatch):
    monkeypatch.setenv("BRAIN_HOST", "box-a")
    world.settings(merge={"repos": {SITE: {"merger": "box-b"}}},
                   run_modes={"auto": {"merge": {SITE: {"hold": ["schemas/**"]}}}})
    for n in (1, 2):
        stamped(n)
    world.prs[SITE] = [pr(1), pr(2, files=[{"path": "schemas/ddr.json"}])]
    text = world.read()[1]
    assert "acme/site#1 (5 h; Ada's word, or a coordinator's under run_modes.auto; merged by box-b)" in text
    assert "acme/site#2 (5 h; Ada's word; merged by box-b)" in text   # a file the authorization holds


@pytest.mark.parametrize("failure, why", [
    ("HTTP 401: Bad credentials", "gh pr list failed (HTTP 401: Bad credentials)"),
    (FileNotFoundError("gh"), "gh did not answer (FileNotFoundError)"),
    (subprocess.TimeoutExpired("gh", 60), "gh did not answer (TimeoutExpired)"),
    ({"message": "not a list"}, "gh pr list answered what cannot be read")])
def test_a_gh_that_fails_is_said_never_none_waiting(world, failure, why):
    world.prs = {SITE: failure, LAB: []}
    level, text, _ = world.read()
    assert level == "info" and f"acme/site ({why})" in text and "is not known" in text


def test_a_repo_not_read_keeps_its_last_reading_dated(world):
    world.prs = {SITE: [pr(12)], LAB: [pr(4)]}
    assert "2 green PR(s)" in world.read()[1]
    world.prs[SITE] = "HTTP 502"
    level, text, _ = world.read(NOW + greenprs.EVERY)
    assert level == "warn" and "acme/site#12 (8 h" in text and "as read 2026-11-02 12:00Z)" in text
    assert "not read: acme/site (gh pr list failed (HTTP 502))" in text
    world.prs[SITE] = []   # merged meanwhile: read again at the very next pass, and gone
    world.calls.clear()
    text = world.read(NOW + greenprs.EVERY + timedelta(minutes=5))[1]
    assert "acme/site" not in text and "acme/lab#4" in text
    assert world.calls == [SITE]   # the one that failed alone: the other's reading is five minutes old


def test_the_repos_are_read_once_in_half_an_hour_and_the_readings_outlive_the_process(world):
    world.prs[SITE] = [pr(12)]
    first = world.read()
    assert sorted(world.calls) == [LAB, SITE]
    greenprs._LATEST.clear()   # another process
    assert greenprs.alert(greenprs.last(), NOW) == first
    assert "read 2026-11-02 12:00Z, not since" in greenprs.alert(greenprs.last(), NOW + timedelta(days=2))[1]
    assert world.read(NOW + timedelta(minutes=29)) and len(world.calls) == 2
    assert world.read(NOW + greenprs.EVERY) and len(world.calls) == 4
    greenprs._LATEST.clear()
    greenprs.state_file().write_text('{"repos": [1]}', encoding="utf-8")   # not its shape: as none
    assert greenprs.last() == {}


def test_a_run_that_breaks_never_takes_the_pass_down(world, monkeypatch):
    monkeypatch.setattr(branches, "repos", lambda scope: 1 / 0)
    level, text, _ = world.read()
    assert level == "info" and "the read failed (ZeroDivisionError)" in text


def test_the_alerts_pass_carries_one_alert_and_quick_reads_no_network(world, monkeypatch):
    world.prs = {SITE: [pr(12)], LAB: [pr(4)]}
    monkeypatch.setattr(alerts, "read_scheduler", lambda *a, **k: {})
    monkeypatch.setattr(status, "_probes", lambda root, quick: (None, None))
    monkeypatch.setattr(status, "audit_of", lambda p, **k: {"skipped": "test"})
    projs = [projects.get("brain"), projects.get("lab")]

    def found(**kw):
        data = alerts.run(projs, **kw)
        return {d["project"]: [a for a in d["alerts"] if a["source"] == "green-pr"] for d in data["projects"]}
    assert found(quick=True) == {"brain": [], "lab": []} and world.calls == []   # never read here yet
    rows = found()
    (a,) = rows["brain"]
    assert (a["key"], a["level"], a["since"]) == ("green-prs", "warn", at(hours=7)) and rows["lab"] == []
    assert "acme/lab#4" in a["message"] and "acme/site#12" in a["message"]
    n = len(world.calls)
    assert found(quick=True) == rows and len(world.calls) == n
    found_ = alerts.green_pr_alerts(alerts.Config("brain", levels={"green-pr": "error"}), greenprs.last(), NOW)
    assert [x.level for x in found_] == ["error"] and "green-pr" in alerts.SOURCES


def test_the_word_is_the_owners_by_the_name_the_views_show(world):
    world.settings(identity={"owner": "Ada", "kind": "person", "display_name": "Ada L."})
    assert greenprs._word(SITE, config.load(), {"name": "auto", "merge": {}}, []) == "Ada L.'s word"

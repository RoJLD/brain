"""The rows of a project's repos (brain.alerts.checkout_rows, branch_rows): one that was not read says so. Its folder is not
there, or its git does not answer: it was left out, as if it held nothing."""

import pytest
from brain import alerts, branches, projects
from conftest import git_init


@pytest.fixture
def demo(tmp_path, monkeypatch):
    """demo spans site, beside it, and gone, which is not there; git answered for no branch and finds no dirty file."""
    for name in ("demo", "site"):
        git_init(tmp_path / name)
    (tmp_path / "projects.yaml").write_text(
        f"demo:\n  root: {(tmp_path / 'demo').as_posix()}\n"
        f"  repos: ['{(tmp_path / 'site').as_posix()}', '{(tmp_path / 'gone').as_posix()}']\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    monkeypatch.setattr(branches, "project_rows", lambda *a, **k: [])
    monkeypatch.setattr(alerts, "_porcelain", lambda path: ([], ""))
    return projects.load()["demo"]


def _names(rows):
    return {r["repo"] for r in rows}


def test_the_repos_a_probe_leaves_out_are_rows(demo, tmp_path):
    rows = {r["repo"]: r for r in alerts.branch_rows(demo)}
    assert rows["site"]["error"] == "git did not answer" and rows["gone"] == {
        "repo": "gone", "path": (tmp_path / "gone").as_posix(), "error": "not on this machine", "absent": True}
    assert [r["repo"] for r in alerts.checkout_rows(demo) if r.get("absent")] == ["gone"]


def test_a_repo_another_project_or_another_entry_says_has_no_row(demo, tmp_path, monkeypatch):
    here = str(tmp_path / "site")
    assert "site" not in _names(alerts.branch_rows(demo, alerts.Checkouts(branch_carrier={here: "lab"})))
    monkeypatch.setattr(branches, "project_rows", lambda *a, **k: [{"repo": "wt", "path": here, "hanging": []}])
    assert _names(alerts.branch_rows(demo)) == {"wt", "gone"}


def test_a_git_too_slow_to_say_whose_checkout_it_is_is_said_by_one_project(demo, tmp_path, monkeypatch):
    monkeypatch.setattr(alerts.paths, "main_checkout", lambda d: None)
    for rows in (alerts.checkout_rows(demo), alerts.branch_rows(demo)):
        assert {r["repo"]: r["error"] for r in rows} == {"site": "git did not answer", "gone": alerts.ABSENT}
    lab, scope = projects.Project(name="lab", root=demo.root, repos=[(tmp_path / "site").as_posix()]), alerts.Checkouts()
    assert "site" in _names(alerts.checkout_rows(demo, scope)) and alerts.checkout_rows(lab, scope) == []
    (tmp_path / "plain").mkdir()
    lab = projects.Project(name="lab", root=tmp_path / "plain")
    assert alerts.checkout_rows(lab) == [] == alerts.branch_rows(lab)   # no git repo there: nothing to read


def test_repos_that_cannot_be_listed_are_one_row_that_raises_nothing(demo, monkeypatch):
    lab = projects.Project(name="lab", root=demo.root, repos="bad")
    (row,) = alerts.checkout_rows(lab)
    assert "cannot be listed" in row["error"] and not row["repo"]
    assert alerts.checkout_alerts(alerts.Config("lab"), [row]) == []

    def unreachable(q, **k):
        raise OSError(1231, "unreachable")
    monkeypatch.setattr(projects, "repos_of", unreachable)
    assert alerts.checkouts().owners == {}


def test_a_git_that_fails_midway_is_an_error_not_a_repo_without_branches(monkeypatch):
    r = branches.RepoRef("demo", "demo", "/x", default="main", refs=["refs/heads/main"])
    failed = branches.subprocess.CompletedProcess([], 128, "", "fatal: bad\n")
    monkeypatch.setattr(branches, "_git", lambda *a, **k: failed)
    assert "git for-each-ref: fatal: bad" in branches.row(r, 14)["error"]

    def slow(*a, **k):
        raise branches.subprocess.TimeoutExpired("git", 60)
    monkeypatch.setattr(branches, "_git", slow)
    assert "TimeoutExpired" in branches.row(r, 14)["error"]

"""brain.branches on temporary repos: an origin, its clone as the main checkout; gh mocked, never a real remote.

The branch health indicator (wi-brain-branch-health), the code host's delete-at-merge setting and the archive step
before a remote branch is deleted (wi-brain-repo-auto-delete-branches).
"""

import io
import json
import os
import shutil
import subprocess
from datetime import datetime, timedelta, timezone

import pytest
from conftest import BRAIN, GIT_ENV, git_init, run_git

from brain import alerts, branches, cli, config, projects, tidy

TODAY = datetime.now(timezone.utc).strftime("%Y-%m-%d")


@pytest.fixture(autouse=True)
def _one_day(monkeypatch):
    """The archives are written on ``TODAY``, also when the run crosses midnight UTC after this file was loaded."""
    monkeypatch.setattr(branches, "today", lambda: TODAY)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A main checkout on main with an origin (origin/HEAD set), registered as project demo; gh answers nothing."""
    if not shutil.which("git"):
        pytest.skip("git not available")
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    origin = tmp_path / "origin.git"
    git_init(origin, bare=True)
    main = tmp_path / "main"
    main.mkdir()
    git_init(main)
    run_git(main, "config", "commit.gpgsign", "false")
    commit(main, "a.txt")
    run_git(main, "remote", "add", "origin", str(origin))
    run_git(main, "push", "-q", "-u", "origin", "main")
    run_git(main, "remote", "set-head", "origin", "main")
    reg = tmp_path / "projects.yaml"
    reg.write_text(f"demo: {{root: {main.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "appdata"))
    monkeypatch.delenv("CLAUDECODE", raising=False)
    monkeypatch.setattr(tidy, "_open_pr_heads", lambda repo: (set(), ""))
    monkeypatch.setattr(branches, "_gh", lambda args, cwd: pytest.fail(f"gh called: {args}"))
    with_config(tmp_path, monkeypatch, {})
    return main


def with_config(tmp_path, monkeypatch, section: dict):
    """config.json: the tests' owner, and ``section`` as its branches key."""
    cfg = tmp_path / "cfg" / "config.json"
    cfg.parent.mkdir(exist_ok=True)
    data = json.loads(BRAIN.read_text(encoding="utf-8"))
    data["branches"] = section
    cfg.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    return cfg


def commit(repo, name, days_ago: int = 0):
    (repo / name.replace("/", "-")).write_text(name + "\n", encoding="utf-8")
    run_git(repo, "add", "-A")
    env = {}
    if days_ago:
        when = (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%S+0000")
        env = {"GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", name], check=True, capture_output=True,
                   env={**os.environ, **GIT_ENV, **env}, timeout=60)
    return run_git(repo, "rev-parse", "HEAD").strip()


def branch(main, name, *, days_ago=0, push=False, keep_local=True, merge=False):
    run_git(main, "checkout", "-q", "-b", name)
    sha = commit(main, name + ".txt", days_ago)
    if push:
        run_git(main, "push", "-q", "origin", name)
    run_git(main, "checkout", "-q", "main")
    if merge:
        run_git(main, "merge", "-q", "--no-ff", "-m", f"merge {name}", name)
        run_git(main, "push", "-q", "origin", "main")
    if not keep_local:
        run_git(main, "branch", "-q", "-D", name)
    return sha


def heads(main):
    return {ln.split("refs/heads/")[1]: ln.split()[0]
            for ln in run_git(main, "ls-remote", "--heads", "origin").splitlines()}


def archive_refs(main):
    return {ln.split("\t")[1]: ln.split()[0]
            for ln in run_git(main, "ls-remote", "origin", "refs/archive/*").splitlines()}


def demo_repo():
    (r,) = branches.repos([projects.get("demo")])
    return r


def gh_prs(prs, calls=None):
    """A gh that answers pr list with ``prs`` and records every call."""
    def fake(args, cwd):
        if calls is not None:
            calls.append(args)
        if args[:2] == ["pr", "list"]:
            return subprocess.CompletedProcess(args, 0, json.dumps(prs), "")
        raise AssertionError(f"unexpected gh call {args}")
    return fake


# --- health ------------------------------------------------------------------------------------------------------

def test_the_signal_is_the_unmerged_idle_branches_not_the_total(repo):
    branch(repo, "feat/merged", days_ago=40, push=True, merge=True)
    old = branch(repo, "feat/old", days_ago=30, push=True, keep_local=False)
    branch(repo, "feat/local", days_ago=20)
    branch(repo, "feat/both", days_ago=25, push=True)
    branch(repo, "feat/new", days_ago=1, push=True)
    found, unmerged, total = branches.hanging(demo_repo(), 14)
    assert [h.branch for h in found] == ["feat/old", "feat/both", "feat/local"]   # oldest first
    assert {h.branch: h.where for h in found} == {"feat/old": "origin", "feat/both": "both", "feat/local": "local"}
    assert found[0].sha == old and found[0].days in (29, 30) and found[0].subject == "feat/old.txt"
    assert unmerged == 4                    # feat/new hangs too, but not for long
    assert total == 6                       # main and five branches, origin's and local names once each


def test_the_threshold_is_config_json_branches_idle_days(repo, tmp_path, monkeypatch):
    branch(repo, "feat/old", days_ago=30, push=True)
    assert branches.idle_days() == branches.IDLE_DAYS == 14
    with_config(tmp_path, monkeypatch, {"idle_days": 60})
    assert branches.idle_days() == 60
    assert branches.rows([projects.get("demo")])[0]["hanging"] == []
    with_config(tmp_path, monkeypatch, {"idle_days": 0})   # out of range: the default
    assert branches.idle_days() == 14


def test_each_hanging_branch_is_named_with_its_pr_and_a_squash_merged_one_is_not(repo, monkeypatch):
    branch(repo, "feat/closed", days_ago=30, push=True)
    squashed = branch(repo, "feat/squashed", days_ago=30, push=True)
    moved = branch(repo, "feat/moved-on", days_ago=30, push=True)
    calls = []
    monkeypatch.setattr(branches, "slug_of", lambda path: "acme/demo")
    monkeypatch.setattr(branches, "_gh", gh_prs([
        {"number": 3, "headRefName": "feat/closed", "headRefOid": "x", "state": "OPEN", "url": "u3"},
        {"number": 7, "headRefName": "feat/closed", "headRefOid": "y", "state": "CLOSED", "url": "u7"},
        {"number": 8, "headRefName": "feat/squashed", "headRefOid": squashed, "state": "MERGED", "url": "u8"},
        {"number": 9, "headRefName": "feat/moved-on", "headRefOid": moved[::-1], "state": "MERGED", "url": "u9"},
    ], calls))
    (d,) = branches.rows([projects.get("demo")], prs=True)
    assert len(calls) == 1 and calls[0][:4] == ["pr", "list", "--repo", "acme/demo"]
    by = {h["branch"]: h for h in d["hanging"]}
    assert set(by) == {"feat/closed", "feat/moved-on"}   # its tip on its merged PR's head: merged by a squash
    assert by["feat/closed"]["pr"] == {"number": 7, "state": "closed", "url": "u7"}   # the latest PR
    assert d["unmerged"] == 2 and d["prs_read"]
    text = "\n".join(branches.render([d]))
    assert "feat/closed  last commit" in text and "PR #7 closed u7" in text


def test_no_pr_is_claimed_when_gh_does_not_answer(repo, monkeypatch):
    branch(repo, "feat/old", days_ago=30, push=True)
    monkeypatch.setattr(branches, "slug_of", lambda path: "acme/demo")
    monkeypatch.setattr(branches, "_gh", lambda args, cwd: subprocess.CompletedProcess(args, 1, "", "HTTP 502"))
    (d,) = branches.rows([projects.get("demo")], prs=True)
    assert d["pr_note"] == "gh pr list failed (HTTP 502)" and not d["prs_read"]
    assert "no PR" not in "\n".join(branches.render([d]))
    (d,) = branches.rows([projects.get("demo")])          # not asked: gh is not called (the fixture fails it)
    assert d["hanging"] and d["pr_note"] == ""


def test_brain_health_branches_and_brain_branches_print_them(repo, capsys):
    out = io.StringIO()
    assert branches.health(project="demo", out=out) == 0
    assert out.getvalue().startswith("branches OK (0 branch(es) not merged and idle 14 days or more in 0 of 1 repo(s)")
    branch(repo, "feat/old", days_ago=30, push=True)
    assert cli.main(["--project", "demo", "health", "branches"]) == 0   # a warning, never a failure
    text = capsys.readouterr().out
    assert "branches warning (1 branch(es) not merged and idle 14 days or more in 1 of 1 repo(s); 1 unmerged of 2" \
           in text and "feat/old  last commit" in text
    assert cli.main(["--project", "demo", "branches", "--json"]) == 0
    (d,) = json.loads(capsys.readouterr().out)
    assert d["repo"] == "main" and [h["branch"] for h in d["hanging"]] == ["feat/old"]


def test_an_alert_per_repo_with_branches_left_hanging(repo, tmp_path, monkeypatch):
    for i in range(5):
        branch(repo, f"feat/old-{i}", days_ago=30 + i, push=True)
    p = projects.get("demo")
    rows = alerts.branch_rows(p)
    found = {a.key: a for a in alerts.of_project(p, branch_rows=rows)}
    a = found["branches:main"]
    assert a.level == "warn" and a.source == "branch" and a.subject == "main"
    assert a.message.startswith("5 branch(es) of main not merged into main and idle 14 days or more (5 unmerged of 6)"
                                ": feat/old-4 (last commit ")
    assert " and 2 more: finish, archive or delete them" in a.message and "PR" not in a.message.split(":")[1]
    assert "branches:main" not in {x.key for x in alerts.of_project(p, branch_rows=None)}   # not probed


def test_the_alert_level_is_the_projects_and_the_probe_runs_where_the_checkouts_do(repo, tmp_path, monkeypatch):
    branch(repo, "feat/old", days_ago=30, push=True)
    reg = tmp_path / "projects.yaml"
    reg.write_text(reg.read_text(encoding="utf-8").rstrip()[:-1] + ", alerts: {levels: {branch: info}}}\n",
                   encoding="utf-8")
    from brain import status
    p = projects.get("demo")
    measured = status.probed(p, {}, None, alerts.Checkouts())
    assert [h["branch"] for h in measured["branches"][0]["hanging"]] == ["feat/old"]
    found = {a.key: a.level for a in alerts.of_project(p, branch_rows=measured["branches"])}
    assert found["branches:main"] == "info"


def test_a_repo_two_projects_span_is_carried_once(repo, tmp_path, monkeypatch):
    branch(repo, "feat/old", days_ago=30, push=True)
    reg = tmp_path / "projects.yaml"
    (tmp_path / "other").mkdir()
    reg.write_text(f"demo: {{root: {repo.as_posix()}}}\n"
                   f"other: {{root: {(tmp_path / 'other').as_posix()}, repos: ['{repo.as_posix()}']}}\n",
                   encoding="utf-8")
    assert [r.name for r in branches.repos([projects.get("other")])] == ["main"]
    scope = alerts.Checkouts()
    assert len(alerts.branch_rows(projects.get("demo"), scope)) == 1
    assert alerts.branch_rows(projects.get("other"), scope) == []


# --- delete at merge ---------------------------------------------------------------------------------------------

def test_delete_on_merge_is_per_owner_with_a_repos_own_entry_over_it(tmp_path, monkeypatch):
    with_config(tmp_path, monkeypatch, {"delete_on_merge": {"Acme": True, "acme/keep": False, "x/y": "yes"}})
    assert branches.delete_on_merge("acme/demo") is True
    assert branches.delete_on_merge("ACME/Keep") is False
    assert branches.delete_on_merge("other/demo") is None
    assert branches.delete_on_merge("x/y") is None          # not a boolean: not an answer
    assert branches.delete_on_merge("") is None


def _settings_gh(have: str, calls: list):
    def fake(args, cwd):
        calls.append(args)
        if args[0] == "api" and "-X" not in args:
            return subprocess.CompletedProcess(args, 0, have + "\n", "")
        return subprocess.CompletedProcess(args, 0, "", "")
    return fake


def test_settings_plan_then_apply_outside_a_session_only(repo, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(branches, "slug_of", lambda path: "acme/demo")
    calls = []
    monkeypatch.setattr(branches, "_gh", _settings_gh("false", calls))
    assert cli.main(["--project", "demo", "branches", "settings"]) == 0
    out = capsys.readouterr().out
    assert "skip  acme/demo: config.json branches.delete_on_merge names neither it nor its owner" in out
    assert calls == []                                      # nothing configured: nothing read
    with_config(tmp_path, monkeypatch, {"delete_on_merge": {"acme": True}})
    (d,) = branches.settings_plan([projects.get("demo")])
    assert (d["have"], d["want"], d["action"]) == (False, True, "set")
    assert calls == [["api", "repos/acme/demo", "--jq", ".delete_branch_on_merge"]]
    monkeypatch.setenv("CLAUDECODE", "1")                   # a session's shell: the owner's queue, nothing set
    assert cli.main(["--project", "demo", "branches", "settings", "--apply"]) == 0
    out = capsys.readouterr().out
    assert "1 repo setting(s) left" in out and "brain queue add --kind action" in out
    assert "--command 'brain branches settings --project demo --apply'" in out
    assert not any("PATCH" in c for c in calls)
    monkeypatch.delenv("CLAUDECODE")                        # the owner's terminal
    assert cli.main(["--project", "demo", "branches", "settings", "--apply"]) == 0
    assert "set acme/demo delete_branch_on_merge=true" in capsys.readouterr().out
    assert calls[-1] == ["api", "-X", "PATCH", "repos/acme/demo", "-F", "delete_branch_on_merge=true", "--silent"]


def test_settings_already_right_is_left_alone(repo, tmp_path, monkeypatch):
    monkeypatch.setattr(branches, "slug_of", lambda path: "acme/demo")
    calls = []
    monkeypatch.setattr(branches, "_gh", _settings_gh("true", calls))
    with_config(tmp_path, monkeypatch, {"delete_on_merge": {"acme/demo": True}})
    plan = branches.settings_plan([projects.get("demo")])
    assert plan[0]["action"] == "ok"
    assert branches.settings_apply(plan, []) == ["nothing to set"]
    assert len(calls) == 1


# --- the archive -------------------------------------------------------------------------------------------------

def test_policy_layers_a_repos_entry_over_the_archive_section(tmp_path, monkeypatch):
    cfg = with_config(tmp_path, monkeypatch, {"archive": {
        "mode": "bundle", "store": "bundles", "retention_days": {"merged": 7, "memory": "forever"},
        "repos": {"Acme/Demo": {"mode": "ref", "retention_days": {"unmerged": 30}}}}})
    pol = branches.policy("other/x")
    assert pol.mode == "bundle" and pol.store == cfg.parent / "bundles"
    assert pol.retention == {"merged": 7, "unmerged": 365, "memory": None}
    pol = branches.policy("acme/demo")
    assert pol.mode == "ref" and pol.retention == {"merged": 7, "unmerged": 30, "memory": None}
    with_config(tmp_path, monkeypatch, {})
    pol = branches.policy("acme/demo")
    assert pol.mode == "ref" and pol.retention == branches.RETENTION
    from brain import paths
    assert pol.store == paths.brain_home() / "archive"   # the tests' BRAIN_HOME, never the real one


def test_tidy_remote_archives_each_branch_in_the_push_that_deletes_it(repo, capsys):
    sha = branch(repo, "feat/a", push=True, merge=True)
    branch(repo, "memory/host/2026-11-01", push=True, merge=True)
    rp = tidy.plan([projects.get("demo")], remote=True)[0]
    assert rp.remote == ["feat/a", "memory/host/2026-11-01"]
    lines = tidy.apply_remote(rp)
    assert lines == [f"archived to refs/archive/{TODAY}/ and deleted 2 branch(es) of origin"]
    assert set(heads(repo)) == {"main"}
    assert archive_refs(repo)[f"refs/archive/{TODAY}/feat/a"] == sha
    items, note = branches.archived(demo_repo())
    assert note == "" and {(a.branch, a.cls, a.keep) for a in items} == {
        ("feat/a", "merged", 30), ("memory/host/2026-11-01", "memory", 30)}


def test_a_branch_that_moved_since_the_plan_is_kept(repo, tmp_path):
    branch(repo, "feat/a", push=True, merge=True)
    rp = tidy.plan([projects.get("demo")], remote=True)[0]
    run_git(repo, "checkout", "-q", "feat/a")
    moved = commit(repo, "more.txt")
    run_git(repo, "push", "-q", "origin", "feat/a")
    run_git(repo, "checkout", "-q", "main")
    lines = tidy.apply_remote(rp)
    assert lines == [f"kept feat/a: it moved since the plan ({moved[:8]} is not merged)"]
    assert heads(repo)["feat/a"] == moved and archive_refs(repo) == {}


def test_the_lease_keeps_a_branch_pushed_between_the_read_and_the_push(repo, monkeypatch):
    sha = branch(repo, "feat/x", push=True)
    r = demo_repo()
    run_git(repo, "checkout", "-q", "feat/x")
    moved = commit(repo, "late.txt")
    run_git(repo, "push", "-q", "origin", "feat/x")
    run_git(repo, "checkout", "-q", "main")
    lines, done = branches.archive(r.path, "", r.name, [("feat/x", sha)], r.refs, delete=True)
    assert done == [] and lines[0].startswith("failed: git push --atomic origin (1 branches, nothing changed)")
    assert heads(repo)["feat/x"] == moved and archive_refs(repo) == {}   # atomic: no archive either


def test_mode_none_deletes_without_an_archive(repo, tmp_path, monkeypatch):
    branch(repo, "feat/a", push=True, merge=True)
    with_config(tmp_path, monkeypatch, {"archive": {"mode": "none"}})
    rp = tidy.plan([projects.get("demo")], remote=True)[0]
    assert "archived first: no (config.json branches.archive.mode none)" in "\n".join(tidy.render(rp, remote=True))
    assert tidy.apply_remote(rp) == ["deleted 1 branch(es) of origin"]
    assert set(heads(repo)) == {"main"} and archive_refs(repo) == {}


def test_archive_an_unmerged_branch_restore_it_and_the_deletion_is_the_owners(repo, monkeypatch):
    sha = branch(repo, "feat/x", days_ago=40, push=True, keep_local=False)
    r = demo_repo()
    monkeypatch.setenv("CLAUDECODE", "1")
    (line,) = branches.archive_command(r, ["feat/x"], delete=True)
    assert line.startswith("nothing archived or deleted: the actions are") and "brain queue add" in line
    assert "feat/x" in heads(repo) and archive_refs(repo) == {}
    monkeypatch.delenv("CLAUDECODE")
    assert branches.archive_command(r, ["feat/x", "nope", "main"], delete=True) == [
        "skipped nope: origin has no such branch", "skipped main: the default branch is never archived away",
        f"archived to refs/archive/{TODAY}/ and deleted 1 branch(es) of origin"]
    assert "feat/x" not in heads(repo) and archive_refs(repo) == {f"refs/archive/{TODAY}/feat/x": sha}
    (a,) = branches.archived(r)[0]
    assert (a.cls, a.keep, a.expired) == ("unmerged", 365, False)
    assert a.expires == (datetime.strptime(TODAY, "%Y-%m-%d") + timedelta(days=365)).strftime("%Y-%m-%d")
    run_git(repo, "update-ref", "-d", "refs/remotes/origin/feat/x")
    ok, msg = branches.restore(r, "feat/x")
    assert ok and msg.startswith(f"restored feat/x on origin at {sha[:8]} from refs/archive/{TODAY}/feat/x")
    assert heads(repo)["feat/x"] == sha
    assert branches.restore(r, "feat/x") == (False, f"origin already has feat/x (at {sha[:8]}): nothing restored")
    assert branches.restore(r, "feat/none")[0] is False


def test_archive_without_delete_keeps_the_branch(repo):
    sha = branch(repo, "feat/x", push=True)
    lines = branches.archive_command(demo_repo(), ["feat/x"], delete=False)
    assert lines == [f"archived to refs/archive/{TODAY}/ 1 branch(es) of origin"]
    assert heads(repo)["feat/x"] == sha and archive_refs(repo) == {f"refs/archive/{TODAY}/feat/x": sha}


def test_prune_lists_the_expired_and_deletes_them_outside_a_session(repo, monkeypatch, capsys):
    sha = branch(repo, "feat/old", push=True)
    run_git(repo, "push", "-q", "origin", f"{sha}:refs/archive/2020-01-01/feat/old",
            f"{sha}:refs/archive/{TODAY}/feat/old")
    r = demo_repo()
    items, _ = branches.archived(r)
    assert [(a.day, a.expired) for a in items] == [("2020-01-01", True), (TODAY, False)]
    assert cli.main(["--project", "demo", "branches", "prune"]) == 0
    out = capsys.readouterr().out
    assert "EXPIRED 2020-01-01 feat/old" in out and TODAY not in out and "dry run, nothing deleted" in out
    monkeypatch.setenv("CLAUDECODE", "1")
    (line,) = branches.prune(r, items)
    assert line.startswith("1 expired archive(s) left") and "brain queue add" in line
    monkeypatch.delenv("CLAUDECODE")
    assert cli.main(["--project", "demo", "branches", "prune", "--apply"]) == 0
    assert "pruned 1 archive ref(s) of origin" in capsys.readouterr().out
    assert set(archive_refs(repo)) == {f"refs/archive/{TODAY}/feat/old"}
    assert cli.main(["--project", "demo", "branches", "archived", "--json"]) == 0
    (d,) = json.loads(capsys.readouterr().out)
    assert [a["day"] for a in d["archives"]] == [TODAY]


def test_bundle_mode_keeps_the_commits_beyond_the_default_branch_and_restores_them(repo, tmp_path, monkeypatch):
    store = tmp_path / "bundles"
    with_config(tmp_path, monkeypatch, {"archive": {"mode": "bundle", "store": str(store),
                                                    "retention_days": {"unmerged": "forever"}}})
    sha = branch(repo, "feat/y", push=True, keep_local=False)
    merged = branch(repo, "feat/m", push=True, merge=True)
    r = demo_repo()
    lines = branches.archive_command(r, ["feat/y", "feat/m"], delete=True)
    assert lines[-1] == "deleted 2 branch(es) of origin" and archive_refs(repo) == {}
    assert (store / "main" / TODAY / "feat" / "y.bundle").is_file()
    assert (store / "main" / TODAY / "feat" / "m.sha").read_text(encoding="utf-8").strip() == merged
    items, _ = branches.archived(r)
    assert {(a.branch, a.kind, a.cls, a.keep, a.sha) for a in items} == {
        ("feat/m", "bundle", "merged", 30, merged), ("feat/y", "bundle", "unmerged", None, sha)}
    run_git(repo, "update-ref", "-d", "refs/remotes/origin/feat/y")
    run_git(repo, "reflog", "expire", "--expire=now", "--all")
    run_git(repo, "gc", "-q", "--prune=now")
    ok, msg = branches.restore(r, "feat/y")
    assert ok, msg
    assert heads(repo)["feat/y"] == sha


def test_bundle_prune_removes_the_file_and_its_empty_folders(repo, tmp_path, monkeypatch):
    store = tmp_path / "bundles"
    with_config(tmp_path, monkeypatch, {"archive": {"mode": "bundle", "store": str(store)}})
    sha = branch(repo, "feat/m", push=True, merge=True)
    old = store / "main" / "2020-01-01" / "feat" / "m.sha"
    old.parent.mkdir(parents=True)
    old.write_text(sha + "\n", encoding="utf-8")
    r = demo_repo()
    items, _ = branches.archived(r)
    assert [(a.day, a.cls, a.expired) for a in items] == [("2020-01-01", "merged", True)]
    assert branches.prune(r, items) == [f"pruned {old.as_posix()}"]
    assert not (store / "main" / "2020-01-01").exists() and (store / "main").is_dir()


# --- the contract ------------------------------------------------------------------------------------------------

def test_config_json_accepts_the_new_keys_and_refuses_a_bad_value(tmp_path, monkeypatch):
    with_config(tmp_path, monkeypatch, {})
    base = config.check()   # the fixture's own paths, read from this folder: not this test's concern
    with_config(tmp_path, monkeypatch, {
        "allowed": ["claude/<slug>"], "idle_days": 30, "delete_on_merge": {"acme": True, "acme/x": False},
        "archive": {"mode": "ref", "store": "~/backup", "retention_days": {"merged": 30, "memory": "forever"},
                    "repos": {"acme/x": {"mode": "bundle", "retention_days": {"unmerged": 90}}}}})
    assert config.check() == base
    with_config(tmp_path, monkeypatch, {"archive": {"mode": "zip", "retention_days": {"merged": "never"}}})
    errors = "\n".join(config.check())
    assert "mode" in errors and "merged" in errors


def test_gh_answering_garbage_or_timing_out_names_no_pr(repo, monkeypatch):
    branch(repo, "feat/old", days_ago=30, push=True)
    monkeypatch.setattr(branches, "slug_of", lambda path: "acme/demo")
    monkeypatch.setattr(branches, "_gh", lambda args, cwd: subprocess.CompletedProcess(args, 0, "<html>", ""))
    assert branches.rows([projects.get("demo")], prs=True)[0]["pr_note"] == "gh pr list: not JSON"

    def slow(args, cwd):
        raise subprocess.TimeoutExpired(args, 60)
    monkeypatch.setattr(branches, "_gh", slow)
    (d,) = branches.rows([projects.get("demo")], prs=True)
    assert d["pr_note"] == "gh did not answer (TimeoutExpired)" and [h["branch"] for h in d["hanging"]] == ["feat/old"]
    assert branches.latest_prs([{"number": "3", "headRefName": "x"}, None, {"headRefName": "y"},
                                {"number": 2, "headRefName": "z", "state": "OPEN"}]) == {
        "z": {"number": 2, "state": "open", "url": "", "head": ""}}


def test_an_archive_whose_day_is_no_date_never_expires(repo, tmp_path, monkeypatch):
    store = tmp_path / "bundles"
    with_config(tmp_path, monkeypatch, {"archive": {"mode": "bundle", "store": str(store)}})
    sha = branch(repo, "feat/m", push=True, merge=True)
    odd = store / "main" / "2020-13-45" / "feat" / "m.sha"
    odd.parent.mkdir(parents=True)
    odd.write_text(sha + "\n", encoding="utf-8")
    (a,) = branches.archived(demo_repo())[0]
    assert (a.day, a.expired, a.expires) == ("2020-13-45", False, "")


def test_the_flags_parse_before_or_after_the_subcommand(repo, capsys):
    p = cli.build_parser()
    assert p.parse_args(["branches", "--all", "prune", "--apply"]).all is True
    assert p.parse_args(["branches", "--json", "archived"]).json is True
    assert p.parse_args(["branches", "prune", "--all"]).all is True
    assert p.parse_args(["branches", "settings"]).all is False
    branch(repo, "feat/old", days_ago=30, push=True)
    assert cli.main(["branches", "--project", "demo", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["hanging"][0]["branch"] == "feat/old"


def test_settings_apply_fails_when_a_setting_could_not_be_read(repo, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(branches, "slug_of", lambda path: "acme/demo")
    with_config(tmp_path, monkeypatch, {"delete_on_merge": {"acme": True}})

    def slow(args, cwd):
        raise subprocess.TimeoutExpired(args, 60)
    monkeypatch.setattr(branches, "_gh", slow)
    (d,) = branches.settings_plan([projects.get("demo")])
    assert d["action"] == "error" and d["note"] == "gh api failed (TimeoutExpired)"
    monkeypatch.setattr(branches, "_gh", lambda args, cwd: subprocess.CompletedProcess(args, 0, "<html>", ""))
    assert cli.main(["--project", "demo", "branches", "settings", "--apply"]) == 1
    assert "failed: acme/demo: gh api repos/acme/demo: <html> (its setting could not be read" in capsys.readouterr().out


def test_failures_exit_non_zero(repo, tmp_path, monkeypatch, capsys):
    assert cli.main(["--project", "demo", "branches", "restore", "feat/none"]) == 1
    assert "no archive of feat/none in main" in capsys.readouterr().err
    with pytest.raises(SystemExit, match="no repo nope in this scope"):
        cli.main(["--project", "demo", "branches", "archive", "--repo", "nope", "x"])
    sha = branch(repo, "feat/x", push=True)
    r = demo_repo()
    run_git(repo, "remote", "set-url", "origin", str(tmp_path / "gone.git"))   # origin unreachable
    assert branches.delete_remote(r.path, ["feat/x"], r.refs)[0].startswith("failed: git ls-remote failed")
    assert cli.main(["--project", "demo", "branches", "archive", "feat/x"]) == 1
    assert sha


def test_health_under_all_is_silent_when_nothing_hangs(repo):
    out = io.StringIO()
    assert branches.health(out=out, named=False) == 0 and out.getvalue() == ""
    branch(repo, "feat/old", days_ago=30, push=True)
    assert branches.health(out=out, named=False) == 0 and out.getvalue().startswith("branches warning (1 branch(es)")


def test_the_run_scope_names_the_prs_so_status_and_alerts_agree_on_a_squash(repo, monkeypatch):
    branch(repo, "feat/old", days_ago=30, push=True)
    squashed = branch(repo, "feat/squashed", days_ago=30, push=True)
    monkeypatch.setattr(branches, "slug_of", lambda path: "acme/demo")
    p = projects.get("demo")
    rows = alerts.branch_rows(p, alerts.Checkouts(prs=False))   # PRs not asked: gh is not called (the fixture fails)
    assert len(rows[0]["hanging"]) == 2 and not rows[0]["prs_read"]
    monkeypatch.setattr(branches, "_gh", gh_prs([
        {"number": 4, "headRefName": "feat/old", "state": "OPEN"},
        {"number": 5, "headRefName": "feat/squashed", "headRefOid": squashed, "state": "MERGED"}]))
    (a,) = [x for x in alerts.of_project(p, branch_rows=alerts.branch_rows(p, alerts.Checkouts()))
            if x.source == "branch"]                            # brain status's and brain alerts' scope alike
    assert a.message.startswith("1 branch(es)") and "PR #4 open" in a.message


def test_one_refused_ref_holds_no_other_branch_back(repo):
    a = branch(repo, "feat/a", push=True)
    b = branch(repo, "feat/b", push=True)
    run_git(repo, "push", "-q", "origin", f"{b}:refs/archive/{TODAY}/feat/a")   # feat/a's archive ref, not a's tip
    r = demo_repo()
    lines, done = branches.archive(r.path, "", r.name, [("feat/a", a), ("feat/b", b)], r.refs, delete=True)
    assert done == ["feat/b"] and set(heads(repo)) == {"main", "feat/a"}
    assert any(ln.startswith("failed") and ln.endswith("[feat/a]") for ln in lines)

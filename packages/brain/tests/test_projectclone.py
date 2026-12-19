"""A machine's repos root and the clone plan of the registry (brain.projectclone, brain projects clone;
wi-brain-projects-clone, the owner's answer WA-5): the registry's relative paths resolve against the root, a repo
already there is left alone, each clone is a normal one on its remote's default branch, made beside its target and
renamed into place."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
from conftest import BRAIN, GIT_ENV, git_init, run_git

from brain import cli, config, projectclone as pc


def _remote(remotes: Path, name: str, *, branches=("main",)) -> Path:
    """A bare repository ``<remotes>/<name>.git`` with one commit on each of ``branches`` (the first its default) and
    a tag on the last."""
    work = git_init(remotes / f"{name}-work")
    (work / "README.md").write_text(f"{name}\n", encoding="utf-8")
    run_git(work, "add", "-A")
    run_git(work, "commit", "-q", "-m", "first")
    for b in branches[1:]:
        run_git(work, "checkout", "-q", "-b", b)
        (work / f"{b}.txt").write_text(b, encoding="utf-8")
        run_git(work, "add", "-A")
        run_git(work, "commit", "-q", "-m", b)
        run_git(work, "tag", f"v-{b}")
    bare = git_init(remotes / f"{name}.git", bare=True)
    run_git(work, "push", "-q", str(bare), "--all")
    run_git(work, "push", "-q", str(bare), "--tags")
    return bare


CREDS = "https://user:secret-token@github.example/o"   # a fake user and password in a remote  # gitleaks:allow

REGISTRY = """\
home:
  root: .
lab:
  root: ../lab
  repos: [., ../engine]
  production: [../lab-prod]
far:
  root: ../../far
reader:
  title: read only
  access: read
"""


@pytest.fixture
def machine(tmp_path, monkeypatch):
    """A machine: remotes for the registry (reg), lab and engine (main and dev, main the default); the registry
    cloned at <repos>/reg, its projects.yaml; config.json naming box1's repos root; BRAIN_MACHINE box1."""
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    remotes = tmp_path / "remotes"
    _remote(remotes, "reg")
    _remote(remotes, "lab")
    _remote(remotes, "engine", branches=("main", "dev"))
    repos = tmp_path / "repos"
    repos.mkdir()
    run_git(repos, "clone", "-q", (remotes / "reg.git").as_posix(), "reg")
    reg = repos / "reg"
    (reg / "projects.yaml").write_text(REGISTRY, encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg / "projects.yaml"))
    monkeypatch.setenv("BRAIN_MACHINE", "box1")
    cfg = _config(tmp_path, monkeypatch, {"box1": {"repos_root": repos.as_posix()}})
    return {"tmp": tmp_path, "remotes": remotes, "repos": repos, "reg": reg, "cfg": cfg}


def _config(tmp_path, monkeypatch, hosts: dict | None) -> Path:
    data = json.loads(BRAIN.read_text(encoding="utf-8"))
    if hosts is not None:
        data["hosts"] = hosts
    folder = tmp_path / "cfg"
    folder.mkdir(exist_ok=True)
    for f in BRAIN.parent.iterdir():   # the rules and the stores config.json names
        if f.is_file() and f.name != "config.json":
            (folder / f.name).write_bytes(f.read_bytes())
    cfg = folder / "config.json"
    cfg.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    return cfg


def _states(plan) -> dict[str, tuple[str, str]]:
    return {t.rel: (t.project, t.state) for t in plan.targets}


def _json(capsys, *argv) -> tuple[int, dict]:
    capsys.readouterr()
    code = cli.main(["projects", "clone", *argv, "--json"])
    return code, json.loads(capsys.readouterr().out)


# --- the remote and the root, alone ---

@pytest.mark.parametrize("origin, folder, want", [
    ("https://github.example/owner/reg.git", "lab", "https://github.example/owner/lab.git"),
    ("https://github.example/owner/reg", "Lab-Two", "https://github.example/owner/Lab-Two"),
    ("git@github.example:owner/reg.git", "lab", "git@github.example:owner/lab.git"),
    ("C:\\remotes\\reg.git", "lab", "C:\\remotes\\lab.git"),
    ("/srv/git/reg.git/", "lab", "/srv/git/lab.git"),
    ("", "lab", ""),
    ("reg", "lab", ""),
])
def test_a_siblings_remote_is_the_registrys_origin_with_its_folders_name(origin, folder, want):
    assert pc.sibling_remote(origin, folder) == want


def test_a_remotes_user_and_password_are_never_shown():
    assert pc.redact(f"{CREDS}/lab.git") == "https://github.example/o/lab.git"
    assert pc.redact("git@github.example:o/lab.git") == "git@github.example:o/lab.git"   # ssh's user is no secret
    raw_at = "https://u:p@ss@github.example/o/lab.git"   # a raw @ in a password: all of it goes  # gitleaks:allow
    assert pc.redact(raw_at) == "https://github.example/o/lab.git"


@pytest.mark.parametrize("rel", ["/srv/x", "D:/x", "D:\\x", "~/x"])
def test_an_absolute_path_on_any_os_is_never_resolved_against_the_root(rel):
    assert pc._absolute(rel)   # /srv/x too on Windows, where os.path.isabs reads it as relative from Python 3.13
    assert not pc._absolute("../x") and not pc._absolute("x/y")


@pytest.mark.parametrize("value, ok", [
    ("~/code", True), ("~", True), ("/home/x/code", True), ("D:/code", True), ("D:\\code", True),
    ("code", False), ("../code", False), ("", False), (3, False), (None, False), ("D:code", False),
])
def test_a_declared_repos_root_is_absolute_or_home(value, ok):
    data = {"hosts": {"box1": {"repos_root": value}}}
    if ok:
        assert pc.declared_root(data, "box1") == value
    else:
        with pytest.raises(pc.RootError, match="an absolute path or ~"):
            pc.declared_root(data, "box1")
    assert pc.declared_root(data, "box2") is None   # another machine's entry is not this one's
    assert pc.declared_root({"hosts": {"box1": {"roles": ["gpu"]}}}, "box1") is None


@pytest.mark.parametrize("value, errors", [("~/code", 0), ("D:/code", 0), ("code", 1)])
def test_config_check_refuses_a_relative_repos_root(tmp_path, monkeypatch, value, errors):
    _config(tmp_path, monkeypatch, {"box1": {"repos_root": value}})
    found = [e for e in config.check() if "repos_root" in e]
    assert len(found) == errors


def test_an_older_engines_reading_a_newer_hosts_key_is_a_note_not_an_error(tmp_path, monkeypatch):
    """The read mode (outside CI) keeps a key it does not know under hosts.<name>: the next field added there."""
    monkeypatch.setenv("BRAIN_STRICT", "0")
    _config(tmp_path, monkeypatch, {"box1": {"repos_root": "~/code", "a_newer_key": ["x"]}})
    notes: list[str] = []
    assert config.check_config(config.load(), notes) == []
    assert any("a_newer_key" in n for n in notes)


# --- the plan ---

def test_the_plan_resolves_the_registrys_paths_against_the_repos_root(machine):
    plan = pc.plan(None)
    assert plan.root.declared and plan.root.path == machine["repos"]
    assert plan.misplaced == ""
    assert _states(plan) == {"reg": ("home", "here"), "lab": ("lab", "clone"), "engine": ("lab", "clone"),
                             "../../far": ("far", "skipped")}
    lab = next(t for t in plan.targets if t.rel == "lab")
    assert lab.remote == (machine["remotes"] / "lab.git").as_posix()
    assert next(t for t in plan.targets if t.rel == "reg").note == "the registry's own checkout"
    assert next(t for t in plan.targets if t.project == "far").note == "outside the repos root"
    assert not any("prod" in t.rel for t in plan.targets)   # a production checkout is a placement, not a clone
    assert not any(t.project == "reader" for t in plan.targets)   # a project the brain only reads: never cloned
    assert not (machine["repos"] / "lab").exists()   # a plan clones nothing


def test_a_repo_already_there_is_left_alone(machine, capsys):
    lab = machine["repos"] / "lab"
    lab.mkdir()
    (lab / "mine.txt").write_text("the owner's", encoding="utf-8")
    code, out = _json(capsys, "--apply")
    assert code == 0
    states = {t["rel"]: t["state"] for t in out["targets"]}
    assert states["lab"] == "here" and states["engine"] == "here"
    assert [r["rel"] for r in out["results"]] == ["engine"]
    assert sorted(p.name for p in lab.iterdir()) == ["mine.txt"]   # untouched: no git, no clone over it


def test_apply_makes_normal_clones_on_the_default_branch_then_nothing_is_left(machine, capsys):
    code, out = _json(capsys, "--apply")
    assert code == 0, out
    assert [r["done"] for r in out["results"]] == [True, True]
    engine = machine["repos"] / "engine"
    assert run_git(engine, "rev-parse", "--is-shallow-repository").strip() == "false"
    assert run_git(engine, "symbolic-ref", "--short", "HEAD").strip() == "main"   # the remote's default, not dev
    assert "origin/dev" in run_git(engine, "branch", "-r")   # its whole history, every branch fetched
    assert run_git(engine, "remote", "get-url", "origin").strip() == (machine["remotes"] / "engine.git").as_posix()
    assert not [p for p in machine["repos"].iterdir() if p.name.startswith(pc.TMP_PREFIX)]
    code, out = _json(capsys, "--apply")   # again: everything is here
    assert code == 0 and out["results"] == [] and out["counts"]["clone"] == 0


def test_a_failed_clone_leaves_no_folder_and_the_others_go_on(machine, capsys):
    (machine["remotes"] / "lab.git").rename(machine["remotes"] / "moved.git")
    code, out = _json(capsys, "--apply")
    assert code == 1
    by = {r["rel"]: r for r in out["results"]}
    assert not by["lab"]["done"] and "git clone failed" in by["lab"]["line"]
    assert by["engine"]["done"]
    assert not (machine["repos"] / "lab").exists()
    assert not [p for p in machine["repos"].iterdir() if p.name.startswith(pc.TMP_PREFIX)]


def test_a_clone_cut_halfway_leaves_nothing_the_plan_takes_for_a_checkout(machine):
    plan = pc.plan(None)

    def killed(argv, **kw):   # git starts writing the temporary folder, then the run is cut (a deadline, a kill)
        tmp = Path(argv[-1])
        (tmp / ".git").mkdir(parents=True)
        (tmp / ".git" / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
        raise subprocess.TimeoutExpired(argv, 1)

    results = pc.apply(plan, runner=killed)
    assert [r["done"] for r in results] == [False, False]
    assert all("did not finish: TimeoutExpired" in r["line"] for r in results)
    assert not (machine["repos"] / "lab").exists()
    assert not [p for p in machine["repos"].iterdir() if p.name.startswith(pc.TMP_PREFIX)]
    assert _states(pc.plan(None))["lab"] == ("lab", "clone")   # the next plan still clones it


def test_a_repo_nested_in_another_comes_with_it(machine, monkeypatch):
    (machine["reg"] / "projects.yaml").write_text("lab:\n  root: ../lab\n  repos: [., cells/one]\n", encoding="utf-8")
    plan = pc.plan(None)
    nested = next(t for t in plan.targets if t.rel == "lab/cells/one")
    assert nested.state == "clone" and nested.note.startswith("inside lab")
    calls = []

    def fake(argv, **kw):   # the outer clone brings the nested folder
        calls.append(argv[-1])
        tmp = Path(argv[-1])
        (tmp / "cells" / "one").mkdir(parents=True)
        return subprocess.CompletedProcess(argv, 0, "", "")

    results = pc.apply(plan, runner=fake)
    assert len(calls) == 1 and [r["done"] for r in results] == [True, True]
    assert results[1]["line"] == "came with the repo it is in"


def test_a_failed_outer_clone_leaves_no_folder_its_nested_repo_would_make(machine):
    """The nested repo is not tried: its parents would be made at the failed target, which the next plan would read
    as here (review finding 1)."""
    (machine["reg"] / "projects.yaml").write_text("lab:\n  root: ../lab\n  repos: [., cells/one]\n", encoding="utf-8")
    calls = []

    def refused(argv, **kw):
        calls.append(argv[-1])
        return subprocess.CompletedProcess(argv, 128, "", "fatal: repository not found\n")

    results = pc.apply(pc.plan(None), runner=refused)
    assert len(calls) == 1 and [r["done"] for r in results] == [False, False]
    assert results[1]["line"] == "not tried: inside lab, whose clone failed"
    assert not (machine["repos"] / "lab").exists()
    assert _states(pc.plan(None))["lab"] == ("lab", "clone")


def test_a_failed_clone_removes_the_parent_folders_it_made(machine):
    (machine["reg"] / "projects.yaml").write_text("lab:\n  root: ../group/sub/lab\n", encoding="utf-8")
    (machine["repos"] / "group").mkdir()   # there before: kept

    def refused(argv, **kw):
        return subprocess.CompletedProcess(argv, 128, "", "fatal: repository not found\n")

    assert [r["done"] for r in pc.apply(pc.plan(None), runner=refused)] == [False]
    assert (machine["repos"] / "group").is_dir() and not (machine["repos"] / "group" / "sub").exists()


def test_project_reads_the_registry_it_came_from_not_the_projects_own(machine, monkeypatch, capsys):
    """--project moves the root to the project's folder; one that holds a projects.yaml of its own is still planned
    from the brain's registry (review finding 2)."""
    lab = machine["repos"] / "lab"
    lab.mkdir()
    (lab / "projects.yaml").write_text("mine:\n  root: ../elsewhere\n", encoding="utf-8")
    monkeypatch.delenv("BRAIN_PROJECTS")   # the registry found from --root, as on a machine
    capsys.readouterr()
    assert cli.main(["--root", str(machine["reg"]), "--project", "lab", "projects", "clone", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert Path(out["registry"]) == machine["reg"].resolve()
    assert {t["rel"]: t["state"] for t in out["targets"]} == {"lab": "here", "engine": "clone"}


def test_json_before_the_subcommand_is_kept_and_its_keys_are_stable(machine, capsys):
    capsys.readouterr()
    assert cli.main(["projects", "--json", "clone"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert sorted(out) == ["applied", "counts", "machine", "misplaced", "origin", "projects", "registry", "repos_root",
                           "results", "targets", "v"]
    assert out["v"] == 1 and out["machine"] == "box1" and out["applied"] is False and out["misplaced"] == ""
    assert out["repos_root"] == {"path": machine["repos"].resolve().as_posix(), "declared": True,
                                 "source": "hosts.box1.repos_root"}
    assert out["counts"] == {"clone": 2, "here": 1, "skipped": 1}
    assert sorted(out["targets"][0]) == ["kind", "note", "path", "project", "rel", "remote", "state"]


def test_project_between_projects_and_clone_narrows_the_plan(machine, capsys):
    capsys.readouterr()
    assert cli.main(["projects", "--project", "lab", "clone", "--json"]) == 0
    assert {t["project"] for t in json.loads(capsys.readouterr().out)["targets"]} == {"lab"}


def test_a_home_relative_root_is_expanded(machine, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    plan = pc.plan(None, cfg_data={"hosts": {"box1": {"repos_root": "~/repos"}}})
    assert plan.root.path == machine["repos"].resolve() and plan.misplaced == ""


def test_an_undeclared_root_is_the_registrys_folder_and_the_plan_says_how_to_declare_it(machine, tmp_path,
                                                                                         monkeypatch, capsys):
    _config(tmp_path, monkeypatch, None)
    capsys.readouterr()
    assert cli.main(["projects", "clone"]) == 0
    out = capsys.readouterr().out
    assert f"root     {machine['repos'].as_posix()} (not declared" in out
    assert f'"hosts": {{"box1": {{"repos_root": "{machine["repos"].as_posix()}"}}}}' in out
    assert "plan     2 to clone: brain projects clone --apply clones them" in out


def test_a_registry_outside_the_repos_root_refuses_the_apply(machine, tmp_path, monkeypatch, capsys):
    elsewhere = tmp_path / "elsewhere"
    _config(tmp_path, monkeypatch, {"box1": {"repos_root": elsewhere.as_posix()}})
    capsys.readouterr()
    assert cli.main(["projects", "clone"]) == 0   # the plan says it
    assert "refused  the registry's checkout is" in capsys.readouterr().out
    assert cli.main(["projects", "clone", "--apply"]) == 2
    assert "not in the repos root" in capsys.readouterr().err
    assert not elsewhere.exists()


def test_a_bad_repos_root_exits_2(machine, tmp_path, monkeypatch, capsys):
    _config(tmp_path, monkeypatch, {"box1": {"repos_root": "relative/root"}})
    capsys.readouterr()
    assert cli.main(["projects", "clone"]) == 2
    assert "an absolute path or ~" in capsys.readouterr().err


def test_project_narrows_the_plan_before_or_after_the_subcommand(machine, capsys):
    for argv in (["--project", "lab", "projects", "clone", "--json"], ["projects", "clone", "--project", "lab",
                                                                       "--json"]):
        capsys.readouterr()
        assert cli.main(argv) == 0
        out = json.loads(capsys.readouterr().out)
        assert {t["project"] for t in out["targets"]} == {"lab"}
    capsys.readouterr()
    assert cli.main(["projects", "--project", "lab", "--json"]) == 0   # the registry view keeps its --project
    assert [p["name"] for p in json.loads(capsys.readouterr().out)["projects"]] == ["lab"]


def test_the_plan_never_prints_the_origins_credentials(machine, capsys):
    run_git(machine["reg"], "remote", "set-url", "origin", f"{CREDS}/reg.git")
    code, out = _json(capsys)
    assert code == 0
    text = json.dumps(out)
    assert "secret-token" not in text
    assert out["origin"] == "https://github.example/o/reg.git"
    assert {t["remote"] for t in out["targets"] if t["state"] == "clone"} == {"https://github.example/o/lab.git",
                                                                            "https://github.example/o/engine.git"}
    capsys.readouterr()
    assert cli.main(["projects", "clone"]) == 0
    assert "secret-token" not in capsys.readouterr().out


def test_a_failed_clones_line_never_prints_the_remotes_credentials(machine):
    plan = pc.plan(None)
    lab = next(t for t in plan.targets if t.rel == "lab")
    lab._url = f"{CREDS}/lab.git"

    def refused(argv, **kw):
        return subprocess.CompletedProcess(argv, 128, "", f"fatal: could not read from {argv[-2]}\n")

    results = pc.apply(plan, runner=refused)
    assert all("secret-token" not in r["line"] for r in results)


def test_no_origin_is_said_and_skips_the_clone(machine):
    run_git(machine["reg"], "remote", "remove", "origin")
    plan = pc.plan(None)
    assert _states(plan)["lab"] == ("lab", "skipped")
    assert "no remote" in next(t for t in plan.targets if t.rel == "lab").note


def test_the_absent_lists_last_line_names_the_clone_command(machine, capsys):
    capsys.readouterr()
    assert cli.main(["projects", "--absent"]) == 0
    assert "brain projects clone plans the roots and repos (not the production checkouts)" in capsys.readouterr().out


@pytest.mark.skipif(os.name != "nt", reason="a drive letter: Windows only")
def test_an_absolute_project_root_is_not_resolved_against_the_root(machine):
    (machine["reg"] / "projects.yaml").write_text("other:\n  root: Z:/elsewhere/other\n", encoding="utf-8")
    plan = pc.plan(None)
    assert _states(plan) == {"Z:/elsewhere/other": ("other", "skipped")}

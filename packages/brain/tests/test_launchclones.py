"""What a launched machine's checkouts still lack (brain.launchclones; docs/launch.md, « The clones' hooks »), read from real
checkouts without the rest of the launch, which tests/test_launch.py covers."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import run_git

from brain import launchclones, prepush, projectclone

OWN = "# the light setup: written by this brain's own installer"


def planned(top: Path, *names: str, state: str = projectclone.HERE) -> projectclone.Plan:
    """The clone plan of the checkouts ``names`` of ``top``, the first one the registry's."""
    targets = [projectclone.Target(n, "root", n, str(top / n), state) for n in names]
    return projectclone.Plan("box1", projectclone.Root(top, True, "a test"), top / names[0], targets=targets)


@pytest.fixture
def repo(tmp_path) -> Path:
    run_git(tmp_path, "init", "-q", "lab")
    return tmp_path / "lab"


def test_a_checkout_with_no_hook_lacks_it_and_a_folder_or_a_clone_to_come_lacks_none(repo):
    plan = planned(repo.parent, "lab")
    (repo.parent / "plain").mkdir()
    assert [rel for rel, _ in launchclones.unhooked(plan)[0]] == ["lab"]
    assert launchclones.unhooked(planned(repo.parent, "plain")) == ([], [])
    assert launchclones.unhooked(planned(repo.parent, "lab", state=projectclone.CLONE)) == ([], [])
    assert launchclones.write_hooks(plan) == (0, ["lab: pre-push hook written"])
    assert (repo / ".git" / "hooks" / "pre-push").read_text(encoding="utf-8") == prepush.HOOK
    assert launchclones.unhooked(plan) == ([], [])


@pytest.mark.parametrize("there, says", [
    (None, "no hook of the brain's there"),
    (prepush.HOOK + "# older\n", "an older hook of the brain's there"),
    (prepush.HOOK, ""),
    ("#!/bin/sh\n", "keeps its own pre-push hook")], ids=["none", "older", "ok", "another"])
def test_a_shared_folder_is_said_as_it_is_and_never_written(repo, there, says):
    shared = repo.parent / "dotfiles"
    shared.mkdir()
    if there:
        (shared / "pre-push").write_text(there, encoding="utf-8", newline="\n")
        (shared / "pre-push").chmod(0o755)
    run_git(repo, "config", "core.hooksPath", shared.as_posix())
    lacking, said = launchclones.unhooked(planned(repo.parent, "lab"))
    assert lacking == [] and (says in said[0] if says else said == []), said


def test_hooks_on_something_that_is_no_folder_are_switched_off(repo):
    """/dev/null, most often: git runs none, and none can be written."""
    nothing = repo.parent / "nothing"
    nothing.write_text("", encoding="utf-8")
    run_git(repo, "config", "core.hooksPath", nothing.as_posix())
    lacking, said = launchclones.unhooked(planned(repo.parent, "lab"))
    assert lacking == [] and "lab has its hooks switched off" in said[0] and "nothing/pre-push" not in said[0]


@pytest.mark.parametrize("hook, written", [
    (f"#!/bin/sh\n{OWN}\n# shellcheck disable=SC2016\n", True),
    ("#!/bin/sh\n# another tool's hook, made by it\n# shellcheck disable=SC2016\n", False),   # a comment any script has
    ("#!/bin/sh\n# see above\n", False),                                                     # too short to be a name
    ("#!/bin/sh\nexit 0\n", False)], ids=["own", "shared", "short", "none"])
def test_a_hook_is_the_installer_s_by_its_first_comment(tmp_path, hook, written):
    script, f = tmp_path / "install.ps1", tmp_path / "post-checkout"
    script.write_text(f"'{OWN}'\n# see above\n# shellcheck disable=SC2016\n", encoding="utf-8")
    f.write_text(hook, encoding="utf-8")
    assert launchclones._written_by(script, f) is written

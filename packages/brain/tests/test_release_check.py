"""installer/release_check.py, the version PR's job, on small git repos shaped like this one."""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import types
from pathlib import Path

import conftest
import pytest

PACKAGE = Path(__file__).resolve().parents[1]
ROOT = PACKAGE.parents[1]
SCRIPT = PACKAGE / "installer" / "release_check.py"

spec = importlib.util.spec_from_file_location("release_check", SCRIPT)
release_check = importlib.util.module_from_spec(spec)
sys.modules["release_check"] = release_check
spec.loader.exec_module(release_check)

GRAPH_INIT = "src/research_graph/__init__.py"
BRAIN_INIT = "packages/brain/src/brain/__init__.py"
PYPROJECT = "packages/brain/pyproject.toml"
COMMON = "packages/brain/src/brain/adapters/claude/hooks/common.sh"
ROOT_LOG = "CHANGELOG.md"
BRAIN_LOG = "packages/brain/CHANGELOG.md"
CONFIG_SCHEMA = "packages/brain/src/brain/schemas/config.schema.json"
STORE_SCHEMA = "src/research_graph/templates/schema.yaml"
OTHER = "packages/brain/src/brain/cockpit.py"
# A config schema whose format moves (a key made required): an additive change is a patch's
# (test_an_optional_config_key_is_compatible_with_a_patch)
MOVED = '{"properties": {}, "required": ["new"]}\n'


def write(repo: Path, path: str, text: str) -> None:
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                    "-c", "core.hooksPath=/dev/null", "-C", str(repo), *args], check=True, capture_output=True)


def versions(repo: Path, version: str) -> None:
    write(repo, GRAPH_INIT, f'__version__ = "{version}"\n')
    write(repo, BRAIN_INIT, f'__version__ = "{version}"\n')
    pin = f"research-graph @ git+https://github.com/RoJLD/brain.git@v{version}"
    write(repo, PYPROJECT, f'dependencies = ["{pin}",\n]\n')
    write(repo, COMMON, f"#!/usr/bin/env bash\nbrain_version={version}\nnext=1\n")


# The standard steps as an owner reads them (docs/release.md), continuation lines, a sub-step and prose included
STANDARD_UPGRADE = (
    "### Upgrade\n\nFrom 0.2.5, in this order.\n\n"
    "1. **Install the engine**, in your own terminal: `brain update`, then `y`.\n"
    "   A brain that declares `engine.installer`: its `-Apply`.\n"
    "2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered.\n"
    "   1. a nested line is part of its step.\n"
    "3. **Refresh the public stamp:** `brain check --public --history` in each public repo's checkout.\n\n"
    "Nothing to run for the rest.\n\n- A note.\n\n### Fixes\n\n- A fix.\n")
# A section with no ### Upgrade at all
NO_UPGRADE = "### Changes\n\n- A change.\n"


def changelogs(repo: Path, version: str, brain_body: str = STANDARD_UPGRADE, theme: str = " — A theme") -> None:
    write(repo, ROOT_LOG, f"# Changelog\n\n## {version} — 2026-11-09\n\n- Nothing new.\n\n"
                          "## 0.2.5 — 2026-11-04\n\n- Old.\n")
    write(repo, BRAIN_LOG, f"# Changelog\n\n## {version} — 2026-11-09{theme}\n\n{brain_body}\n"
                           "## 0.2.5 — 2026-11-04\n\n### Upgrade\n\n1. An old step.\n")


def frozen(repo: Path, tag: str) -> None:
    """The brain ``tag``'s engine wrote, as installer/freeze_store.py leaves it (its freeze.json and config.json)."""
    write(repo, f"{release_check.STORES}/{tag}/freeze.json", f'{{"tag": "{tag}", "engine": "{tag[1:]}"}}\n')
    write(repo, f"{release_check.STORES}/{tag}/brain/config.json", '{"v": 1}\n')


_TAGGED: list[Path] = []   # the tagged repo, made once per test process (an xdist worker is one), then copied


@pytest.fixture
def repo(tmp_path):
    """A repo tagged v0.2.5, with a schema of each kind and an ordinary module: a copy of one made once per test
    process (its git init, add, commit and tag cost a second on Windows; a copy, a few milliseconds)."""
    if not _TAGGED:
        _TAGGED.append(_tagged(conftest._TEMPLATE_ROOT[0] / "release-repo"))
    return Path(shutil.copytree(_TAGGED[0], tmp_path / "repo", ignore=conftest.NO_LOCKS))


def _tagged(here: Path) -> Path:
    here.mkdir()
    git(here, "init", "-q")
    versions(here, "0.2.5")
    write(here, ROOT_LOG, "# Changelog\n\n## 0.2.5 — 2026-11-04\n\n- Old.\n")
    write(here, BRAIN_LOG, "# Changelog\n\n## 0.2.5 — 2026-11-04\n\n### Upgrade\n\n1. An old step.\n")
    write(here, CONFIG_SCHEMA, '{"properties": {}}\n')
    write(here, STORE_SCHEMA, "node_types: []\n")
    write(here, OTHER, "x = 1\n")
    write(here, release_check.REGISTRY, Path(release_check.__file__).read_text(encoding="utf-8"))  # the tag's SCHEMAS
    frozen(here, "v0.2.5")   # the old-store fixture of the tag (test_a_version_pr_without_the_last_tags_store_fails)
    git(here, "add", "-A")
    # no background maintenance (its objects/maintenance.lock) while a test copies the repo: conftest.git_init's
    git(here, "-c", "maintenance.auto=false", "-c", "gc.auto=0", "commit", "-qm", "first")
    git(here, "tag", "v0.2.5")
    return here


def commit(repo: Path) -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "next")


def run(repo: Path, capsys) -> tuple[int, str]:
    rc = release_check.main(["--repo", str(repo)])
    out = capsys.readouterr()
    return rc, out.out + out.err


# The two cases the job is for


def test_schema_changed_without_an_upgrade_section_fails(repo, capsys):
    versions(repo, "0.3.0")
    changelogs(repo, "0.3.0", NO_UPGRADE)
    write(repo, CONFIG_SCHEMA, MOVED)
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1
    assert "FAILED" in text and CONFIG_SCHEMA in text and "### Upgrade" in text
    assert "number the standard steps" in text and "nothing to run" not in text


def test_schema_changed_with_an_upgrade_section_passes(repo, capsys):
    versions(repo, "0.3.0")
    changelogs(repo, "0.3.0", STANDARD_UPGRADE.replace("\nNothing to run", "4. **Run brain sync**.\n\nNothing to run"))
    write(repo, CONFIG_SCHEMA, MOVED)
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 0, text
    assert CONFIG_SCHEMA in text and "FAILED" not in text


# Around them


def test_any_pr_with_an_unreleased_section_or_a_bad_fragment_fails(repo, capsys):
    """The fragments (wi-brain-changelog-unreleased-collisions): a PR writes packages/brain/changes/<item>.md, never
    the CHANGELOG's ## Unreleased, which made every parallel PR collide."""
    write(repo, BRAIN_LOG, "# Changelog\n\n## Unreleased\n\n- a bullet\n\n## 0.2.5 — 2026-11-04\n\n- Old.\n")
    write(repo, "packages/brain/changes/wi-x.md", "- no section line\n")
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1 and "not a version PR" in text
    assert "a '## Unreleased' section: write the entry as a fragment" in text
    assert "wi-x.md: its first line is 'section:" in text


def test_the_fragments_adr_check_says_when_it_could_not_run(repo, capsys, monkeypatch, tmp_path):
    """wi-brain-fragment-adr-title-lint: with no records store reachable (no config.json), the fragments' check
    against the records' ADR titles is skipped and the job says so, its fragments passing."""
    write(repo, "packages/brain/changes/wi-x.md", "section: Fixes\n\n- a fix\n")
    commit(repo)
    monkeypatch.setenv("BRAIN_CONFIG", str(tmp_path / "nowhere" / "config.json"))
    rc, text = run(repo, capsys)
    assert rc == 0 and "not a version PR" in text
    assert ("release-check: the changelog fragments are not checked against the records' ADR titles: no config.json "
            "found") in text


def test_a_version_pr_with_a_fragment_left_fails(repo, capsys):
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6")
    write(repo, "packages/brain/changes/wi-left.md", "section: Fixes\n\n- not compiled\n")
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1 and "wi-left.md: a fragment not compiled into ## 0.2.6" in text


def test_a_version_pr_without_a_schema_change_needs_only_the_standard_steps(repo, capsys):
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6")
    write(repo, OTHER, "x = 2\n")
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 0, text
    assert "no registered schema changed" in text


@pytest.mark.parametrize("left", ["folder", "other tag", "no brain"])
def test_a_version_pr_without_the_last_tags_store_fails(repo, capsys, left):
    """The fixture freeze (wi-brain-old-store-fixture): the brain the last tag wrote is frozen in the version PR, so
    the release's tests ran this checkout on the store an owner upgrades from."""
    import shutil
    stores = repo / release_check.STORES
    shutil.rmtree(stores / "v0.2.5")
    if left == "other tag":
        frozen(repo, "v0.2.4")
    elif left == "no brain":
        write(repo, f"{release_check.STORES}/v0.2.5/freeze.json", '{"tag": "v0.2.5"}\n')
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6")
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1 and "no store of v0.2.5 frozen" in text and "installer/freeze_store.py v0.2.5" in text
    frozen(repo, "v0.2.5")
    assert run(repo, capsys)[0] == 0                   # the working tree is read: frozen, not committed yet


def test_any_other_pr_needs_no_frozen_store(repo, capsys):
    import shutil
    shutil.rmtree(repo / release_check.STORES)
    write(repo, OTHER, "x = 2\n")
    commit(repo)
    assert run(repo, capsys)[0] == 0


def test_a_store_schema_counts_too(repo, capsys):
    versions(repo, "0.3.0")
    changelogs(repo, "0.3.0", NO_UPGRADE)
    write(repo, STORE_SCHEMA, "node_types: [Lesson]\n")
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1
    assert STORE_SCHEMA in text


def test_a_removed_schema_counts_too(repo, capsys):
    versions(repo, "0.3.0")
    changelogs(repo, "0.3.0", NO_UPGRADE)
    (repo / CONFIG_SCHEMA).unlink()
    commit(repo)
    assert run(repo, capsys)[0] == 1


def test_a_schema_changed_in_an_earlier_pr_since_the_tag_still_counts(repo, capsys):
    write(repo, CONFIG_SCHEMA, MOVED)
    commit(repo)
    versions(repo, "0.3.0")
    changelogs(repo, "0.3.0", NO_UPGRADE)
    commit(repo)
    assert run(repo, capsys)[0] == 1


@pytest.mark.parametrize("body", [
    "### Upgrade\n\n### Changes\n\n- A change.\n",   # an empty section says nothing
    "### Upgrade\n",
    "- ### Upgrade is only named here.\n",
    "### Changes\n\n- Upgrade by hand.\n",
])
def test_an_upgrade_section_that_says_nothing_does_not_count(repo, capsys, body):
    versions(repo, "0.3.0")
    changelogs(repo, "0.3.0", body)
    write(repo, CONFIG_SCHEMA, "{}\n")
    commit(repo)
    assert run(repo, capsys)[0] == 1


def test_the_upgrade_section_of_another_version_does_not_count():
    log = ("## Unreleased\n\n### Upgrade\n\n1. Later.\n\n## 0.2.6 — d\n\n- No section.\n\n"
           "## 0.2.5 — d\n\n### Upgrade\n\n1. Old.\n")
    assert release_check.upgrade_section(log, "0.2.6") is None
    assert release_check.upgrade_section(log, "0.2.5") == "1. Old."
    assert release_check.upgrade_section(log, "0.2.4") is None


def test_the_upgrade_section_ends_at_the_next_heading():
    log = "## 0.2.6 — d\n\n### Upgrade\n\n1. Step.\n\n### Changes\n\n- Other.\n\n## 0.2.5 — d\n\n- Old.\n"
    assert release_check.upgrade_section(log, "0.2.6") == "1. Step."


def test_any_other_pr_passes_at_once_even_with_a_schema_change(repo, capsys):
    write(repo, CONFIG_SCHEMA, MOVED)
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 0, text
    assert "not a version PR" in text


@pytest.mark.parametrize("left_behind, expected", [
    (GRAPH_INIT, "the versions differ"),
    (BRAIN_INIT, "the versions differ"),
    (PYPROJECT, "does not pin research-graph at v0.2.6"),
    (COMMON, "brain_version=0.2.6"),
])
def test_a_place_the_version_pr_left_behind_fails(repo, capsys, left_behind, expected):
    before = (repo / left_behind).read_text(encoding="utf-8")
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6")
    write(repo, left_behind, before)
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1
    assert expected in text


@pytest.mark.parametrize("log", [ROOT_LOG, BRAIN_LOG])
def test_a_changelog_without_the_versions_section_fails(repo, capsys, log):
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6")
    write(repo, log, "# Changelog\n\n## Unreleased\n\n- Not dated yet.\n")
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1
    assert f"{log} has no section ## 0.2.6" in text


def test_a_section_without_a_date_fails(repo, capsys):
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6")
    write(repo, ROOT_LOG, "# Changelog\n\n## 0.2.6\n\n- Not dated.\n")
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1
    assert "has no date" in text


def test_a_version_behind_the_tag_fails(repo, capsys):
    versions(repo, "0.2.4")
    changelogs(repo, "0.2.4")
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1
    assert "is not after the last tag" in text


def test_no_version_found_fails(repo, capsys):
    write(repo, GRAPH_INIT, "nothing = 1\n")
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1
    assert "no __version__" in text


def test_no_tag_is_neither_a_pass_nor_a_failure(tmp_path, capsys):
    here = tmp_path / "untagged"
    here.mkdir()
    git(here, "init", "-q")
    versions(here, "0.2.6")
    commit(here)
    rc, text = run(here, capsys)
    assert rc == 2
    assert "cannot tell" in text


def test_a_tag_that_does_not_exist_is_neither_a_pass_nor_a_failure(repo, capsys):
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6")
    rc = release_check.main(["--repo", str(repo), "--against", "v9.9.9"])
    assert rc == 2
    assert "cannot tell" in capsys.readouterr().err


def test_the_script_runs_alone_as_ci_runs_it(repo):
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6")
    write(repo, CONFIG_SCHEMA, "{}\n")
    commit(repo)
    done = subprocess.run([sys.executable, "-I", str(SCRIPT), "--repo", str(repo)], capture_output=True, text=True,
                          encoding="utf-8", check=False)
    assert done.returncode == 1
    assert "FAILED" in done.stderr


def test_the_script_writes_utf_8_to_a_pipe_whatever_the_code_page(repo):
    """A message that quotes « a title » reaches a UTF-8 reader as written (on Windows a pipe is in the ANSI page)."""
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6", theme="")
    commit(repo)
    env = {**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}   # what a Windows pipe gets (-I drops it)
    done = subprocess.run([sys.executable, str(SCRIPT), "--repo", str(repo)], capture_output=True, env=env, check=False)
    assert done.returncode == 1
    assert "« The version policy »" in done.stderr.decode("utf-8")


# The version policy (docs/release.md, « The version policy »)


@pytest.mark.parametrize("tag, version, patch", [
    ("v0.2.5", "0.2.6", True),
    ("v0.2.5", "0.2.9", True),
    ("v0.2.5", "0.3.0", False),
    ("v0.2.5", "1.0.0", False),
    ("v1.0.0", "1.0.1", True),
    ("v0.2.5", "0.2.5", False),
    ("v0.2.5", "0.2.4", False),
    ("v0.2.5", "0.2.6rc1", False),
])
def test_a_patch_moves_only_the_last_number(tag, version, patch):
    assert release_check.is_patch(tag, version) is patch


def test_a_patch_with_a_schema_change_fails_even_with_its_upgrade_section(repo, capsys):
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6", "### Upgrade\n\n1. Run brain sync.\n\n### Changes\n\n- A change.\n")
    write(repo, CONFIG_SCHEMA, MOVED)
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1
    assert "0.2.6 is a patch of v0.2.5 and registered schemas changed" in text and CONFIG_SCHEMA in text
    assert "minor version" in text


def test_the_same_change_as_a_minor_version_passes(repo, capsys):
    versions(repo, "0.3.0")
    changelogs(repo, "0.3.0", STANDARD_UPGRADE.replace("\nNothing to run",
                                                       "4. **Edit config.json** by hand.\n\nNothing to run"))
    write(repo, CONFIG_SCHEMA, MOVED)
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 0, text
    assert "a patch of" not in text


def test_a_patch_with_only_the_standard_steps_passes(repo, capsys):
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6", STANDARD_UPGRADE)
    write(repo, OTHER, "x = 2\n")
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 0, text
    assert "a patch of v0.2.5" in text


def test_unreleased_numbers_each_owner_action_as_a_step():
    """docs/release.md: the next release's Upgrade, now in its fragments (packages/brain/changes, section Upgrade),
    numbers its steps beside the standard ones. An owner action written as a bullet is invisible to release_check,
    which then lets a patch through (#50's review): so the Upgrade fragments, when there are any, hold no bullet and
    number every standard step."""
    import changelog
    frags = [f for f in changelog.load(PACKAGE.parents[1], "brain")[0] if f.section == "Upgrade"]
    if not frags:
        return
    upgrade = "\n".join(f.body for f in frags)
    assert not [line for line in upgrade.splitlines() if line.startswith(("- ", "* "))], upgrade
    assert release_check.standard_steps_missing(upgrade) == []


@pytest.mark.parametrize("version", ["0.2.6", "0.3.0"])
def test_a_version_without_an_upgrade_section_fails(repo, capsys, version):
    """Every release asks the standard steps of an owner (« The standard steps »): a patch with nothing else to do
    still numbers them, so that `brain update` prints them."""
    versions(repo, version)
    changelogs(repo, version, "### Fixes\n\n- A fix.\n")
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1
    assert f"the section ## {version} does not number the standard steps" in text
    for title in release_check.STANDARD_STEPS:
        assert f"**{title}**" in text, title


@pytest.mark.parametrize("version", ["0.2.6", "0.3.0"])
@pytest.mark.parametrize("left_out", [0, 1, 2])
def test_an_upgrade_section_without_one_of_the_standard_steps_fails(repo, capsys, version, left_out):
    lines = STANDARD_UPGRADE.splitlines(keepends=True)
    steps = [i for i, line in enumerate(lines) if release_check.STEP_RE.match(line)]
    title = release_check.STANDARD_STEPS[left_out]
    body = "".join(line for i, line in enumerate(lines) if i != steps[left_out])
    versions(repo, version)
    changelogs(repo, version, body)
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1
    missing = text.split("does not number the standard steps", 1)[1].splitlines()[0]
    assert f"**{title}**" in missing
    assert [other for other in release_check.STANDARD_STEPS if f"**{other}**" in missing] == [title]


def test_the_standard_steps_are_found_by_their_title():
    assert release_check.standard_steps_missing(STANDARD_UPGRADE) == []
    assert release_check.standard_steps_missing("") == list(release_check.STANDARD_STEPS)
    # a sub-step, a bullet or a step with no bold title is not one
    assert release_check.standard_steps_missing("   1. **Install the engine**\n- 2. **Refresh the public stamp**\n"
                                                "3. Restart the Claude Code sessions\n") == list(
        release_check.STANDARD_STEPS)


@pytest.mark.parametrize("step", [
    "4. **Read this if a script of yours runs `brain --project P`:** it now acts on the worktree.",  # 0.2.7's step 4
    "4. **Check the configuration first**, with the old engine still installed.",
    "4. Run `brain merge-driver install --apply`.",                                               # no title at all
    "4) **Edit config.json**: add `usage.plans`.",
])
def test_a_patch_with_a_step_beyond_the_standard_ones_fails(repo, capsys, step):
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6", STANDARD_UPGRADE.replace("\nNothing to run", f"{step}\n\nNothing to run"))
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1
    assert "asks more than the standard steps" in text and step in text


def test_the_standard_steps_are_told_apart_by_their_title():
    upgrade = ("1. **install the engine.** again\n"
               "2. **Restart the Claude Code sessions:** now\n"
               "   3. **An indented line** is part of the step above\n"
               "10. **Refresh the public stamp**\n"
               "- 4. **A bullet** is not a step\n"
               "5. **Restart Claude Code's sessions**, another title\n"
               "6. Install the engine, with no bold title\n")
    assert release_check.steps_beyond_standard(upgrade) == [
        "5. **Restart Claude Code's sessions**, another title", "6. Install the engine, with no bold title"]
    assert release_check.steps_beyond_standard("Nothing to run.") == []


def test_a_minor_version_may_ask_anything(repo, capsys):
    versions(repo, "0.3.0")
    changelogs(repo, "0.3.0", STANDARD_UPGRADE.replace("\nNothing to run",
                                                       "4. **Edit config.json**.\n\nNothing to run"))
    commit(repo)
    assert run(repo, capsys)[0] == 0


HOTFIX = "- A guard no longer refuses every commit: it reads the config\n  before the index.\n"


def test_an_entry_a_patch_from_release_x_y_released_fails_in_the_next_version(repo, capsys):
    """The fix merged on main, shipped in 0.2.6 from release/0.2; release/0.2 merged back and main's Unreleased kept
    it."""
    versions(repo, "0.3.0")
    write(repo, ROOT_LOG, "# Changelog\n\n## 0.3.0 — 2026-11-16\n\n- Nothing new.\n\n"
                          "## 0.2.6 — 2026-11-10\n\n- Same.\n")
    write(repo, BRAIN_LOG, f"# Changelog\n\n## 0.3.0 — 2026-11-16 — A theme\n\n### Fixes\n\n- Another fix.\n"
                           f"{HOTFIX.replace('it reads', 'it  reads')}\n"
                           f"## 0.2.6 — 2026-11-10 — The guard\n\n### Fixes\n\n{HOTFIX}\n"
                           "## 0.2.5 — 2026-11-04\n\n### Upgrade\n\n1. An old step.\n")
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1
    assert "the section ## 0.3.0 repeats an entry that 0.2.6 released: A guard no longer refuses" in text
    assert "Another fix" not in text


def test_entries_are_bullets_with_their_continuation_lines():
    log = ("## Unreleased\n\n- Pending.\n\n## 0.2.6 — 2026-11-10 — T\n\n### Fixes\n\n- One\n  two.\n- Three.\n"
           "Not a bullet.\n  - nor this.\n\n## 0.2.5 — 2026-11-04\n\n1. A step.\n- Pending.\n")
    assert release_check.entries(log) == {"0.2.6": ["One two.", "Three."], "0.2.5": ["Pending."]}
    assert release_check.entries_already_released(log, "0.2.6") == []
    assert release_check.entries_already_released(log + "\n## 0.2.4 — 2026-11-01\n\n- Three.\n", "0.2.6") == [
        ("Three.", "0.2.4")]


def test_an_entry_the_root_changelog_repeats_fails_too(repo, capsys):
    """The merge back takes the fix out of both CHANGELOGs' Unreleased (« 3. The tag »): research-graph's is read
    too."""
    versions(repo, "0.3.0")
    write(repo, ROOT_LOG, f"# Changelog\n\n## 0.3.0 — 2026-11-16\n\n- Another change.\n{HOTFIX}\n"
                          f"## 0.2.6 — 2026-11-10\n\n{HOTFIX}\n## 0.2.5 — 2026-11-04\n\n- Old.\n")
    write(repo, BRAIN_LOG, f"# Changelog\n\n## 0.3.0 — 2026-11-16 — A theme\n\n{STANDARD_UPGRADE}\n"
                           "## 0.2.6 — 2026-11-10 — The guard\n\n- No change in the command.\n\n"
                           "## 0.2.5 — 2026-11-04\n\n### Upgrade\n\n1. An old step.\n")
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1
    assert f"{ROOT_LOG}: the section ## 0.3.0 repeats an entry that 0.2.6 released: A guard no longer refuses" in text
    assert BRAIN_LOG + ": the section" not in text


def test_what_repeats_by_design_is_no_repeated_entry():
    """A distribution with no change says so in one line, the same each time, and every ### Upgrade numbers the
    standard steps: neither is an entry released twice."""
    no_change = "- No change in `research-graph`: the version moves with the shared tag.\n"
    log = (f"## 0.3.0 — 2026-11-16\n\n{no_change}\n## 0.2.7 — 2026-11-09\n\n{no_change}\n")
    assert release_check.entries_already_released(log, "0.3.0") == []
    upgrade = "### Upgrade\n\n1. **Install the engine**\n   - A brain that declares `engine.installer`: its `-Apply`.\n"
    log = (f"## 0.3.0 — 2026-11-16 — T\n\n{upgrade}\n### Changes\n\n- New.\n\n"
           f"## 0.2.7 — 2026-11-09 — T\n\n{upgrade}\n### Changes\n\n- Old.\n")
    assert release_check.entries(log) == {"0.3.0": ["New."], "0.2.7": ["Old."]}
    assert release_check.entries_already_released(log, "0.3.0") == []


@pytest.mark.parametrize("log", [BRAIN_LOG, ROOT_LOG])
def test_the_changelogs_repeat_no_released_entry(log):
    text = (ROOT / log).read_text(encoding="utf-8")
    for version in release_check.entries(text):
        assert release_check.entries_already_released(text, version) == [], version


@pytest.mark.parametrize("after_the_date", ["", " ", " —", " — :", " - "])
def test_a_section_heading_without_a_theme_fails(repo, capsys, after_the_date):
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6", theme=after_the_date)
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1
    assert "names no theme" in text


def test_the_theme_is_what_follows_the_date():
    assert release_check.theme(" — 2026-11-10 — The review fixes") == "The review fixes"
    assert release_check.theme(" — 2026-11-10: guards") == "guards"
    assert release_check.theme(" — 2026-11-10") == ""
    assert release_check.theme(" — no date — a theme") == ""
    assert release_check.theme(" (2026-11-10) — guards") == "guards"


@pytest.mark.parametrize("heading", ["## 0.2.6 (2026-11-09)", "## 0.2.6 — 2026-11-09 — )", "## 0.2.6 [2026-11-09] — …",
                                     "## 0.2.6 — 2026-11-09 — « »"])
def test_punctuation_after_the_date_is_no_theme(repo, capsys, heading):
    """A theme says what the release is about: what is left after the date has a letter or a digit in it."""
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6")
    log = (repo / BRAIN_LOG).read_text(encoding="utf-8").replace("## 0.2.6 — 2026-11-09 — A theme", heading)
    write(repo, BRAIN_LOG, log)
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1
    assert "names no theme" in text


def test_the_root_changelog_needs_no_theme(repo, capsys):
    """research-graph's section is often one line: the theme is said once, in the brain's."""
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6")
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 0, text


# This repo's own contract


def test_every_registered_format_has_its_schema_declared():
    folders = {p.name for p in (PACKAGE / "tests" / "fixtures" / "formats").iterdir() if p.is_dir()}
    assert folders <= set(release_check.registered(ROOT))
    assert set(release_check.registered(ROOT)) - folders == {"store"}


def test_every_json_schema_of_the_engine_is_registered():
    registered = {path for paths in release_check.registered(ROOT).values() for path in paths}
    found = {p.relative_to(ROOT).as_posix() for p in (PACKAGE / "src" / "brain" / "schemas").glob("*.schema.json")}
    assert found and found <= registered


def test_every_format_has_its_schema_file():
    assert [name for name, paths in release_check.registered(ROOT).items() if not paths] == []   # permissions: since 0.3.3


def test_every_registered_schema_file_exists():
    for paths in release_check.registered(ROOT).values():
        for path in paths:
            assert (ROOT / path).is_file(), path


def test_the_real_version_files_are_where_the_script_reads_them():
    for path in (*release_check.VERSIONS.values(),):
        assert release_check.version_in(ROOT, path)
    assert "brain_version=" in (ROOT / COMMON).read_text(encoding="utf-8")
    assert "research-graph @ git+https://github.com/RoJLD/brain.git@v" in (ROOT / PYPROJECT).read_text(encoding="utf-8")


def test_the_changelog_says_each_upgrade():
    """The 0.2.5 section, and the steps from 0.2.5 (the item's part 1)."""
    log = (ROOT / BRAIN_LOG).read_text(encoding="utf-8")
    assert "brain sync" in release_check.upgrade_section(log, "0.2.5")
    # Unreleased until the version PR dates it: this test must pass on that PR as well
    upgrade = release_check.upgrade_section(log, "0.2.6")
    if upgrade is None:
        unreleased = log.split("## Unreleased", 1)[1].split("\n## ", 1)[0]
        upgrade = unreleased.split("### Upgrade", 1)[1].split("\n### ", 1)[0]
    for needed in ("brain update", "engine.pin", "brain config --check", "brain check --public --history",
                   "Restart the Claude Code sessions"):
        assert needed in upgrade, needed


def test_ci_runs_the_job_on_pull_requests():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    job = ci.split("  release-check:", 1)[1].split("\n  release-tag:", 1)[0]
    assert "github.event_name == 'pull_request'" in job
    assert "fetch-depth: 0" in job     # describe and diff need the tags
    assert "packages/brain/installer/release_check.py" in job


def test_the_release_page_says_each_step():
    page = (ROOT / "docs" / "release.md").read_text(encoding="utf-8")
    for needed in ("### Upgrade", "release-check", "compat-prev", "release-tag", "git tag -s", "engine.pin",
                   "brain check --public --history", "tests/fixtures/formats", "brain_version",
                   "installer/freeze_store.py vP", "tests/fixtures/stores/vP/"):
        assert needed in page, needed


def test_the_release_page_writes_the_version_policy():
    page = (ROOT / "docs" / "release.md").read_text(encoding="utf-8")
    policy = page.split("## The version policy", 1)[1].split("\n## ", 1)[0]
    for needed in ("minor", "patch", "theme", "cut from the last tag", "cadence", "review fixes", "0.2.7",
                   "## X.Y.Z — YYYY-MM-DD — theme"):
        assert needed in policy, needed


def test_the_policy_examples_say_they_were_patches_before_it():
    """0.2.5 and 0.2.6 were patches, released before the policy: an example that names them as minor versions says so,
    and the page says every release up to 0.2.7 predates the policy, not 0.2.7 alone."""
    page = (ROOT / "docs" / "release.md").read_text(encoding="utf-8")
    policy = page.split("## The version policy", 1)[1].split("\n## ", 1)[0]
    rows = [line for line in policy.splitlines() if line.startswith("| ") and "`0.Y.0`" in line]
    assert rows
    for row in rows:
        for version in ("0.2.5", "0.2.6"):
            if version in row:
                assert f"{version}, a patch before this policy, would be 0.Y.0 under it" in row, row
    assert "Every release up to 0.2.7 predates this policy" in policy


def test_the_page_says_which_releases_were_cut_as_patches():
    """Not every release before the policy was a patch: the last minor one, read from the CHANGELOG, is named as the
    one after which every release was (the root CHANGELOG, which goes back to 0.1.0)."""
    log = (ROOT / ROOT_LOG).read_text(encoding="utf-8")
    released = [line.split()[1] for line in log.splitlines() if release_check.HEADING_RE.match(line)]
    released.sort(key=lambda version: tuple(map(int, version.split("."))))
    released = released[:released.index("0.2.7") + 1]
    minors = [now for before, now in zip(released, released[1:]) if not release_check.is_patch(f"v{before}", now)]
    assert minors and minors[-1] == "0.2.0"
    page = (ROOT / "docs" / "release.md").read_text(encoding="utf-8")
    policy = " ".join(page.split("## The version policy", 1)[1].split("\n## ", 1)[0].split())
    assert f"every one after {minors[-1]} was cut as a patch" in policy
    assert "predates this policy and was cut as a patch" not in policy


def test_the_release_page_says_one_thing_of_a_release_with_nothing_else_to_do():
    """Every Upgrade numbers the standard steps, so no release has nothing to do: « The standard steps » and section 2
    both say « Nothing to run for the rest », and neither says a bare « Nothing to run »."""
    page = (ROOT / "docs" / "release.md").read_text(encoding="utf-8")
    standard = page.split("### The standard steps", 1)[1].split("\n## ", 1)[0]
    version_pr = page.split("## 2. The version PR", 1)[1].split("\n## ", 1)[0]
    for part in (standard, version_pr):
        assert "« Nothing to run for the rest »" in part
    assert "« Nothing to run »" not in page


def test_choose_the_number_gives_both_rows_of_the_policy_for_a_minor():
    """Section 1's bullet is the guidance read when choosing: a step beyond the standard ones, and a format that moves
    (a registered schema, what `brain init` wrote once) even with no step, each make it 0.Y.0."""
    page = (ROOT / "docs" / "release.md").read_text(encoding="utf-8")
    before = page.split("## 1. Before the version PR", 1)[1].split("\n## ", 1)[0]
    bullet = " ".join(before.split("**Choose the number**", 1)[1].split("\n- ", 1)[0].split())
    for needed in ("beyond the standard steps", "registered schema", "`brain init` wrote once", "even with no step",
                   "`0.Y.0`"):
        assert needed in bullet, needed


def test_the_tag_section_names_the_theme_and_the_patch_that_cannot_wait():
    """The policy names the theme in the tag message and cuts a fix that cannot wait from release/X.Y (« 3. The tag »):
    the tag section shows both, and says that release-tag does not check the theme."""
    page = (ROOT / "docs" / "release.md").read_text(encoding="utf-8")
    tag = page.split("## 3. The tag", 1)[1].split("\n## ", 1)[0]
    assert 'git tag -s vX.Y.Z -m "brain X.Y.Z and research-graph X.Y.Z — theme: what it brings"' in tag
    assert "git switch release/X.Y" in tag and "release/X.Y` merges back into main" in tag
    assert "does not check the theme" in tag
    assert "deletes from main every fragment that `## X.Y.Z+1` now holds" in tag
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "theme" not in ci.split("  release-tag:", 1)[1]   # what the page says of the job stays true


def test_the_release_page_gives_each_standard_step_its_title():
    """The template an Upgrade section copies, so that a patch's steps are the ones the check knows."""
    page = (ROOT / "docs" / "release.md").read_text(encoding="utf-8")
    template = page.split("### The standard steps", 1)[1].split("\n#", 1)[0]
    assert release_check.steps_beyond_standard(template) == []
    for title in release_check.STANDARD_STEPS:
        assert f"**{title}**" in template, title


def test_the_script_and_the_policy_keep_to_120_columns():
    """The repo's wrap (ruff's line-length); CI ignores E501, so this is where it is held. A table row is one line."""
    long = [f"release_check.py:{n}" for n, line in enumerate(SCRIPT.read_text(encoding="utf-8").splitlines(), 1)
            if len(line) > 120]
    page = (ROOT / "docs" / "release.md").read_text(encoding="utf-8")
    policy = page.split("## The version policy", 1)[1].split("\n## ", 1)[0]
    long += [line[:40] for line in policy.splitlines() if len(line) > 120 and not line.startswith("|")]
    assert long == []


def test_0_2_7_is_the_last_release_before_the_policy():
    """Decided 2026-11-09: 0.2.7 stays a patch. Its Upgrade asked more than the standard steps: the policy, not 0.2.7,
    is what changed, so the check never runs against it (a version PR is checked against the tag before it).

    The check would refuse three of its four steps, and the page says which and why: step 4, the one beyond the
    standard steps, and steps 2 and 3, the standard ones under the titles they had before the policy named them."""
    upgrade = release_check.upgrade_section((ROOT / BRAIN_LOG).read_text(encoding="utf-8"), "0.2.7")
    assert release_check.is_patch("v0.2.6", "0.2.7")
    beyond = release_check.steps_beyond_standard(upgrade)
    titles = [release_check.TITLE_RE.match(release_check.STEP_RE.match(line).group(1)).group(1) for line in beyond]
    assert [line.split(".", 1)[0] for line in beyond] == ["2", "3", "4"], beyond
    assert titles[2].startswith("Read this if a script of yours runs `brain --project P`"), beyond
    page = (ROOT / "docs" / "release.md").read_text(encoding="utf-8")
    note = page.split("0.2.7 is the last release before this policy", 1)[1].split("\n\n", 1)[0]
    for old_title in titles[:2]:
        assert f"**{old_title}**" in note, old_title
    assert "`brain --project P`" in note


# The closure rule (brain.waves): with --store, the wave the version names may hold no open item left behind

WAVE_STORE = {
    "schema.yaml": "node_types: [WorkItem, Milestone]\nedge_types: [part_of]\n"
                   "statuses: [todo, doing, done, dropped, pending, reached]\n",
    "nodes/work.yaml": (
        "- {id: wave-0.2.6, type: Milestone, status: pending, title: W, props: {kind: wave, release: 0.2.6}}\n"
        "- {id: wave-0.2.7, type: Milestone, status: pending, title: N, props: {kind: wave, release: 0.2.7}}\n"
        "- {id: wi-open, type: WorkItem, status: todo, title: Open}\n"
        "- {id: wi-done, type: WorkItem, status: done, title: Done}\n"),
    "edges/work.yaml": ("- {from: wi-open, to: wave-0.2.6, type: part_of}\n"
                        "- {from: wi-done, to: wave-0.2.6, type: part_of}\n"),
}


def test_a_version_pr_whose_wave_holds_an_open_item_fails_with_store(repo, tmp_path, capsys):
    store = tmp_path / "plan"
    for rel, text in WAVE_STORE.items():
        write(store, rel, text)
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6")
    commit(repo)
    assert run(repo, capsys)[0] == 0   # without --store: the closure is not checked
    rc = release_check.main(["--repo", str(repo), "--store", str(store)])
    text = "".join(capsys.readouterr())
    assert rc == 1
    assert "FAILED: wave 0.2.6 (wave-0.2.6) holds 1 open item(s) neither carried nor dropped: wi-open" in text
    write(store, "nodes/work.yaml", WAVE_STORE["nodes/work.yaml"].replace(
        "title: Open}", "title: Open, props: {carried_to: 0.2.7}}"))
    rc = release_check.main(["--repo", str(repo), "--store", str(store)])
    text = "".join(capsys.readouterr())
    assert rc == 1   # carried, but the wave was never closed: brain next would keep showing it
    assert "wave 0.2.6 (wave-0.2.6) is still pending: brain wave close 0.2.6 --write" in text
    write(store, "nodes/work.yaml", WAVE_STORE["nodes/work.yaml"].replace(
        "title: Open}", "title: Open, props: {carried_to: 0.2.7}}").replace(
        "status: pending, title: W", "status: reached, title: W"))
    rc = release_check.main(["--repo", str(repo), "--store", str(store)])
    text = "".join(capsys.readouterr())
    assert rc == 0, text
    assert "the wave 0.2.6 in" in text and ": wave-0.2.6 (0.2.6), closed" in text   # the wave it checked, named
    assert "(read by brain " in text   # which engine read the store: a wave's label depends on it
    assert release_check.main(["--repo", str(repo), "--store", str(tmp_path / "nowhere")]) == 2


SHIPPED_STORE = {
    "schema.yaml": WAVE_STORE["schema.yaml"],
    "nodes/work.yaml": (
        "- {id: wave-0.2.5, type: Milestone, status: reached, title: P, props: {kind: wave, release: 0.2.5}}\n"
        "- {id: wave-0.2.6, type: Milestone, status: pending, title: W, props: {kind: wave, release: 0.2.6}}\n"
        "- {id: wi-open, type: WorkItem, status: todo, title: Open}\n"),
    "edges/work.yaml": "- {from: wi-open, to: wave-0.2.6, type: part_of}\n",
}


def test_a_wave_that_ships_under_another_number_is_found_and_checked(repo, tmp_path, capsys, monkeypatch):
    """wi-brain-release-check-shipped-wave: wave 0.2.6 ships as 0.3.0 (a minor). Its version PR finds it (the jump
    while it is pending, its props.shipped_as once reached) and checks it. A wave reached by hand records no
    shipped_as: the last tag (v0.2.5) tells it, wave 0.2.5 shipped as itself (also how a wave the 0.5.0 engine closed
    reads) and wave 0.2.6, reached after it, ships as 0.3.0 and is the one checked. When the tag cannot tell (two
    waves reached since it), the version PR is refused instead of passing unread, until what it shipped as is
    recorded."""
    store = tmp_path / "plan"
    for rel, text in SHIPPED_STORE.items():
        write(store, rel, text)
    versions(repo, "0.3.0")
    changelogs(repo, "0.3.0")
    commit(repo)

    def check() -> tuple[int, str]:
        rc = release_check.main(["--repo", str(repo), "--store", str(store)])
        out = capsys.readouterr()
        return rc, out.out + out.err

    rc, text = check()   # pending, an open item: the jump finds wave 0.2.6 and the closure refuses it
    assert rc == 1 and "FAILED: wave 0.3.0 (wave-0.2.6) holds 1 open item(s)" in text, text
    assert "wave-0.2.6 (0.2.6, closed as 0.3.0, a jump), refused" in text
    by_hand = SHIPPED_STORE["nodes/work.yaml"].replace("status: pending, title: W", "status: reached, title: W")
    write(store, "nodes/work.yaml", by_hand)
    rc, text = check()   # closed by hand, an item left open: the tag tells it ships as 0.3.0, so it is checked
    assert rc == 1 and "FAILED: wave 0.3.0 (wave-0.2.6) holds 1 open item(s)" in text, text
    nodes = SHIPPED_STORE["nodes/work.yaml"].replace("status: todo", "status: done")
    write(store, "nodes/work.yaml", nodes.replace("status: pending, title: W", "status: reached, title: W"))
    rc, text = check()
    assert rc == 0, text
    assert "wave-0.2.6 (0.2.6, closed as 0.3.0, reached after the last tag v0.2.5), closed" in text
    two = (nodes.replace("status: pending, title: W", "status: reached, title: W")
           + "- {id: wave-0.2.7, type: Milestone, status: reached, title: N, props: {kind: wave, release: 0.2.7}}\n")
    write(store, "nodes/work.yaml", two)
    rc, text = check()   # two waves reached since the tag: which one ships as 0.3.0 cannot be told
    assert rc == 1, text
    assert ("FAILED: release 0.3.0 names no wave, but wave-0.2.7 (0.2.7) before it was reached without a well-formed "
            "props.shipped_as") in text
    assert "brain item set wave-0.2.7 props.shipped_as=0.3.0 (or =0.2.7 if it shipped as 0.2.7)" in text
    assert "no wave of that release, refused" in text
    legacy = SHIPPED_STORE["nodes/work.yaml"].replace("release: 0.2.6}", "release: 0.3.0}")
    write(store, "nodes/work.yaml", legacy)
    versions(repo, "0.2.6")   # a patch of a wave the 0.5.0 engine closed (no shipped_as), the next wave pinned
    changelogs(repo, "0.2.6")
    commit(repo)
    rc, text = check()
    assert rc == 0, text
    assert "no wave of that release, none to close" in text
    versions(repo, "0.3.0")
    changelogs(repo, "0.3.0")
    commit(repo)
    write(store, "nodes/work.yaml", nodes.replace("status: pending, title: W", "status: reached, title: W"))
    from brain import waves
    old = types.SimpleNamespace(load=waves.load, closure_problems=waves.closure_problems, __file__=waves.__file__)
    with monkeypatch.context() as mp:
        mp.setattr(release_check, "_waves", lambda repo: old)   # an installed engine older than this checkout
        rc, text = check()   # it names no wave and reads no tag: said so, not "no wave of that release"
    assert "(this engine names no wave)" in text and "no wave of that release" not in text, text
    write(store, "nodes/work.yaml", nodes.replace("status: pending, title: W, props: {kind: wave, release: 0.2.6}",
                                                  "status: reached, title: W, props: {kind: wave, release: 0.2.6, "
                                                  "shipped_as: 0.3.0}"))
    rc, text = check()
    assert rc == 0, text
    assert "wave-0.2.6 (0.2.6, closed as 0.3.0, its props.shipped_as), closed" in text   # the wave checked, named
    write(store, "nodes/work.yaml", nodes.replace("status: pending, title: W, props: {kind: wave, release: 0.2.6}",
                                                  "status: reached, title: W, props: {kind: wave, release: 0.2.6, "
                                                  "shipped_as: 0.2.6}"))
    rc, text = check()   # 0.2.6 shipped as itself: 0.3.0 has no wave, and says so
    assert rc == 0, text
    assert "no wave of that release, none to close" in text


def test_store_that_cannot_be_read_gives_exit_2_on_any_pr(repo, tmp_path, capsys):
    """A --store that is no store, or whose YAML does not parse, is exit 2 with one line, never a traceback; a
    non-version PR checks no wave but still refuses a --store it cannot read."""
    assert release_check.main(["--repo", str(repo), "--store", str(tmp_path / "nowhere")]) == 2   # not a version PR
    assert "cannot tell: --store" in capsys.readouterr().err
    store = tmp_path / "plan"
    for rel, text in WAVE_STORE.items():
        write(store, rel, text)
    write(store, "nodes/work.yaml", "- {id: wave-0.2.6, type: [unclosed\n")
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6")
    commit(repo)
    assert release_check.main(["--repo", str(repo), "--store", str(store)]) == 2
    err = capsys.readouterr().err
    assert "release-check: cannot tell: --store" in err and "Traceback" not in err


def _isolated(code: str, deps: Path | None) -> subprocess.CompletedProcess:
    """``code`` in a Python with no site-packages (-I -S): only the stdlib, ``deps`` and what release_check puts on
    sys.path, so brain and research_graph can come from this checkout alone."""
    head = (f"import sys; sys.path.insert(0, {str(SCRIPT.parent)!r})\n"
            + (f"sys.path.insert(0, {str(deps)!r})\n" if deps else "")
            + "import release_check\nfrom pathlib import Path\n")
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "PYTHONHOME")}
    return subprocess.run([sys.executable, "-I", "-S", "-c", head + code], capture_output=True, text=True, env=env,
                          timeout=120)


def test_store_imports_the_engine_and_research_graph_from_this_checkout(tmp_path):
    """--store run with a plain python: brain and research_graph from this checkout (packages/brain/src and src),
    only PyYAML from outside; without PyYAML, exit 2's CannotTell."""
    import shutil

    import yaml
    deps = tmp_path / "deps"
    shutil.copytree(Path(yaml.__file__).parent, deps / "yaml")
    shim = Path(yaml.__file__).parents[1] / "_yaml"
    if shim.is_dir():
        shutil.copytree(shim, deps / "_yaml")
    store = tmp_path / "plan"
    for rel, text in WAVE_STORE.items():
        write(store, rel, text)
    code = (f"try:\n    print(release_check.wave_closure(Path({str(ROOT)!r}), Path({str(store)!r}), '0.2.6'))\n"
            "except release_check.CannotTell as exc:\n    print('cannot tell:', exc)\n")
    r = _isolated(code, deps)
    assert r.returncode == 0, r.stderr
    assert "wave 0.2.6 (wave-0.2.6) holds 1 open item(s) neither carried nor dropped: wi-open" in r.stdout
    r = _isolated(code, None)
    assert r.returncode == 0, r.stderr
    assert r.stdout.startswith("cannot tell: --store needs PyYAML"), r.stdout

# An optional key added to config.json's schema (the owner, 2026-11-10, wi-brain-release-schema-additive)


def test_an_optional_config_key_is_compatible_with_a_patch(repo, capsys):
    """Every config.json the old schema accepts, the new one accepts: an owner has nothing to do, so a patch may hold
    it, with only the standard steps."""
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6")
    write(repo, CONFIG_SCHEMA, '{"properties": {"new": {"type": "number", "description": "x"}}, "title": "T"}\n')
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 0, text
    assert "grown by optional keys only" in text and CONFIG_SCHEMA in text


@pytest.mark.parametrize("old, new", [
    ({"properties": {"a": {"type": "string"}}}, {"properties": {}}),                              # a key removed
    ({"properties": {"a": {"type": "string"}}}, {"properties": {"a": {"type": "number"}}}),      # a type changed
    ({"properties": {}}, {"properties": {"b": {}}, "required": ["b"]}),                          # a required key
    ({"properties": {}}, {"properties": {}, "additionalProperties": False}),                     # a constraint added
    ({"properties": {"a": {"enum": [1, 2]}}}, {"properties": {"a": {"enum": [1]}}}),             # an enum narrowed
    ({"properties": {"a": {"minimum": 0}}}, {"properties": {"a": {"minimum": 1}}}),              # a bound moved
    ({"properties": {"o": {"properties": {}, "required": []}}},
     {"properties": {"o": {"properties": {"x": {}}, "required": ["x"]}}}),                       # nested and required
])
def test_any_other_schema_change_is_not_additive(old, new):
    assert not release_check.additive(old, new)


def test_additive_reads_nested_objects_and_prose():
    old = {"properties": {"usage": {"type": "object", "additionalProperties": False,
                                    "properties": {"guard": {"properties": {"memory": {"type": "number"}}}}}}}
    new = {"description": "new words", "properties": {"usage": {
        "type": "object", "additionalProperties": False, "description": "d",
        "properties": {"guard": {"properties": {"memory": {"type": "number", "description": "d"},
                                                "floor": {"type": "number"}}}, "plans": {}}}}}
    assert release_check.additive(old, new)


def test_an_optional_record_key_still_moves_the_format(repo, capsys):
    """Only config.json's schema may grow in a patch: a record written here is read by older engines elsewhere."""
    ar = "packages/brain/src/brain/schemas/ar.schema.json"
    write(repo, ar, '{"properties": {}}\n')
    commit(repo)
    git(repo, "tag", "-f", "v0.2.5")
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6")
    write(repo, ar, '{"properties": {"new": {}}}\n')
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1 and "a format that moves is a minor version" in text and ar in text


def test_docgraph_grows_by_an_optional_key_in_a_patch(repo, capsys):
    """docgraph/v1 is read tolerantly (the owner, 2026-11-12): an optional key added within v1 is a patch's; a key
    made required still moves the format."""
    dg = "packages/brain/src/brain/schemas/docgraph.schema.json"
    assert "docgraph" in release_check.ADDITIVE
    write(repo, dg, '{"properties": {"schema": {"const": "docgraph/v1"}}, "required": ["schema"]}\n')
    commit(repo)
    git(repo, "tag", "-f", "v0.2.5")
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6")
    write(repo, dg, '{"properties": {"schema": {"const": "docgraph/v1"}, "extra": {"type": "string"}}, '
                    '"required": ["schema"]}\n')
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 0 and "grown by optional keys" in text and dg in text, text
    write(repo, dg, '{"properties": {"schema": {"const": "docgraph/v1"}, "extra": {"type": "string"}}, '
                    '"required": ["schema", "extra"]}\n')
    commit(repo)
    rc, text = run(repo, capsys)
    assert rc == 1 and "a format that moves is a minor version" in text and dg in text


def test_moved_schemas_errs_towards_a_minor(repo):
    """A config schema new since the tag, one that does not parse, a required list reordered, a scalar of another type:
    each moves the format (never a patch by mistake)."""
    write(repo, CONFIG_SCHEMA, '{"properties": {}, "required": ["a", "b"], "additionalProperties": false}\n')
    commit(repo)
    git(repo, "tag", "-f", "v0.2.5")
    write(repo, CONFIG_SCHEMA, '{"properties": {}, "required": ["b", "a"], "additionalProperties": false}\n')
    assert release_check.moved_schemas(repo, "v0.2.5", [CONFIG_SCHEMA]) == ([CONFIG_SCHEMA], [])
    write(repo, CONFIG_SCHEMA, '{"properties": {}, "required": ["a", "b"], "additionalProperties": 0}\n')
    assert release_check.moved_schemas(repo, "v0.2.5", [CONFIG_SCHEMA]) == ([CONFIG_SCHEMA], [])
    write(repo, CONFIG_SCHEMA, "{not json\n")
    assert release_check.moved_schemas(repo, "v0.2.5", [CONFIG_SCHEMA]) == ([CONFIG_SCHEMA], [])
    git(repo, "rm", "-q", "--cached", CONFIG_SCHEMA)
    commit(repo)
    git(repo, "tag", "-f", "v0.2.5")
    write(repo, CONFIG_SCHEMA, '{"properties": {}}\n')   # new since the tag, of a format the tag registered
    assert release_check.moved_schemas(repo, "v0.2.5", [CONFIG_SCHEMA]) == ([CONFIG_SCHEMA], [])
    write(repo, CONFIG_SCHEMA, '{"properties": {}, "required": ["a", "b"], "additionalProperties": false}\n')
    store_extra = "packages/brain/src/brain/templates/generic/boundary.yaml"   # a format that exists: a new file moves
    write(repo, store_extra, "rules: []\n")
    assert release_check.moved_schemas(repo, "v0.2.5", [store_extra]) == ([store_extra], [])


def test_a_whole_new_format_is_a_patchs(repo, capsys):
    """A registered format none of whose files exists at the tag (the owner's decision of 2026-11-10): no brain holds
    one and older engines never read it, so a patch may add it; a file new to a format that exists still moves."""
    widgets = "packages/brain/src/brain/schemas/widgets.schema.json"
    old = dict(release_check.SCHEMAS)
    release_check.SCHEMAS["widgets"] = (widgets,)
    try:
        versions(repo, "0.2.6")
        changelogs(repo, "0.2.6")
        write(repo, widgets, '{"properties": {"v": {"const": 1}}, "required": ["v"]}\n')
        commit(repo)
        assert release_check.new_formats(repo, "v0.2.5") == {"widgets"}
        rc, text = run(repo, capsys)
        assert rc == 0, text
        assert f"new schemas since v0.2.5, a new format or the first schema of one, no reader changed (compatible with a patch): {widgets}" in text
        assert "grown by optional keys" not in text
    finally:
        release_check.SCHEMAS.clear()
        release_check.SCHEMAS.update(old)


def test_a_schema_named_nowhere_is_registered_by_its_file(repo, capsys):
    """A new format needs no line of SCHEMAS: its file is judged as one named there, new in a patch, then moving when
    it narrows or goes."""
    widgets = "packages/brain/src/brain/schemas/widgets.schema.json"
    assert "widgets" not in release_check.SCHEMAS and "widgets" not in release_check.registered(repo)
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6")
    write(repo, widgets, '{"properties": {"v": {"const": 1}}, "required": ["v"]}\n')
    write(repo, "packages/brain/src/brain/schemas/config.settings.json", "{}\n")   # no schema
    commit(repo)
    assert release_check.registered(repo)["widgets"] == release_check.registered(repo, "HEAD")["widgets"] == (widgets,)
    assert set(release_check.registered(repo)) == {*release_check.SCHEMAS, "widgets"}
    assert release_check.new_formats(repo, "v0.2.5") == {"widgets"}
    rc, text = run(repo, capsys)
    assert rc == 0, text
    assert f"no reader changed (compatible with a patch): {widgets}" in text
    git(repo, "tag", "v0.2.6")
    write(repo, widgets, '{"properties": {"v": {"const": 1}}, "required": ["v", "x"]}\n')
    commit(repo)
    assert release_check.new_formats(repo, "v0.2.6") == set()
    changed = release_check.changed_schemas(repo, "v0.2.6")
    assert release_check.moved_schemas(repo, "v0.2.6", changed) == ([widgets], [])
    git(repo, "rm", "-q", widgets)
    commit(repo)
    changed = release_check.changed_schemas(repo, "v0.2.6")
    assert release_check.moved_schemas(repo, "v0.2.6", changed) == ([widgets], [])


def test_a_first_schema_of_a_format_registered_without_one_is_a_patchs(repo, capsys):
    """permissions.yaml was registered with no schema file until wi-brain-permissions-schema: its first schema
    describes the format and changes no reader, so a patch may add it; once released, a change of it moves."""
    perms = "packages/brain/src/brain/schemas/permissions.schema.json"
    text = Path(release_check.__file__).read_text(encoding="utf-8")
    without = text.replace('"permissions": (f"{SRC}/schemas/permissions.schema.json",)', '"permissions": ()')
    assert without != text
    write(repo, release_check.REGISTRY, without)          # the tag's registry: permissions with no file
    commit(repo)
    git(repo, "tag", "-f", "v0.2.5")
    versions(repo, "0.2.6")
    changelogs(repo, "0.2.6")
    write(repo, release_check.REGISTRY, text)
    write(repo, perms, '{"properties": {"v": {"const": 1}}, "required": ["v"]}\n')
    commit(repo)
    assert release_check.new_formats(repo, "v0.2.5") == {"permissions"}
    rc, out = run(repo, capsys)
    assert rc == 0, out
    assert f"new schemas since v0.2.5, a new format or the first schema of one, no reader changed (compatible with a patch): {perms}" in out
    git(repo, "tag", "-f", "v0.2.6")
    write(repo, perms, '{"properties": {"v": {"const": 1}}, "required": ["v", "rules"]}\n')
    commit(repo)
    assert release_check.new_formats(repo, "v0.2.6") == set()
    assert release_check.moved_schemas(repo, "v0.2.6", [perms]) == ([perms], [])


def test_a_format_whose_files_are_renamed_moves(repo, capsys):
    """A format the tag registered keeps its name when its file moves: its new path is not a new format, so a
    narrowed schema under it is refused in a patch (it would let every existing config.json fail)."""
    renamed = "packages/brain/src/brain/schemas/config/config.schema.json"
    old = dict(release_check.SCHEMAS)
    release_check.SCHEMAS["config"] = (renamed,)
    try:
        versions(repo, "0.2.6")
        changelogs(repo, "0.2.6")
        git(repo, "rm", "-q", CONFIG_SCHEMA)
        write(repo, renamed, '{"properties": {"x": {}}, "required": ["x"]}\n')
        commit(repo)
        assert release_check.new_formats(repo, "v0.2.5") == set()
        assert release_check.moved_schemas(repo, "v0.2.5", [renamed]) == ([renamed], [])
        rc, text = run(repo, capsys)
        assert rc == 1 and renamed in text, text
    finally:
        release_check.SCHEMAS.clear()
        release_check.SCHEMAS.update(old)


def test_no_format_is_new_when_the_tags_registry_cannot_be_read(repo):
    widgets = "packages/brain/src/brain/schemas/widgets.schema.json"
    git(repo, "rm", "-q", release_check.REGISTRY)
    commit(repo)
    git(repo, "tag", "-f", "v0.2.5")
    assert release_check.formats_at(repo, "v0.2.5") is None
    old = dict(release_check.SCHEMAS)
    release_check.SCHEMAS["widgets"] = (widgets,)
    try:
        write(repo, widgets, '{"properties": {}}\n')
        assert release_check.new_formats(repo, "v0.2.5") == set()
        assert release_check.moved_schemas(repo, "v0.2.5", [widgets]) == ([widgets], [])
    finally:
        release_check.SCHEMAS.clear()
        release_check.SCHEMAS.update(old)


# After 1.0 (ROAD-5, the owner's answer of 2026-11-17, wi-brain-release-policy-after-1-0): an additive change is a
# minor, a change that breaks a brain is a major

AR_SCHEMA = "packages/brain/src/brain/schemas/ar.schema.json"
BOUNDARY = "packages/brain/src/brain/templates/generic/boundary.yaml"


def stable_repo(repo: Path) -> None:
    """The fixture moved on to a tag v1.0.0 (its brain frozen), with a node type, a record schema and a template that
    brain init writes once."""
    versions(repo, "1.0.0")
    changelogs(repo, "1.0.0")
    frozen(repo, "v1.0.0")
    write(repo, STORE_SCHEMA, "node_types: [WorkItem]\n")
    write(repo, AR_SCHEMA, '{"properties": {}}\n')
    write(repo, BOUNDARY, "local: [notes]\nprivate: [secrets]\n")
    commit(repo)
    git(repo, "tag", "v1.0.0")


def release(repo: Path, version: str, body: str = STANDARD_UPGRADE) -> None:
    versions(repo, version)
    changelogs(repo, version, body)


@pytest.mark.parametrize("tag, version, kind", [
    ("v1.0.0", "1.0.1", "patch"),
    ("v1.0.0", "1.1.0", "minor"),
    ("v1.2.3", "1.3.0", "minor"),
    ("v1.2.3", "2.0.0", "major"),
    ("v0.7.1", "1.0.0", "major"),
    ("v1.0.0", "1.0.0", ""),
    ("v1.1.0", "1.0.5", ""),
    ("v1.0.0", "1.1.0rc1", ""),
])
def test_bump_says_which_number_a_version_moves(tag, version, kind):
    assert release_check.bump(tag, version) == kind


@pytest.mark.parametrize("tag, judged", [("v1.0.0", True), ("v2.3.4", True), ("v0.7.1", False), ("main", False)])
def test_the_policy_after_1_0_judges_the_versions_of_a_tag_1_0_or_later(tag, judged):
    assert release_check.stable(tag) is judged


@pytest.mark.parametrize("version, passes", [("1.0.1", False), ("1.1.0", True)])
@pytest.mark.parametrize("what, path, text", [
    ("an optional key", CONFIG_SCHEMA, '{"properties": {"new": {"type": "number"}}}\n'),
    ("a node type", STORE_SCHEMA, "node_types: [WorkItem, Lesson]\n"),
    ("an optional record key", AR_SCHEMA, '{"properties": {"new": {}}}\n'),
    ("a template line", BOUNDARY, "local: [notes]\nprivate: [secrets]\nshared: [docs]\n"),
])
def test_after_1_0_an_additive_change_is_a_minor(repo, capsys, version, passes, what, path, text):
    """ROAD-5: a new node type, an optional key or a new format is a minor; before 1.0 an optional config key was a
    patch's (test_an_optional_config_key_is_compatible_with_a_patch) and an optional record key a minor's
    (test_an_optional_record_key_still_moves_the_format)."""
    stable_repo(repo)
    release(repo, version)
    write(repo, path, text)
    commit(repo)
    rc, out = run(repo, capsys)
    assert rc == (0 if passes else 1), out
    assert "judged by the policy after 1.0" in out
    assert "narrows" not in out
    if not passes:
        assert (f"1.0.1 is a patch of v1.0.0 and registered schemas grew since v1.0.0 ({path}): an additive change "
                f"(an optional key, a node type, a new format) is a minor version after 1.0") in out


@pytest.mark.parametrize("version, passes", [("1.0.1", False), ("1.1.0", False), ("2.0.0", True)])
@pytest.mark.parametrize("what, path, text, why", [
    ("a required key", CONFIG_SCHEMA, MOVED, "newly required"),
    ("a node type removed", STORE_SCHEMA, "node_types: []\n", "node_types: WorkItem removed"),
    ("a template line changed", BOUNDARY, "local: [notes]\nprivate: []\n", "1 line(s) removed or changed"),
    ("a schema removed", AR_SCHEMA, None, "removed or renamed since v1.0.0"),
])
def test_after_1_0_a_change_that_breaks_a_brain_is_a_major(repo, capsys, version, passes, what, path, text, why):
    stable_repo(repo)
    step = "4. **Edit config.json** by hand.\n\nNothing to run"
    release(repo, version, STANDARD_UPGRADE.replace("\nNothing to run", step))
    if text is None:
        (repo / path).unlink()
    else:
        write(repo, path, text)
    commit(repo)
    rc, out = run(repo, capsys)
    assert rc == (0 if passes else 1), out
    assert f"a registered schema that narrows since v1.0.0 (a major's): {path}: " in out and why in out
    if not passes:
        kind = release_check.bump("v1.0.0", version)
        assert f"{version} is a {kind} of v1.0.0 and registered schemas narrowed" in out
        assert "a change that breaks a brain is a major version after 1.0" in out
        assert "asks more than the standard steps" in out and "**Edit config.json**" in out


@pytest.mark.parametrize("version, passes", [("1.0.1", False), ("1.1.0", False), ("2.0.0", True)])
def test_after_1_0_an_upgrade_step_beyond_the_standard_ones_is_a_major(repo, capsys, version, passes):
    stable_repo(repo)
    release(repo, version, STANDARD_UPGRADE.replace("\nNothing to run", "4. **Run brain sync**.\n\nNothing to run"))
    write(repo, OTHER, "x = 2\n")
    commit(repo)
    rc, out = run(repo, capsys)
    assert rc == (0 if passes else 1), out
    if not passes:
        assert "a change an owner must act on breaks a brain until they do, a major version after 1.0" in out


def test_after_1_0_a_patch_of_fixes_alone_passes(repo, capsys):
    stable_repo(repo)
    release(repo, "1.0.1")
    write(repo, OTHER, "x = 2\n")
    commit(repo)
    rc, out = run(repo, capsys)
    assert rc == 0, out
    assert "a patch of v1.0.0, judged by the policy after 1.0" in out


def test_after_1_0_a_store_schema_errs_towards_a_major_without_pyyaml(repo, capsys, monkeypatch):
    """What cannot be compared narrows: the comparison errs towards a major after 1.0, as before 1.0 towards a
    minor."""
    stable_repo(repo)
    release(repo, "1.1.0")
    write(repo, STORE_SCHEMA, "node_types: [WorkItem, Lesson]\n")
    commit(repo)
    monkeypatch.setattr(release_check, "_yaml", lambda: False)
    rc, out = run(repo, capsys)
    assert rc == 1, out
    assert "cannot be compared without PyYAML (pip install pyyaml)" in out


def test_1_0_0_itself_is_judged_by_the_policy_before_1_0(repo, capsys):
    """1.0.0, cut from a 0.Y tag, moves the first number: it may hold anything, as any minor before 1.0."""
    release(repo, "1.0.0", STANDARD_UPGRADE.replace("\nNothing to run", "4. **Edit config.json**.\n\nNothing to run"))
    write(repo, CONFIG_SCHEMA, MOVED)
    commit(repo)
    rc, out = run(repo, capsys)
    assert rc == 0, out
    assert "judged by the policy after 1.0" not in out


def test_the_release_page_writes_the_policy_after_1_0():
    page = (ROOT / "docs" / "release.md").read_text(encoding="utf-8")
    after = " ".join(page.split("### After 1.0", 1)[1].split("\n### ", 1)[0].split("\n## ", 1)[0].split())
    for needed in ("ROAD-5", "`X.0.0`", "`X.Y.0`", "`X.Y.Z`", "node type", "optional key", "new format",
                   "brain schema diff", "errs towards a major", "PyYAML"):
        assert needed in after, needed


def test_after_1_0_a_comment_of_a_template_is_no_narrowing(repo):
    stable_repo(repo)
    write(repo, BOUNDARY, "# what stays local\nlocal: [notes]\nprivate: [secrets]\n")
    commit(repo)
    git(repo, "tag", "-f", "v1.0.0")
    write(repo, BOUNDARY, "# what never leaves this machine\nlocal: [notes]\n\nprivate: [secrets]\n")
    assert release_check.narrowings(repo, "v1.0.0", BOUNDARY) == []


def test_after_1_0_a_schema_renamed_with_its_registry_narrows(repo, capsys):
    """SCHEMAS follows the rename: the new path alone is diffed, as a file new to its format; git's rename detection
    tells it apart, and its readers that look up the old path break (a major's)."""
    renamed = "packages/brain/src/brain/schemas/record.schema.json"
    stable_repo(repo)
    release(repo, "1.1.0")
    (repo / AR_SCHEMA).rename(repo / renamed)
    commit(repo)
    assert release_check.renamed_from(repo, "v1.0.0", renamed) == AR_SCHEMA
    assert release_check.narrowings(repo, "v1.0.0", renamed) == [f"renamed from {AR_SCHEMA} since v1.0.0"]
    write(repo, OTHER, "y = 1\n")
    commit(repo)
    assert release_check.renamed_from(repo, "v1.0.0", OTHER) == ""


def test_the_preview_judges_a_grown_schema_a_minor_s_after_1_0(repo):
    """The preview judges by « After 1.0 » too (wi-brain-release-preview-after-1-0; test_release_preview_after_1_0.py):
    an optional config key, a patch's before 1.0, is a minor's reason, never said compatible with a patch."""
    stable_repo(repo)
    write(repo, CONFIG_SCHEMA, '{"properties": {"new": {"type": "number"}}}\n')
    commit(repo)
    preview = release_check.preview(repo, "v1.0.0")
    assert preview.kind == "minor" and preview.release() == "1.1.0"
    assert f"a registered schema that only adds since v1.0.0 (a minor's): {CONFIG_SCHEMA}" in preview.lines()
    assert not any("compatible with a patch" in line for line in preview.lines())

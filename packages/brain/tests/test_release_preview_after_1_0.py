"""The release preview and the release forecast after 1.0 (wi-brain-release-preview-after-1-0; docs/release.md,
« After 1.0 » and « The release preview »): from a tag 1.0.0 on, ``release_check.py --preview`` judges as release-check
judges a version PR (a schema that only adds a minor's, one that narrows or an Upgrade step beyond the standard ones a
major's), its JSON says ``kind`` ``major``, and brain.nextrelease reads it; before 1.0 both say what they said."""
from __future__ import annotations

import pytest
from brain import nextrelease
from test_release_check import (AR_SCHEMA, BOUNDARY, CONFIG_SCHEMA, MOVED, OTHER, STORE_SCHEMA, commit,
                                release_check, repo, stable_repo, write)  # noqa: F401
from test_release_forecast import ENGINE, FRAGMENTS, STEP, engine, main_branch, merge, preview_json  # noqa: F401
from test_release_preview import branch, preview

ADDS = [
    (CONFIG_SCHEMA, '{"properties": {"new": {"type": "number"}}}\n'),   # an optional key
    (STORE_SCHEMA, "node_types: [WorkItem, Lesson]\n"),                 # a node type
    (AR_SCHEMA, '{"properties": {"new": {}}}\n'),                       # an optional record key
    (BOUNDARY, "local: [notes]\nprivate: [secrets]\nshared: [docs]\n"),  # a template line added
]
NARROWS = [
    (CONFIG_SCHEMA, MOVED, "newly required"),
    (STORE_SCHEMA, "node_types: []\n", "node_types: WorkItem removed"),
    (BOUNDARY, "local: [notes]\nprivate: []\n", "1 line(s) removed or changed"),
    (AR_SCHEMA, None, "removed or renamed since v1.0.0"),
]


def change(repo, path, text) -> None:
    if text is None:
        (repo / path).unlink()
    else:
        write(repo, path, text)


@pytest.mark.parametrize("path, text", ADDS)
def test_after_1_0_a_schema_that_only_adds_makes_the_next_release_a_minor(repo, capsys, tmp_path, path, text):
    stable_repo(repo)
    branch(repo)
    change(repo, path, text)
    commit(repo)
    rc, out, summary = preview(repo, capsys, tmp_path)
    assert rc == 0, out
    assert "a minor, 1.1.0, not the patch 1.0.1, because of this PR" in out
    assert "judged by the policy after 1.0" in out
    assert f"a registered schema that only adds since v1.0.0 (a minor's): {path} (this PR)" in out
    assert "narrows" not in out and "compatible with a patch" not in out
    assert summary.startswith("### Release preview: Minor\n") and "« After 1.0 »" in summary
    data = preview_json(repo, capsys)
    assert (data["kind"], data["release"], data["major"]) == ("minor", "1.1.0", "2.0.0")
    assert data["reasons"] == [{"kind": "schema", "path": path, "first": data["reasons"][0]["first"], "narrows": []}]


@pytest.mark.parametrize("path, text, why", NARROWS)
def test_after_1_0_a_schema_that_narrows_makes_the_next_release_a_major(repo, capsys, tmp_path, path, text, why):
    stable_repo(repo)
    branch(repo)
    change(repo, path, text)
    commit(repo)
    rc, out, summary = preview(repo, capsys, tmp_path)
    assert rc == 0, out
    assert "a major, 2.0.0, not the patch 1.0.1 nor the minor 1.1.0, because of this PR" in out
    assert f"a registered schema that narrows since v1.0.0 (a major's): {path} (this PR): " in out and why in out
    assert summary.startswith("### Release preview: Major\n")
    data = preview_json(repo, capsys)
    assert (data["kind"], data["release"]) == ("major", "2.0.0")
    assert data["reasons"][0]["narrows"] and any(why in n for n in data["reasons"][0]["narrows"])


def test_after_1_0_an_upgrade_step_beyond_the_standard_ones_makes_a_major(repo, capsys, tmp_path):
    stable_repo(repo)
    branch(repo)
    write(repo, f"{FRAGMENTS}/wi-y.md", STEP)
    rc, out, _ = preview(repo, capsys, tmp_path)   # not committed: the preview runs before a commit too
    assert rc == 0
    assert "a major, 2.0.0, not the patch 1.0.1 nor the minor 1.1.0, because of this PR" in out, out
    assert f"an Upgrade step beyond the standard ones (a major's): {FRAGMENTS}/wi-y.md: **Move the store**" in out


def test_after_1_0_fixes_alone_make_a_patch(repo, capsys, tmp_path):
    stable_repo(repo)
    branch(repo)
    write(repo, OTHER, "x = 2\n")
    commit(repo)
    rc, out, summary = preview(repo, capsys, tmp_path)
    assert rc == 0
    assert ("a patch, 1.0.1: nothing pending changes a registered schema or asks an Upgrade step beyond the "
            "standard ones") in out
    assert "no registered schema changed since v1.0.0" in out and summary.startswith("### Release preview: Patch\n")
    data = preview_json(repo, capsys)
    assert data["kind"] == "patch" and data["reasons"] == [] and data["tipped_by"] is None


def test_after_1_0_this_pr_counts_only_the_reasons_of_a_major(repo, capsys, tmp_path):
    """A minor's reason already on main, a major's in this PR: the major is this PR's alone."""
    stable_repo(repo)
    write(repo, STORE_SCHEMA, "node_types: [WorkItem, Lesson]\n")
    commit(repo)
    branch(repo)
    write(repo, CONFIG_SCHEMA, MOVED)
    commit(repo)
    rc, out, _ = preview(repo, capsys, tmp_path)
    assert "a major, 2.0.0, not the patch 1.0.1 nor the minor 1.1.0, because of this PR" in out, out
    assert f"(a minor's): {STORE_SCHEMA}\n" in out   # said, not this PR's


def test_after_1_0_the_pr_that_tipped_it_is_the_one_that_narrowed_not_the_one_that_added(repo, capsys):
    stable_repo(repo)
    merge(repo, "grow", 7, CONFIG_SCHEMA, '{"properties": {"new": {}}}\n')
    data = preview_json(repo, capsys, "--ref", main_branch(repo))
    assert data["kind"] == "minor" and data["tipped_by"]["pr"] == 7, data
    assert any(line == "first tipped to a minor by " + data["tipped_by"]["sha"] + " " + data["tipped_by"]["subject"]
               for line in data["lines"])
    merge(repo, "node", 8, STORE_SCHEMA, "node_types: [WorkItem, Lesson]\n")
    merge(repo, "narrow", 9, CONFIG_SCHEMA, MOVED)
    data = preview_json(repo, capsys, "--ref", main_branch(repo))
    assert data["kind"] == "major" and data["tipped_by"]["pr"] == 9, data
    config = next(r for r in data["reasons"] if r["path"] == CONFIG_SCHEMA)
    assert config["first"]["pr"] == 9 and config["narrows"]   # the narrowing, not the first commit that touched it
    assert next(r for r in data["reasons"] if r["path"] == STORE_SCHEMA)["first"]["pr"] == 8


def test_before_1_0_the_preview_s_json_keeps_its_keys(repo, capsys):
    """No key major and no narrows before 1.0: the shape an engine of 0.8.0 reads, and 1.0.0 is the owner's to cut."""
    write(repo, CONFIG_SCHEMA, MOVED)
    commit(repo)
    data = preview_json(repo, capsys)
    assert list(data) == ["tag", "ref", "sha", "kind", "release", "patch", "minor", "verdict", "version_pr",
                          "reasons", "tipped_by", "lines"]
    assert data["kind"] == "minor" and list(data["reasons"][0]) == ["kind", "path", "first"]
    assert not any("after 1.0" in line for line in data["lines"])


# brain.nextrelease after 1.0


MAJOR = {"kind": "major", "patch": "1.0.1", "minor": "1.1.0", "major": "2.0.0", "ref": "origin/main", "sha": "abc1234",
         "tipped_by": {"sha": "def5678", "subject": "Merge pull request #9 from a/b", "pr": 9},
         "reasons": [{"kind": "schema", "path": "a.json", "narrows": []},
                     {"kind": "schema", "path": "n.json", "narrows": ["x removed", "y newly required"]},
                     {"kind": "upgrade", "path": "f.md", "step": "**Move**"}]}


def test_the_forecast_of_a_major_names_the_rename_the_pr_and_each_reason_s_number():
    assert nextrelease.well_formed(MAJOR)
    out = nextrelease.lines(MAJOR, "1.0.1")
    assert out[0] == ("release forecast: wave 1.0.1 ships as a major, 2.0.0, not the patch 1.0.1 it is named for: "
                      "rename it before the version PR (release_check --preview of origin/main at abc1234)")
    assert out[1] == "  first tipped by def5678 (PR #9): Merge pull request #9 from a/b"
    assert out[2:] == ["  a registered schema only adds (a minor's): a.json",
                       "  a registered schema narrows (a major's): n.json: x removed, y newly required",
                       "  an Upgrade step beyond the standard ones: f.md: **Move**"]
    assert "not the minor 1.1.0 it is named for" in nextrelease.lines(MAJOR, "1.1.0")[0]
    assert nextrelease.lines(MAJOR, "2.0.0")[0].startswith("release forecast: wave 2.0.0 ships as a major, 2.0.0, "
                                                           "as planned")
    assert nextrelease.lines(MAJOR, "1.0.2") == [] and nextrelease.lines(MAJOR, "3.0.0") == []


def test_a_wave_planned_as_the_major_hears_that_nothing_breaks_yet():
    minor = MAJOR | {"kind": "minor", "reasons": MAJOR["reasons"][:1]}
    assert nextrelease.lines(minor, "2.0.0") == [
        "release forecast: nothing pending makes a major yet, the next release is the minor 1.1.0; wave 2.0.0 is "
        "planned as the major (release_check --preview of origin/main at abc1234)"]
    patch = MAJOR | {"kind": "patch", "reasons": [], "tipped_by": None}
    assert "makes a major yet, the next release is the patch 1.0.1" in nextrelease.lines(patch, "2.0.0")[0]
    assert nextrelease.lines(minor, "1.1.0")[0].endswith("as planned (release_check --preview of origin/main at "
                                                         "abc1234)")


def test_before_1_0_a_wave_named_1_0_0_gets_no_forecast():
    """A preview before 1.0 names no major: the wave of 1.0.0 is the owner's cut, not the forecast's."""
    before = {k: v for k, v in MAJOR.items() if k != "major"} | {"kind": "minor", "patch": "0.8.1", "minor": "0.9.0",
                                                                 "reasons": [{"kind": "schema", "path": "s.json"}]}
    assert nextrelease.well_formed(before)
    assert nextrelease.lines(before, "1.0.0") == []
    assert nextrelease.lines(before, "0.8.1")[2] == "  a registered schema moved: s.json"


@pytest.mark.parametrize("broken", [
    {"major": ""}, {"major": None},                                         # a major with no version
    {"reasons": [{"kind": "schema", "path": "n.json", "narrows": "x"}]},     # narrows not a list
    {"kind": "epoch"},
])
def test_a_major_with_a_drifted_shape_is_not_well_formed(broken):
    assert not nextrelease.well_formed(MAJOR | broken)
    assert not nextrelease.well_formed({k: v for k, v in MAJOR.items() if k != "major"})   # kind major, no key major


def test_the_forecast_runs_a_preview_after_1_0_end_to_end(engine):
    """The engine checkout tagged 1.0.0 and a PR that narrows merged: brain next and brain wave check hear a major."""
    stable_repo(engine)
    merge(engine, "narrow", 9, CONFIG_SCHEMA, MOVED)
    fc = nextrelease.forecast([engine], ref=main_branch(engine), engine=ENGINE)
    assert "error" not in fc, fc
    assert (fc["kind"], fc["major"], fc["tipped_by"]["pr"]) == ("major", "2.0.0", 9)
    out = nextrelease.lines(fc, "1.1.0")
    assert out[0].startswith("release forecast: wave 1.1.0 ships as a major, 2.0.0, not the minor 1.1.0")
    assert any(line.startswith(f"  a registered schema narrows (a major's): {CONFIG_SCHEMA}: ") for line in out)

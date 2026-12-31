"""A dependency on an engine change is met only once it is released and pinned (brain.releasedeps,
wi-brain-dependency-ready-alert). Invented repos: the engine is acme/motor."""

import json
import os
import shutil
from pathlib import Path

import pytest

from brain import closemerged, config, engineclone, releasedeps

needs_git = pytest.mark.skipif(not shutil.which("git"), reason="git missing")


def done(pr="", day="2026-11-03", **props):
    return {"id": "wi-dep", "type": "WorkItem", "status": "done", "props": {"pr": pr, "done": day, **props}}


def item(**props):
    return {"id": "wi-x", "type": "WorkItem", "status": "todo", "props": props}


GATE = releasedeps.Gate("read", "v0.2.0", "motor", frozenset({"acme/motor", "motor"}), frozenset({4, 5}), 3,
                        arrived={3: "2026-11-09", 2: "2026-11-01"})


@pytest.mark.parametrize(("text", "found"), [
    ("motor #4", [("motor", 4)]), ("ACME/Motor #4, #5", [("acme/motor", 4), ("acme/motor", 5)]),
    ("shop #2 and motor #4", [("shop", 2), ("motor", 4)]), ("motor #1 and #2", [("motor", 1), ("motor", 2)]),
    ("https://github.com/acme/motor/pull/7", [("acme/motor", 7)]), ("#12", [("", 12)]), ("", []), (None, []),
    (["motor #4"], [("motor", 4)])])
def test_the_pull_requests_a_prop_names(text, found):
    assert releasedeps.refs(text) == found


def test_a_merge_the_pinned_release_lacks_holds_what_waits_on_it():
    assert GATE.holds(done("motor #4"), item()) == "motor #4"
    assert GATE.holds(done("motor #2, #5"), item()) == "motor #5"   # the last one is what it waits for
    assert GATE.holds(done("motor #9"), item()) == "motor #9"       # above all the tag holds: a clone not fetched
    assert GATE.holds(done("motor #3"), item()) == ""               # released
    assert GATE.holds(done("shop #4"), item()) == "" and GATE.holds(done("#4"), item()) == ""   # another repo's
    assert GATE.holds(done("", "2026-11-03"), item()) == "" and GATE.holds({}, item()) == ""
    assert GATE.holds({**done("motor #4"), "status": "todo"}, item()) == ""   # not done: unmet on its own


@pytest.mark.parametrize(("props", "free"), [
    ({"repo": "motor"}, True), ({"repo": "acme/motor"}, True), ({"repo": "motor, shop"}, False),
    ({"repo": "shop", "where": "engine"}, False), ({"where": "engine (acme/motor)"}, True), ({"where": "motor"}, True),
    ({"where": "acme/motor src/wheel.py"}, True), ({"where": "motor, the wheel"}, True),
    ({"where": "the motor"}, False), ({"where": "motorway"}, False), ({"where": "engineering notes"}, False), ({"where": "shop"}, False), ({}, False)])
def test_an_engine_item_builds_on_the_merge_and_any_other_waits_for_the_release(props, free):
    assert (GATE.holds(done("motor #4"), item(**props)) == "") is free


def test_the_day_a_dependency_was_met_is_the_pin_s_when_it_came_later():
    assert GATE.met_on(done("motor #3"), item()) == "2026-11-09"
    assert GATE.met_on(done("motor #2"), item()) == "2026-11-03"          # pinned before it was closed
    assert GATE.met_on(done("motor #3"), item(repo="motor")) == "2026-11-03"
    assert GATE.met_on(done("motor #3", "2026-11-03 released"), item(repo="motor")) == "2026-11-03"
    assert GATE.met_on(done("motor #3", ""), item()) == ""                # no day: passed over
    assert releasedeps.day_of({"props": {"reached": "2026-11-05"}}) == "2026-11-05"


def test_a_gate_that_is_off_or_unreadable_holds_nothing():
    for gate in (releasedeps.Gate(), releasedeps.Gate("unreadable", "v1", "motor", GATE.names, error="git failed")):
        assert gate.holds(done("motor #4"), item()) == "" and gate.met_on(done("motor #4"), item()) == "2026-11-03"
    assert releasedeps.Gate().lines() == [] and "git failed" in gate.lines()[0]


def test_a_merge_the_clone_names_nowhere_is_judged_by_the_tag_s_day():
    gate = releasedeps.Gate("read", "v0.2.0", "motor", GATE.names, frozenset(), 9, known=frozenset({8}), cut="2026-11-03")
    assert gate.holds(done("motor #7", "2026-11-04"), item()) == "motor #7"   # closed after the tag: a clone not fetched
    assert gate.holds(done("motor #7", "2026-11-03"), item()) == ""           # merged into another branch, long ago
    assert gate.holds(done("motor #7", ""), item()) == "" and gate.holds(done("motor #8", "2026-11-04"), item()) == ""


@pytest.fixture
def engine(tmp_path, monkeypatch, make_repo):
    """A brain (a git repo) that pinned v0.1.0 then v0.2.0 of its engine, whose main went on by one squash."""
    motor = make_repo("motor", {"a": "1\n"})
    tag = lambda name: releasedeps_git(motor, "tag", name)   # noqa: E731
    make_repo.commit(motor, {"a": "2\n"}, "2026-11-01T12:00:00Z", "Merge pull request #2 from acme/two\n\nTwo")
    tag("v0.1.0")
    make_repo.commit(motor, {"a": "3\n"}, "2026-11-03T12:00:00Z", "Three (#3)")
    tag("v0.2.0")
    make_repo.commit(motor, {"a": "4\n"}, "2026-11-04T12:00:00Z", "Four (#4)")
    make_repo.commit(motor, {"a": "5\n"}, "2026-11-04T12:00:00Z", "no pull request, see #9")

    def conf(pin, **engine):
        data = {"v": 1, "engine": {"repo": "acme/motor", "pin": pin, "clone": str(motor), **engine}}
        return json.dumps(data, indent=2) + "\n"
    brain = make_repo("brain", {config.FILE: conf("v0.1.0")}, "2026-11-02T12:00:00Z")
    make_repo.commit(brain, {config.FILE: conf("v0.2.0")}, "2026-11-09T12:00:00Z", "pin")
    monkeypatch.setenv("BRAIN_CONFIG", str(brain / config.FILE))
    return brain, motor, conf


def releasedeps_git(repo, *args):
    from brain import closemerged
    return closemerged._git(repo, *args)


@needs_git
def test_the_gate_is_read_from_git_and_the_pin(engine):
    brain, motor, _ = engine
    gate = releasedeps.read(brain)
    assert (gate.state, gate.pin, gate.name, sorted(gate.pending), gate.top) == ("read", "v0.2.0", "motor", [4], 3)
    assert gate.arrived == {3: "2026-11-09"}   # the pin's day, not the tag's
    assert (sorted(gate.known), gate.cut) == ([2, 3], "2026-11-03")
    assert gate.holds(done("motor #4"), item()) == "motor #4" and not gate.holds(done("motor #3"), item())
    assert gate.as_dict() == {"state": "read", "pin": "v0.2.0", "repo": "motor", "pending": [4], "error": ""}


@needs_git
def test_a_config_outside_git_takes_the_tag_s_day(engine, tmp_path, monkeypatch):
    _, _, conf = engine
    loose = tmp_path / "loose" / config.FILE
    loose.parent.mkdir()
    loose.write_text(conf("v0.2.0"), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(loose))
    gate = releasedeps.read(loose.parent)
    assert gate.state == "read" and sorted(gate.pending) == [4] and gate.arrived == {}   # no pin before it to count from


@needs_git
def test_what_cannot_be_read_holds_nothing_and_says_why(engine, monkeypatch):
    brain, motor, conf = engine

    def said(text):
        (brain / config.FILE).write_text(text, encoding="utf-8")
        return releasedeps.read(brain)
    gate = said(conf("v9.9.9"))   # a tag the clone does not hold
    assert gate.state == "unreadable" and gate.error and gate.lines() and not gate.holds(done("motor #4"), item())
    assert said(conf("")).state == "off" and said("{}").state == "off"
    assert said('{"v": 1, "engine": "motor"}').state == "off"
    monkeypatch.setattr(engineclone, "find", lambda *a: (None, ""))
    gate = said(conf("v0.2.0"))
    assert gate.state == "off" and "no clone of acme/motor" in gate.error and "not checked" in gate.lines()[0]


@needs_git
def test_a_pin_git_would_read_as_an_option_never_reaches_it(engine, make_repo, tmp_path):
    """A pin that looks like an option, now or in the file's history, is not passed to git: the gate says so instead."""
    brain, _, conf = engine
    asked = tmp_path / "asked"
    (brain / config.FILE).write_text(conf(f"--output={asked.as_posix()}"), encoding="utf-8")
    gate = releasedeps.read(brain)
    assert gate.state == "unreadable" and "not a tag" in gate.error and "not checked" in gate.lines()[0]
    assert not gate.holds(done("motor #4"), item())
    make_repo.commit(brain, {config.FILE: conf(f"--output={asked.as_posix()}")}, "2026-11-10T12:00:00Z", "a bad pin")
    make_repo.commit(brain, {config.FILE: conf("v0.2.0")}, "2026-11-11T12:00:00Z", "the pin back")
    assert releasedeps.read(brain).state == "read"
    assert not list(tmp_path.glob("asked*"))   # neither the pin's option nor the history's took effect
    with pytest.raises(closemerged.CloseError, match="is not a tag"):   # each read by itself, whatever ran before it
        releasedeps._numbers(engine[1], "-x")
    assert releasedeps._arrived(engine[1], None, "-x") == {}


@needs_git
def test_a_registry_that_cannot_be_read_leaves_the_gate_unreadable(engine, monkeypatch):
    def broken(*_):
        raise ValueError("bad registry")
    monkeypatch.setattr(engineclone, "find", broken)
    gate = releasedeps.read(engine[0])
    assert gate.state == "unreadable" and "bad registry" in gate.error


@needs_git
def test_a_project_on_two_drives_never_makes_an_unreleased_change_count_as_met(engine, tmp_path, monkeypatch):
    """The engine's clone is found by the registry, after a project whose production checkout is on another drive than
    its root (os.path.relpath raises): the gate is read, and what the pinned tag lacks still holds."""
    brain, motor, conf = engine
    releasedeps_git(motor, "remote", "add", "origin", "https://github.com/acme/motor.git")
    (brain / config.FILE).write_text(conf("v0.2.0", clone=""), encoding="utf-8")
    reg = brain / "projects.yaml"
    reg.write_text(f"lab: {{root: ., production: ../far}}\ntools: {{root: '{motor.as_posix()}'}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    relpath = os.path.relpath

    def drives(path, *start):
        if Path(path).name == "far":
            raise ValueError("path is on mount 'D:', start on mount 'C:'")
        return relpath(path, *start)
    monkeypatch.setattr(os.path, "relpath", drives)
    gate = releasedeps.read(brain)
    assert (gate.state, gate.error) == ("read", "")
    assert gate.holds(done("motor #4"), item()) == "motor #4" and not gate.holds(done("motor #3"), item())

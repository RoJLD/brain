"""lifecycle.report/v1, the report of a brick's lifecycle verb (wi-brain-lifecycle-report-format; docs/lifecycle.md): its
keys, its verdict computed from its steps, a step that did not run told from a pass and from a failure, an unknown key
ignored, a higher v refused by name."""

import json
import re
from pathlib import Path

import pytest

from brain import contracts, lifecycle, schema

FIXTURES = Path(__file__).parent / "fixtures" / "formats" / "lifecycle-report" / "v1"
DOC = Path(__file__).resolve().parents[1] / "docs" / "lifecycle.md"
# The contract: what a reader finds in every document. Removing or renaming one is a new v.
KEYS = {"v", "brick", "verb", "mode", "machine", "ring", "from", "to", "desired", "ok", "partial", "refused", "steps",
        "rolled_back", "started", "finished"}
STEP_KEYS = {"name", "ok", "rc", "why", "log"}
AT = {"started": "2026-12-16T09:00:00Z", "finished": "2026-12-16T09:00:07Z"}


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _closed(s, where="report") -> list[str]:
    """The places of a schema that refuse an unknown key."""
    out = [where] if isinstance(s, dict) and s.get("additionalProperties") is False else []
    if isinstance(s, dict):
        for k, v in s.items():
            out += _closed(v, f"{where}.{k}")
    return out


def _report(*steps, verb="verify", **kw):
    return lifecycle.report("garden", verb, steps=list(steps), **{**AT, **kw})


def test_the_schema_declares_the_contract():
    s = schema.load("lifecycle-report")
    assert schema.known_v("lifecycle-report") == lifecycle.V == 1 and lifecycle.FORMAT == "lifecycle.report/v1"
    assert set(s["required"]) == set(s["properties"]) == KEYS
    step = s["$defs"]["step"]
    assert set(step["required"]) == set(step["properties"]) == STEP_KEYS
    assert s["properties"]["verb"]["enum"] == list(lifecycle.VERBS)
    assert _closed(s) == []   # an unknown key is allowed at every level
    entry = contracts.by_id()["lifecycle-report"]
    assert entry.version() == 1 and entry.schema == "schemas/lifecycle-report.schema.json"


@pytest.mark.parametrize("name", ["older.json", "newer.json"])
def test_the_fixtures_are_read_and_kept_as_they_are(name):
    doc = _load(name)
    assert schema.validate("lifecycle-report", doc, schema.STRICT) == ([], [])
    assert lifecycle.read(doc) == doc   # a newer writer's keys included


def test_a_key_a_newer_writer_added_changes_no_verdict():
    doc = _load("newer.json")
    known = {k: v for k, v in doc.items() if k in KEYS}
    assert set(doc) - KEYS == {"available", "host"}
    assert lifecycle.exit_code(lifecycle.read(doc)) == lifecycle.exit_code(known) == lifecycle.FAILED


def test_a_higher_v_is_refused_by_name_and_nothing_else_of_it_is_judged():
    with pytest.raises(lifecycle.ReportError) as err:
        lifecycle.read({"v": 2, "brick": 7})
    assert str(err.value) == ("lifecycle.report: lifecycle.report/v2 is newer than this engine, which reads "
                              "lifecycle.report/v1: brain update")


@pytest.mark.parametrize("data", [None, [], "x", {}, {"v": "1"}, {"v": True}, {"v": 0}])
def test_what_is_no_report_is_refused(data):
    with pytest.raises(lifecycle.ReportError):
        lifecycle.read(data)


def test_the_verdict_comes_from_the_steps():
    passed, failed = lifecycle.step("a", True, rc=0), lifecycle.step("b", False, rc=1, why="exit 1")
    left = lifecycle.step("c", None, why="--no-c")
    got = {name: (r["ok"], r["partial"], lifecycle.exit_code(r)) for name, r in {
        "whole": _report(passed), "in part": _report(passed, left), "failed": _report(passed, failed, left),
        "nothing to do": _report()}.items()}
    assert got == {"whole": (True, False, 0), "in part": (True, True, 0), "failed": (False, False, 1),
                   "nothing to do": (True, False, 0)}


def test_a_plan_is_not_partial_though_none_of_its_steps_ran():
    rep = _report(lifecycle.step("build", None, why="builds 2.4.0"), verb="update", mode="plan", from_="2.3.0",
                  to="2.4.0")
    assert (rep["ok"], rep["partial"], rep["mode"]) == (True, False, "plan")


def test_a_refusal_is_told_from_a_failure():
    rep = _report(verb="update", mode="apply", refused="a minor version without the owner's go")
    assert (rep["ok"], rep["partial"], lifecycle.exit_code(rep)) == (False, False, lifecycle.REFUSED)


@pytest.mark.parametrize("change", [
    {"verb": "verify", "mode": "apply"},                   # it changes nothing: no mode
    {"verb": "update", "mode": None},                      # plan or apply, always said
    {"verb": "repair"},                                    # a new verb is a new v
    {"ok": False, "partial": True},
    {"ok": True, "refused": "a gate"},
    {"ok": True, "rolled_back": True},
    {"steps": [{"name": "tests", "ok": None, "rc": None, "why": "", "log": None}]},   # skipped without its reason
    {"steps": [{"name": "tests", "ok": True}]},
    {"started": "this morning"},
])
def test_a_document_that_contradicts_itself_is_refused(change):
    with pytest.raises(lifecycle.ReportError):
        lifecycle.read({**_load("older.json"), **change})


def test_the_page_s_example_is_a_report_and_its_tables_name_every_verb_and_key():
    text = DOC.read_text(encoding="utf-8")
    doc = json.loads(re.search(r"```json\n(.*?)```", text, re.S).group(1))
    assert lifecycle.read(doc)["partial"] is True
    assert all(f"| `{verb}` |" in text for verb in lifecycle.VERBS)
    assert all(re.search(rf"^\|[^|]*`{key}(\[\])?`", text, re.M) for key in KEYS)

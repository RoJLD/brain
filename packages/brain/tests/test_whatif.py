"""The what-if of ``brain forecast`` and of the cockpit's Milestones tab (brain.whatif): the same futures twice."""

import copy

import pytest

from brain import cli, cockpit, whatif
from test_forecast import model


def _model(**kw):
    m = model(n=6, **kw)
    for k, i in enumerate(m["items"]):
        i["milestone"] = "ms-a" if k < 3 else "ms-b"
    m["milestones"] = [{"id": f"ms-{x}", "title": x.upper(), "members": [i["id"] for i in m["items"] if i["milestone"] == f"ms-{x}"],
                        "done": 0, "durations": []} for x in "ab"]
    m["capacity"]["days"] = [{"day": "2026-11-02", "hours": 1.0, "lanes": 1}]
    return m


@pytest.mark.parametrize("text,got", [
    ("wi-x=p0", ("priority", "wi-x", "P0")), ("wi-x * 0.5", ("hours", "wi-x", "0.5")), ("capacity*2", ("capacity", "capacity", "2")),
    ("lanes + 1", ("lanes", "lanes", "+1")), ("drop ms-a", ("drop", "ms-a", ""))])
def test_a_change_is_read(text, got):
    assert whatif.parse(text) == got


@pytest.mark.parametrize("text", ["wi-x=P7", "wi-x*99", "capacity*0", "drop", "rm -rf x", "wi-x"])
def test_anything_else_is_refused_with_the_grammar(text):
    with pytest.raises(whatif.ChangeError):
        whatif.parse(text)


def test_the_changes_leave_the_model_as_it_was():
    m = _model()
    before = copy.deepcopy(m)
    out = whatif.changed(m, ["0=P0", "wi-1*2", "drop ms-b", "capacity*2", "lanes+1"])
    assert m == before
    assert out["items"][0]["priority"] == "P0" and out["items"][1]["hours"]["median"] == 3.0
    assert [i["id"] for i in out["items"]] == ["wi-0", "wi-1", "wi-2"] and out["capacity"]["days"][0] == {
        "day": "2026-11-02", "hours": 4.0, "lanes": 2}
    with pytest.raises(whatif.ChangeError, match="no open item"):
        whatif.changed(m, ["wi-nope=P0"])


def test_the_same_futures_are_run_twice():
    m = _model()
    same = whatif.compare(m, ["wi-0=P1"], runs=60)          # its own priority: nothing moves, to the last draw
    assert {r["d50"] for r in same["milestones"]} == {0.0} and same["backlog"]["d80"] == 0
    more = whatif.compare(m, ["capacity*3"], runs=60)
    assert all(r["d50"] < 0 for r in more["milestones"]) and more["backlog"]["d50"] < 0
    gone = {r["id"]: r for r in whatif.compare(m, ["drop ms-b"], runs=60)["milestones"]}
    assert gone["ms-b"]["why"] == "nothing left open in it" and gone["ms-b"]["d50"] < 0
    assert gone["ms-a"]["d50"] <= 0
    assert whatif.compare(m, ["capacity*3"], runs=60) == more
    assert "sooner" in "\n".join(whatif.lines(more)) and whatif.delta(None) == "-" and whatif.delta(2) == "2 d later"


def test_a_saved_scenario_is_found_by_its_name(brain_home):
    cockpit.save_state({"settings": {"scenarios": {"demo": {"fast": ["capacity*2"], "bad": ["rm x"]}}}})
    saved = cockpit.load_state()["settings"]["scenarios"]
    assert whatif.scenario(saved, "demo", "fast") == ["capacity*2"]
    with pytest.raises(whatif.ChangeError, match="no scenario"):
        whatif.scenario(saved, "demo", "slow")


def test_the_command_compares_and_refuses(tmp_path, monkeypatch, store, capsys):
    from test_cockpit import _cockpit
    _cockpit(tmp_path, monkeypatch, store)
    assert cli.main(["--project", "demo", "forecast", "--what-if", "capacity*2", "--runs", "40"]) == 0
    assert "the same draws" in capsys.readouterr().out
    assert cli.main(["--project", "demo", "forecast", "--what-if", "nonsense"]) != 0
    assert "one of ITEM=P0" in capsys.readouterr().err

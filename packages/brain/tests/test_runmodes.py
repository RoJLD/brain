"""Run modes as settings (wi-brain-run-modes-settings): config.json run_modes, brain.runmodes and its readers."""

import json
from datetime import datetime, timezone

import pytest
from brain import brief, cli, config, nightqueue, quota, runmodes

AUTO = {"description": "the day's coordinators and lots", "sessions": 6, "quota_stop": 70, "handover_at": 0.6,
        "merge": {"someone/engine": {"conditions": ["review_no_high", "ci_green_at_head", "public_check",
                                                    "no_one_way_door"], "adr": "adr-2026-01-01-standing"},
                  "someone/records": {"conditions": ["diff_read", "records_check", "clean", "at_head_read",
                                                     "a_newer_condition"],
                                      "hold": ["config.json", "plugins/**"]}}}


def _cfg(tmp_path, monkeypatch, data: dict) -> config.Config:
    f = tmp_path / config.FILE
    f.write_text(json.dumps({"v": 1, "identity": {"owner": "Ada"}, **data}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(f))
    return config.load()


def test_no_run_modes_gives_todays_constants(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch, {})   # a config.json written before run_modes existed
    auto = runmodes.mode(cfg)
    assert runmodes.current(cfg) == "auto" and auto["current"]
    assert auto["quota_stop"] == runmodes.QUOTA_STOP == quota.WARN == 85.0
    assert auto["handover_at"] == 0.8 and auto["merge"] == {}
    assert auto["sessions"] == 8 and auto["sources"]["sessions"] == "usage.guard.sessions"   # the guard's default
    night = runmodes.mode(cfg, "night")
    assert night["handover_at"] == runmodes.NIGHT_HANDOVER_AT == nightqueue.DEFAULTS["restart_at"]
    assert night["quota_stop"] == nightqueue.DEFAULTS["quota_stop"]
    assert config.check_config(cfg) == []


def test_a_mode_resolves_each_value_and_says_where_from(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch, {"usage": {"guard": {"sessions": 10}}, "night": {"quota_stop": 80,
                                                                                        "restart_at": 0.5},
                                       "run_modes": {"current": "objective", "auto": AUTO,
                                                     "objective": {"quota_stop": 60}}})
    assert runmodes.current(cfg) == "objective" and runmodes.quota_stop(cfg) == 60.0
    assert runmodes.handover_at(cfg) == 0.8   # objective sets none: the default
    auto = runmodes.mode(cfg, "auto")
    assert (auto["sessions"], auto["quota_stop"], auto["handover_at"]) == (6, 70.0, 0.6)
    assert auto["sources"] == {"sessions": "run_modes.auto.sessions", "quota_stop": "run_modes.auto.quota_stop",
                               "handover_at": "run_modes.auto.handover_at", "merge": "run_modes.auto.merge"}
    assert auto["merge"]["someone/records"]["hold"] == ["config.json", "plugins/**"]
    assert auto["merge"]["someone/engine"]["adr"] == "adr-2026-01-01-standing"
    assert runmodes.unknown_conditions(auto) == ["a_newer_condition"]
    night = runmodes.mode(cfg, "night")   # night sets nothing in run_modes: the night queue's keys
    assert (night["quota_stop"], night["handover_at"]) == (80.0, 0.5)
    assert night["sources"]["quota_stop"] == "night.quota_stop"
    with pytest.raises(ValueError, match="one of auto, night, objective"):
        runmodes.mode(cfg, "weekend")


def test_a_mode_lowers_the_guards_session_cap_never_raises_it(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch, {"usage": {"guard": {"sessions": 4}},
                                       "run_modes": {"auto": {"sessions": 9}, "night": {"sessions": 2}}})
    assert runmodes.mode(cfg, "auto")["sessions"] == 4   # read at the guard's cap
    assert runmodes.mode(cfg, "night")["sessions"] == 2
    errors = config.check_config(cfg)
    assert errors == ["config.json: run_modes.auto.sessions 9 is above usage.guard.sessions 4: a mode lowers the "
                      "guard's cap, never raises it"]


def test_the_schema_refuses_what_it_can_say(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch, {"run_modes": {"current": "weekend", "auto": {
        "quota_stop": 120, "handover_at": 0.99, "colour": "blue",
        "merge": {"not a repo": {"conditions": ["Bad Id"]}}}}})
    errors = "\n".join(config.check_config(cfg))
    for part in ("run_modes.current", "run_modes.auto.quota_stop", "run_modes.auto.handover_at",
                 "unexpected field 'colour'", "run_modes.auto.merge 'not a repo': a repo is OWNER/NAME",
                 "conditions[0]"):
        assert part in errors, part
    auto = runmodes.mode(cfg, "auto")   # what is out of bounds reads as its fallback, never raises
    assert (auto["quota_stop"], auto["handover_at"], auto["merge"]) == (85.0, 0.8, {})
    assert runmodes.current(cfg) == "auto"


def test_run_modes_is_owner_only_and_its_repos_masked():
    from brain import configset
    assert configset.owner_only("run_modes.auto.quota_stop") and configset.owner_only("run_modes.current")
    assert configset.settings() and all(configset._matches(f"run_modes.{m}.merge", configset.settings()["masked"]["keys"]) for m in runmodes.MODES)


def test_brain_modes_show(tmp_path, monkeypatch, capsys):
    _cfg(tmp_path, monkeypatch, {"usage": {"guard": {"sessions": 10}}, "run_modes": {"auto": AUTO}})
    assert cli.main(["modes", "show"]) == 0
    out = capsys.readouterr().out
    assert "auto (current): the day's coordinators and lots" in out
    assert "quota stop   70 % (run_modes.auto.quota_stop)" in out
    assert "hand-over    at 60 % of the context budget (run_modes.auto.handover_at)" in out
    assert "merge        someone/engine (adr adr-2026-01-01-standing)" in out
    assert "    - brain check --public --history green" in out
    assert "a_newer_condition (not known to this engine)" in out
    assert "held for the owner: config.json, plugins/**" in out
    assert "objective\n  sessions     10 (usage.guard.sessions)" in out
    assert "note: auto: condition(s) not known to this engine: a_newer_condition" in out
    assert cli.main(["modes", "show", "night", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["current"] == "auto" and [m["name"] for m in data["modes"]] == ["night"]
    assert cli.main(["modes", "show", "weekend"]) == 2
    assert "run mode 'weekend'" in capsys.readouterr().err


def test_the_quota_advice_reads_the_stop_of_the_mode_in_force(tmp_path, monkeypatch):
    _cfg(tmp_path, monkeypatch, {"run_modes": {"auto": {"quota_stop": 70}}})
    assert quota.quota_stop() == {"pct": 70.0, "mode": "auto", "set": True}
    base = {"readings": 1, "conversion": {"pct_per_usd": 0.03}, "pct_now": 40.0, "pace": {"at_reset": 75.0}}
    assert quota.advice({**base, "quota_stop": quota.quota_stop()})[0] == "p0p1"   # 75 at the reset, stop 70
    assert quota.advice({**base, "quota_stop": {"pct": 85.0, "mode": "auto"}})[0] == "room"
    assert quota.advice(base)[0] == "room"   # no stop in the forecast: WARN
    level, text = quota.advice({**base, "pct_now": 72.0, "quota_stop": quota.quota_stop()})
    assert level == "none" and text.startswith("the quota stop is reached (70 %, run mode auto)")
    fc = quota.forecast([], [], datetime(2026, 1, 5, 12, tzinfo=timezone.utc))
    assert fc["quota_stop"] == {"pct": 70.0, "mode": "auto", "set": True}


def test_without_run_modes_the_quota_advice_is_as_before(tmp_path, monkeypatch):
    _cfg(tmp_path, monkeypatch, {})
    stop = quota.quota_stop()
    assert stop == {"pct": 85.0, "mode": "auto", "set": False}
    base = {"readings": 1, "conversion": {"pct_per_usd": 0.03}, "pct_now": 90.0, "pace": {"at_reset": 93.0}}
    assert quota.advice({**base, "quota_stop": stop}) == ("p0p1", "open only P0/P1 waves")   # 90 % now: no new stop


@pytest.mark.parametrize("odd", [
    '{"run_modes": {"auto": {"merge": {"a/b": {"conditions": 5, "hold": 3}}}}}',
    '{"run_modes": {"auto": {"merge": {"a/b": {"conditions": true, "hold": {"x": 1}}}}}}',
    '{"usage": {"guard": {"sessions": 1e999}}}',
])
def test_an_odd_config_never_breaks_the_readers(tmp_path, monkeypatch, odd):
    f = tmp_path / config.FILE
    f.write_text('{"v": 1, "identity": {"owner": "Ada"}, ' + odd[1:], encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(f))
    cfg = config.load()
    m = runmodes.mode(cfg)
    assert m["quota_stop"] == 85.0 and m["handover_at"] == 0.8
    assert all(r == {"conditions": [], "hold": [], "adr": ""} for r in m["merge"].values())
    assert quota.quota_stop()["pct"] == 85.0 and brief.handover_of(cfg) == "80 %"
    assert isinstance(config.check_config(cfg), list)   # brain check reports, never raises


def test_the_brief_checkpoints_at_the_modes_hand_over_threshold(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch, {})
    assert brief.handover_of(cfg) == "80 %"
    cfg = _cfg(tmp_path, monkeypatch, {"run_modes": {"auto": {"handover_at": 0.6}}})
    assert brief.handover_of(cfg) == "60 %"
    b = brief.Brief(item={"id": "wi-x", "title": "x", "status": "todo"}, project="p", task_class="standard",
                    model="", effort="", budget="400k", coordinator="local_x", notes="", estimate="-",
                    handover=brief.handover_of(cfg))
    assert "**Context budget:** 400k; at ~60 %, commit" in brief.render(b)


def test_the_night_queue_takes_run_modes_night_over_night(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, monkeypatch, {"night": {"quota_stop": 80, "restart_at": 0.5}})
    st = nightqueue.settings(cfg)
    assert (st["quota_stop"], st["restart_at"]) == (80.0, 0.5)
    cfg = _cfg(tmp_path, monkeypatch, {"night": {"quota_stop": 80, "restart_at": 0.5},
                                       "run_modes": {"night": {"quota_stop": 75, "handover_at": 0.4},
                                                     "auto": {"quota_stop": 50}}})
    st = nightqueue.settings(cfg)
    assert (st["quota_stop"], st["restart_at"]) == (75.0, 0.4)
    assert runmodes.mode(cfg, "night")["quota_stop"] == st["quota_stop"]   # brain modes show says what the night runs
    cfg = _cfg(tmp_path, monkeypatch, {"run_modes": {"night": {"quota_stop": 0}}})   # out of bounds: not laid over
    assert nightqueue.settings(cfg)["quota_stop"] == 85.0


def test_the_mode_stop_applies_to_the_weekly_window_only(tmp_path, monkeypatch):
    _cfg(tmp_path, monkeypatch, {"run_modes": {"auto": {"quota_stop": 85}}})
    now = datetime(2026, 1, 5, 12, tzinfo=timezone.utc)
    assert quota.forecast([], [], now)["quota_stop"]["set"] is True
    fc5 = quota.forecast([], [], now, window="5h")
    assert fc5["quota_stop"] == {"pct": quota.WARN, "mode": "", "set": False}
    base = {"readings": 1, "conversion": {"pct_per_usd": 0.03}, "pct_now": 88.0, "pace": {"at_reset": 90.0},
            "window": "5h", "quota_stop": fc5["quota_stop"]}
    assert quota.advice(base) == ("p0p1", "open only P0/P1 waves")   # 88 % of the 5h window: no weekly stop


def test_the_night_mode_shows_the_merges_the_night_queue_runs_on(tmp_path, monkeypatch, capsys):
    cfg = _cfg(tmp_path, monkeypatch, {"night": {"merge": True, "repos": ["someone/engine"], "hold": ["docs/**"]}})
    night = runmodes.mode(cfg, "night")
    assert night["sources"]["merge"] == "night.merge, night.repos"
    assert night["merge"] == {"someone/engine": {"conditions": list(runmodes.NIGHT_CONDITIONS), "hold": ["docs/**"],
                                                 "adr": ""}}
    assert not runmodes.unknown_conditions(night)
    assert cli.main(["modes", "show", "night"]) == 0
    out = capsys.readouterr().out
    assert "merges       night.merge, night.repos: the night queue's gate" in out
    assert "merge        someone/engine" in out and "review stamp, with no finding open" in out
    for night_cfg, why in (({"merge": False, "repos": ["someone/engine"]}, "night.merge off"),
                           ({"merge": True}, "night.repos empty"), ({}, "night.merge off")):
        m = runmodes.mode(_cfg(tmp_path, monkeypatch, {"night": night_cfg}), "night")
        assert m["merge"] == {} and m["sources"]["merge"] == why
    assert runmodes.mode(cfg, "auto")["sources"]["merge"] == "none"
    cfg = _cfg(tmp_path, monkeypatch, {"run_modes": {"night": {"merge": {"someone/engine": {"conditions": []}}}}})
    assert runmodes.mode(cfg, "night")["merge"] == {}   # never read: the night queue's keys are what it runs on
    assert any("run_modes.night.merge is not read" in e for e in config.check_config(cfg))

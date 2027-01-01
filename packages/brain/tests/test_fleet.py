"""Each machine's engine version on its branch of the seat stream, and brain status --machines (brain.fleet): the real
stream on a bare remote in a temporary folder, invented machines."""

import json
import subprocess
from datetime import datetime, timedelta, timezone

import pytest
from brain import __version__, cli, compiled, fleet, machine, stream

T0 = datetime(2027, 3, 1, 9, 0, 0, tzinfo=timezone.utc)
CFG = {"engine": {"pin": "v9.8.7"}}


@pytest.fixture
def remote(tmp_path, monkeypatch):
    monkeypatch.setattr(machine, "in_doubt", lambda cfg=None: "")
    path = tmp_path / "planning.git"
    subprocess.run(["git", "init", "--bare", "--quiet", str(path)], check=True)
    return path


def _store(tmp_path, remote, name, sync=True):
    st = stream.Store(tmp_path / name / "stream", str(remote), name, sync)
    st.home.mkdir(parents=True)
    subprocess.run(["git", "init", "--bare", "--quiet", str(st.repo)], check=True)
    return st


def _put(st, version, at, desired="9.8.7"):
    """A report as another engine version wrote it."""
    rep = {**fleet.status_report(st.machine, "v9.8.7", at), "from": version, "to": version, "desired": desired}
    stream.put_report(st, rep, now=at)


def test_what_is_published_is_the_name_the_two_versions_and_the_time(tmp_path, remote):
    alpha, beta = _store(tmp_path, remote, "alpha"), _store(tmp_path, remote, "beta")
    assert fleet.publish(alpha, CFG, T0) == ""
    stream.fetch(beta)
    rep = stream.reports(beta).last["alpha"]["brain"]
    assert rep == {"v": 1, "brick": "brain", "verb": "status", "mode": None, "machine": "alpha", "ring": None,
                   "from": __version__, "to": __version__, "desired": "9.8.7", "ok": True, "partial": False,
                   "refused": None, "steps": [], "rolled_back": False,
                   "started": "2027-03-01T09:00:00Z", "finished": "2027-03-01T09:00:00Z"}


def test_a_pin_that_is_no_release_tag_is_no_version_wanted():
    assert fleet.status_report("alpha", "main")["desired"] is None
    assert fleet.status_report("alpha", None)["desired"] is None


def test_the_same_version_is_published_once_a_day(tmp_path, remote):
    st = _store(tmp_path, remote, "alpha")
    fleet.publish(st, CFG, T0)
    tip = stream.tip(st)
    fleet.publish(st, CFG, T0 + timedelta(hours=1))
    assert stream.tip(st) == tip
    fleet.publish(st, CFG, T0 + timedelta(hours=25))
    assert stream.tip(st) != tip


def test_a_line_an_earlier_push_could_not_carry_goes_with_the_next(tmp_path, remote):
    st = _store(tmp_path, tmp_path / "away.git", "alpha")
    assert "the lines wait here" in fleet.publish(st, CFG, T0)
    st = stream.Store(st.home, str(remote), "alpha", True)
    assert fleet.publish(st, CFG, T0 + timedelta(hours=1)) == ""
    beta = _store(tmp_path, remote, "beta")
    assert stream.fetch(beta).machines == ["alpha"]


def test_nothing_is_written_without_a_sync_or_with_a_doubtful_identity(tmp_path, remote, monkeypatch):
    off = _store(tmp_path, remote, "alpha", sync=False)
    assert fleet.publish(off, CFG, T0) and not stream.tip(off)
    monkeypatch.setattr(machine, "in_doubt", lambda cfg=None: "a copied home")
    st = _store(tmp_path, remote, "beta")
    assert fleet.publish(st, CFG, T0) == "a copied home" and not stream.tip(st)


def test_an_older_or_silent_or_unseen_machine_keeps_its_row(tmp_path, remote):
    alpha, beta = _store(tmp_path, remote, "alpha"), _store(tmp_path, remote, "beta")
    _put(beta, "9.7.0", T0 - timedelta(days=12))
    stream.push(beta)
    fleet.publish(alpha, CFG, T0)
    stream.fetch(alpha)
    got = fleet.rows([], stream.reports(alpha), {"hosts": {"Gamma": {}, "beta": {}}}, T0)
    assert [(r["machine"], r["engine"], r["desired"], r["at"], r["age_days"], r["silent"]) for r in got] == [
        ("alpha", __version__, "9.8.7", "2027-03-01T09:00:00Z", 0.0, False),
        ("beta", "9.7.0", "9.8.7", "2027-02-17T09:00:00Z", 12.0, True),
        ("gamma", None, None, None, None, True)]
    out = compiled.render_machines(got)
    assert out[0] == "ALERT: silent for more than 7 days: beta"
    assert out[1].startswith("no news yet") and out[1].endswith(": gamma")
    beta_line = next(ln for ln in out if ln.startswith("beta"))
    assert "9.7.0" in beta_line and "2027-02-17T09:00:00Z" in beta_line


def test_the_newest_of_a_heartbeat_and_a_published_version_is_shown_and_the_heartbeat_kept(tmp_path, remote):
    st = _store(tmp_path, remote, "alpha")
    _put(st, "9.8.0", T0)
    beat = {"v": 1, "machine": "alpha", "at": "2027-02-28T09:00:00Z", "engine": "9.7.0", "engine_min_ok": True,
            "rules": {"sha": "abc"}, "memory": {"result": "ok"}, "age_days": 1.0, "silent": False, "source": "local"}
    row = fleet.rows([beat], stream.reports(st), {}, T0)[0]
    assert (row["engine"], row["rules"], row["source"]) == ("9.8.0", {"sha": "abc"}, "local")
    newer = {**beat, "at": "2027-03-02T09:00:00Z", "engine": "9.8.7"}
    assert fleet.rows([newer], stream.reports(st), {}, T0)[0]["engine"] == "9.8.7"


def test_a_version_is_filtered_before_it_reaches_a_terminal(tmp_path, remote):
    st = _store(tmp_path, remote, "alpha")
    _put(st, "9.8.0\x1b[31m red", T0)
    assert fleet.rows([], stream.reports(st), {}, T0)[0]["engine"] == "9.8.031mred"


def test_the_detached_fetch_publishes_and_the_status_shows_it(tmp_path, remote, brain_home, monkeypatch, capsys):
    root = tmp_path / "planning"
    root.mkdir()
    subprocess.run(["git", "init", "--quiet", str(root)], check=True)
    subprocess.run(["git", "-C", str(root), "remote", "add", "origin", str(remote)], check=True)
    (root / "config.json").write_text(json.dumps({**CFG, "hosts": {"beta": {}}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))
    monkeypatch.setenv("BRAIN_MACHINE", "alpha")
    assert cli.main(["--root", str(root), "msg", "fetch", "--quiet"]) == 0
    assert capsys.readouterr().out == ""
    assert cli.main(["--root", str(root), "status", "--machines", "--json"]) == 0
    rows = {r["machine"]: r for r in json.loads(capsys.readouterr().out)}
    assert rows["alpha"]["engine"] == __version__ and rows["alpha"]["desired"] == "9.8.7"
    assert rows["beta"]["engine"] is None

"""brain stream's command module (brain.commands.stream), with the stream store faked: the flags read before or after
the subcommand, the text and JSON status, a heartbeat, and a store error's exit code 2 (test_msg runs the real stream
on a bare remote)."""

import argparse
import json
from types import SimpleNamespace

import pytest

from brain import stream
from brain.commands import stream as cmd


def _parse(argv):
    parser = argparse.ArgumentParser(prog="brain")
    cmd.register(parser.add_subparsers(dest="cmd"), None)
    return parser.parse_args(argv)


@pytest.mark.parametrize("argv", [["stream", "--json", "status"], ["stream", "status", "--json"],
                                  ["stream", "--json"]])
def test_json_is_read_before_or_after_the_subcommand(argv):
    args = _parse(argv)
    assert args.json is True and args.fetch is False


def test_a_subcommand_default_never_overwrites_a_flag_given_before_it():
    assert _parse(["stream", "--fetch", "status"]).fetch is True
    assert _parse(["stream", "beat", "--item", "wi-x"]).item == "wi-x"


@pytest.fixture
def fake(tmp_path, monkeypatch):
    st = stream.Store(tmp_path / "s", "https://example.invalid/brain.git", "alpha", True)
    calls = []
    monkeypatch.setattr(cmd, "_store", lambda root: (st, SimpleNamespace(data={})))
    monkeypatch.setattr(stream, "state", lambda s: {"pushed": "2026-12-01T10:00:00Z"})
    monkeypatch.setattr(stream, "last_beats", lambda s: {"alpha/s1": {"at": "2026-12-01T10:01:00Z", "item": "wi-x"},
                                                         "alpha/s0": {"at": "2026-12-01T09:00:00Z"}})
    monkeypatch.setattr(stream, "tip", lambda s: "abc123")
    monkeypatch.setattr(stream, "machines", lambda s: ["alpha", "beta"])
    monkeypatch.setattr(stream, "fetch_minutes", lambda data: 15)
    monkeypatch.setattr(stream, "fetch", lambda s: calls.append("fetch") or stream.Sync(error="no network"))
    return st, calls


def test_the_status_in_text_names_the_branch_the_remote_and_each_seats_last_beat(fake, tmp_path, capsys):
    st, calls = fake
    assert cmd.run(_parse(["stream", "--fetch"]), tmp_path) == 0
    out = capsys.readouterr().out.splitlines()
    assert calls == ["fetch"]
    assert out[0] == f"machine   alpha ({st.branch})"
    assert "remote    https://example.invalid/brain.git; sync on" in out
    assert "pushed    2026-12-01T10:00:00Z; fetched never" in out
    assert "fetch     no network" in out and "machines  alpha, beta" in out
    assert out[-2:] == ["beat      alpha/s0  2026-12-01T09:00:00Z", "beat      alpha/s1  2026-12-01T10:01:00Z  wi-x"]


def test_the_status_as_json_without_a_fetch(fake, tmp_path, capsys):
    _, calls = fake
    assert cmd.run(_parse(["stream", "status", "--json"]), tmp_path) == 0
    data = json.loads(capsys.readouterr().out)
    assert calls == [] and data["fetch"] is None and data["tip"] == "abc123" and data["fetch_minutes"] == 15
    assert data["machine"] == "alpha" and data["machines"] == ["alpha", "beta"] and data["sync"] is True


def test_a_beat_is_appended_and_pushed(fake, tmp_path, monkeypatch, capsys):
    from brain import msg
    who = SimpleNamespace(seat="alpha/s1", session="sess", writer=lambda: "alpha/s1")
    monkeypatch.setattr(msg, "me", lambda: who)
    appended = []
    monkeypatch.setattr(stream, "append", lambda st, kind, writer, rec, message: appended.append((kind, writer, rec)))
    monkeypatch.setattr(stream, "push", lambda st: stream.Sync(pushed=True))
    assert cmd.run(_parse(["stream", "beat", "--item", "wi-x"]), tmp_path) == 0
    (kind, writer, rec), = appended
    assert (kind, writer, rec["item"]) == ("beat", "alpha/s1", "wi-x")
    assert capsys.readouterr().out == f"beat alpha/s1 at {rec['at']}: pushed\n"


def test_a_store_error_exits_2_with_its_reason(tmp_path, monkeypatch, capsys):
    def refuse(root):
        raise stream.StreamError("a public remote is refused")
    monkeypatch.setattr(cmd, "_store", refuse)
    assert cmd.run(_parse(["stream"]), tmp_path) == 2
    assert capsys.readouterr().err == "brain stream: a public remote is refused\n"

"""Who acted (brain.actor, wi-brain-agent-attribution): an action record's signature, the MCP calls ledger and what
brain usage shows of it."""

import json
from pathlib import Path

import pytest

from brain import actions, actor, cli, cost, paths, records, schema, usage_text

FIXTURES = Path(__file__).parent / "fixtures" / "formats"
AT = "2027-01-02T09:00:00Z"


@pytest.fixture
def ledger():
    paths.ledger_dir().mkdir(parents=True, exist_ok=True)
    return paths.ledger_dir()


def _ar(tool="claude-code", source="hook", **meta):
    return actions.make_ar("push", "demo-main", AT, {"session_id": "s1", "tool": tool, **meta}, source, repo="ada/demo")


@pytest.mark.parametrize("given, client, agent", [
    ("claude-code", "claude-code", "claude"), ("claude-ai", "claude-ai", "claude"),
    ("Cursor VSCode", "cursor-vscode", "cursor"), ("codex-mcp-client", "codex-mcp-client", "codex"),
    ("Zed", "zed", "zed"), ("precursor", "precursor", "precursor"),
    ("ada@example.org", "unknown", "unknown"), ("x 0192f1c2-6a3b-7c4d-8e5f-0a1b2c3d4e5f", "unknown", "unknown"),
    ("", "unknown", "unknown"), (None, "unknown", "unknown"), (7, "unknown", "unknown"), ("***", "unknown", "unknown")])
def test_a_client_gives_its_agent_and_never_an_address_nor_an_account_id(given, client, agent):
    assert actor.of(given, actor.DECLARED) == {"agent": agent, "client": client, "known_by": "declared"}


def test_a_long_name_and_an_odd_version_stay_within_the_schema():
    a = actor.of("z" * 39 + " bcd", actor.DECLARED, "1.0 (ada@example.org)")
    assert a["client"] == "z" * 39 and "version" not in a


@pytest.mark.parametrize("source, known_by", [("hook", "hook"), ("transcript", "transcript"), ("cli", "declared")])
def test_an_action_record_is_signed_by_its_agent(source, known_by):
    ar = _ar("cursor", source, version="2.1.0", agent="Explore")
    assert ar["actor"] == {"agent": "cursor", "client": "cursor", "known_by": known_by, "version": "2.1.0"}
    assert ar["session"]["agent"] == "Explore"   # the subagent's type: another thing
    assert schema.check("ar", ar) == ([], [])


def test_a_record_of_an_older_engine_reads_from_its_session_s_tool():
    old = json.loads((FIXTURES / "ar" / "v1" / "older.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert "actor" not in old and actor.of_record(old) == {"agent": "claude", "client": "claude-code",
                                                           "known_by": "hook"}
    assert actor.of_record(_ar("cursor")) == _ar("cursor")["actor"]


def test_the_graph_s_actions_tell_the_agents_apart_and_an_older_record_s_node_does_not_change(tmp_path):
    store = tmp_path / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    old = {k: v for k, v in _ar().items() if k != "actor"} | {"id": "ar-2027-01-02-push-old"}
    records.append_ars(tmp_path, [_ar("cursor", "cli"), old])
    props = {n["id"]: n["props"] for n in records.graph_view(tmp_path, store)[0]}
    assert props["ar-2027-01-02-push-demo-main"]["agent"] == props["ar-2027-01-02-push-demo-main"]["client"] == "cursor"
    assert props["ar-2027-01-02-push-old"] == {"kind": "push", "at": AT, "repo": "ada/demo"}


# --- the calls --------------------------------------------------------------------------------------------------------

def test_the_calls_are_counted_by_client_and_shown_without_claude_code_s(ledger):
    for name, tool, kind, failed in (("cursor-vscode", "items", "read", False), ("cursor-vscode", "x", "write", True),
                                     ("grok", "items", "read", False), ("claude-code", "items", "read", False)):
        actor.record_call({"name": name, "version": "1.0"}, tool, kind, failed)
    lines = [json.loads(x) for f in ledger.glob("mcp-calls-*.jsonl") for x in f.read_text("utf-8").splitlines()]
    assert len(lines) == 4 and all(schema.check("mcp-call", x) == ([], []) for x in lines)
    rows = actor.calls()
    assert rows[0] == {"agent": "cursor", "client": "cursor-vscode", "calls": 2, "writes": 1, "failed": 1,
                       "in_transcripts": False}
    assert [r["client"] for r in rows if r["in_transcripts"]] == ["claude-code"]
    assert actor.calls_line(rows) == "cursor 2 (cursor-vscode, 1 to write, 1 failed), grok 1"
    assert actor.calls_line([r for r in rows if r["in_transcripts"]]) == ""


def test_the_calls_of_a_window_and_a_line_of_another_version_or_torn_is_skipped(ledger):
    line = json.loads((FIXTURES / "mcp-call" / "v1" / "older.jsonl").read_text(encoding="utf-8"))
    newer = json.loads((FIXTURES / "mcp-call" / "v1" / "newer.jsonl").read_text(encoding="utf-8"))
    rows = [line, newer, {**line, "at": "2027-01-05T00:00:00Z"}, {**line, "v": 2}, {"v": 1}, ["x"]]
    (ledger / "mcp-calls-2027-01.jsonl").write_text("\n".join(map(json.dumps, rows)) + '\n{"v":1,"at', encoding="utf-8")
    (ledger / "mcp-calls-2026-12.jsonl").write_text(json.dumps({**line, "at": "2026-12-31T23:00:00Z"}) + "\n", "utf-8")
    assert [r["calls"] for r in actor.calls()] == [4]
    assert [r["calls"] for r in actor.calls("2027-01-01", "2027-01-05")] == [2]   # the newer line's keys tolerated
    assert [r["calls"] for r in actor.calls(until="2027-01-01")] == [1]


def test_capture_off_counts_nothing(monkeypatch):
    monkeypatch.setenv("BRAIN_CAPTURE", "0")
    actor.record_call({"name": "grok"}, "items", "read", False)
    assert actor.calls() == []
    monkeypatch.setenv("BRAIN_CAPTURE", "1")
    actor.record_call({"name": "grok"}, "items", "read", False)   # its folder made when missing
    assert [r["calls"] for r in actor.calls()] == [1]


def test_a_secret_given_as_a_name_or_a_version_is_never_written(ledger):
    token = "ghp_" + "a1B2" * 9
    actor.record_call({"name": token, "version": token}, "items", "read", False)
    (f,) = ledger.glob("mcp-calls-*.jsonl")
    line = json.loads(f.read_text(encoding="utf-8"))
    assert line["actor"] == {"agent": "unknown", "client": "unknown", "known_by": "declared"}


def test_when_it_cannot_be_written_a_call_goes_on(monkeypatch, capsys):
    from brain import timing

    def full(*a):
        raise OSError("disk full")
    monkeypatch.setattr(timing, "append", full)
    actor.record_call({"name": "grok"}, "items", "read", False)
    assert "a call was not counted (OSError)" in capsys.readouterr().err

    class Closed:
        def write(self, *a):
            raise BrokenPipeError
    monkeypatch.setattr("sys.stderr", Closed())
    actor.record_call({"name": "grok"}, "items", "read", False)   # raises nothing


def test_a_record_typed_without_its_tool_names_nobody(tmp_path, capsys):
    typed = ["--root", str(tmp_path), "record", "ar", "--kind", "push", "--repo", "ada/demo", "--branch", "b"]
    assert cli.main(typed) == 0 and cli.main([*typed, "--tool", "cursor", "--key", "x"]) == 0
    found = {a["actor"]["client"]: a["session"]["tool"] for _, a in records.load(tmp_path)["ar"]}
    assert found == {"unknown": "claude-code", "cursor": "cursor"}
    bare = next(a for _, a in records.load(tmp_path)["ar"] if a["actor"]["client"] == "unknown")
    assert actor.of_record(bare)["agent"] == "unknown"   # made again (actions.completed), it stays so


def test_the_usage_report_holds_the_window_s_calls(ledger):
    line = json.loads((FIXTURES / "mcp-call" / "v1" / "older.jsonl").read_text(encoding="utf-8"))
    (ledger / "mcp-calls-2027-01.jsonl").write_text(
        "".join(json.dumps({**line, "at": at}) + "\n" for at in (AT, "2027-01-09T00:00:00Z")), encoding="utf-8")
    rep = cost.report(cost.Ledger([], {}), "2027-01-01", "2027-01-05", "summary")
    assert [(r["client"], r["calls"]) for r in rep["calls"]] == [("cursor-vscode", 1)]
    assert any(x.endswith("cost not known): cursor 1 (cursor-vscode)") for x in usage_text.render_report(rep))


def test_brain_usage_says_the_other_agents_calls():
    rep = {"since": "", "until": "", "sessions": 0, "cost": 0, "plans": [], "tokens": {}, "unpriced": 0,
           "start": {"n": 0}, "tables": {}, "by": "summary"}
    grok = {"agent": "grok", "client": "grok", "calls": 3, "writes": 0, "failed": 0, "in_transcripts": False}
    assert usage_text.render_report({**rep, "calls": [grok]})[1].endswith("cost not known): grok 3")
    assert len(usage_text.render_report({**rep, "calls": []})) == len(usage_text.render_report(rep)) == 1

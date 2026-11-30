"""brain queue --json, a declared contract (wi-brain-queue-json-contract): its v, the keys a program reads (id, kind,
title, minutes, due, band, score, item, how, held[].p50, project), its schema (schemas/queue.schema.json) and its
fixtures; a reader ignores a key it does not know."""

import json
from datetime import date
from pathlib import Path

import pytest

from brain import cli, decisions, forecast, graph, queue, schema

FIXTURES = Path(__file__).parent / "fixtures" / "formats" / "queue" / "v1"
AT = "2026-11-01T09:00:00Z"
# The contract: what a program may read from each entry (spec-brain-focus-app, slice 0). Removing or renaming one is
# a new v.
ENTRY_KEYS = {"id", "kind", "title", "minutes", "due", "band", "score", "how", "held", "project"}


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _no_closed_object(s, where="queue") -> list[str]:
    """The places of a schema that refuse an unknown key (additionalProperties: false)."""
    out = [where] if isinstance(s, dict) and s.get("additionalProperties") is False else []
    if isinstance(s, dict):
        for k, v in s.items():
            if isinstance(v, dict):
                out += _no_closed_object(v, f"{where}.{k}")
    return out


def test_the_schema_declares_the_contract_keys():
    s = schema.load("queue")
    assert schema.known_v("queue") == queue.V == 1
    assert set(s["required"]) == {"v", "project", "entries", "counts"}
    entry = s["$defs"]["entry"]
    assert set(entry["required"]) == ENTRY_KEYS
    assert set(entry["properties"]) == ENTRY_KEYS | {"item"}
    assert "p50" in entry["properties"]["held"]["items"]["properties"]
    assert _no_closed_object(s) == []        # a reader's tolerance: an unknown key is allowed everywhere


@pytest.mark.parametrize("name", ["older.json", "newer.json"])
def test_the_fixtures_follow_the_schema_strict(name):
    assert schema.validate("queue", _load(name), schema.STRICT) == ([], [])


def test_a_higher_v_is_refused():
    errors, _ = schema.validate("queue", {**_load("older.json"), "v": 2})
    assert len(errors) == 1 and "v2 is written by brain >" in errors[0]


def test_a_reader_takes_the_keys_it_knows_and_ignores_the_others():
    """What a program reading the queue does (a focus timer's connector): the declared keys only."""
    def read(doc):
        assert doc["v"] <= queue.V
        return [{k: e.get(k) for k in sorted(ENTRY_KEYS | {"item"})}
                | {"p50": [h.get("p50", "") for h in e["held"]]} for e in doc["entries"]]
    newer = read(_load("newer.json"))
    assert newer == [{"band": "week", "due": "", "held": newer[0]["held"], "how": newer[0]["how"],
                      "id": "ddr-2026-11-28-pick-a-colour", "item": None, "kind": "decision", "minutes": 1,
                      "project": "brain", "score": 31.5, "title": "Pick a colour", "p50": ["2026-12-12"]}]
    older = read(_load("older.json"))
    assert [e["item"] for e in older] == [None, "wi-renew-key"] and older[1]["due"] == "2026-12-01"


def _store(store):
    with open(store / "nodes" / "work.yaml", "a", encoding="utf-8") as fh:
        fh.write("- {id: wi-a, type: WorkItem, status: todo, title: \"A\", props: {priority: P1, due: 2026-11-20}}\n"
                 "- {id: wi-q, type: WorkItem, status: todo, title: \"Q\", props: {open: \"which host first?\"}}\n")
    with open(store / "edges" / "work.yaml", "a", encoding="utf-8") as fh:
        fh.write("- {from: wi-q, to: wi-a, type: depends_on}\n")


def test_brain_queue_json_follows_its_schema(tmp_path, monkeypatch, store, capsys):
    """The real output, one project then --all: each document valid strict, v 1, each entry its project; held[].p50
    from the forecast; due from a date a person stated."""
    root = store.parents[1]
    _store(store)
    decisions.ask(root, title="Unblocks A", question="Unblocks A?", options=["Yes: go", "No"], why="simplest", at=AT,
                  items=["wi-a"], project="demo")
    reg = tmp_path / "brain" / "projects.yaml"
    reg.parent.mkdir()
    reg.write_text(f"demo: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    monkeypatch.setattr(graph, "research_graph_json", lambda *a: None)
    monkeypatch.setattr(forecast, "load_latest", lambda name: {"saved": True})
    monkeypatch.setattr(forecast, "waiting", lambda fc, ids, window, today: {
        "items": {"wi-a": {"milestone": "ms-x", "slack_days": 2.0, "slip": 0.7, "p50": "2026-12-12"}},
        "slip": 0.7, "slip_milestone": "ms-x", "nearest": "ms-x", "nearest_days": 12.0, "nearest_p50": "2026-12-12"})
    assert cli.main(["--project", "demo", "queue", "--json", "--no-graph", "--no-transcripts"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert schema.validate("queue", doc, schema.STRICT) == ([], [])
    assert doc["v"] == 1 and doc["project"] == "demo"
    by = {e["id"]: e for e in doc["entries"]}
    assert set(by) == {"ddr-2026-11-01-unblocks-a", "wi-q:open"}
    for e in doc["entries"]:
        assert ENTRY_KEYS <= set(e) and e["project"] == "demo"
    ddr = by["ddr-2026-11-01-unblocks-a"]
    assert {h["id"]: h.get("p50") for h in ddr["held"]} == {"wi-a": "2026-12-12", "wi-q": None}
    assert ddr["due"] == "2026-11-20"
    assert ddr["band"] == "now" and "item" not in ddr
    assert by["wi-q:open"]["item"] == "wi-q"
    assert cli.main(["queue", "--all", "--json", "--no-graph", "--no-transcripts"]) == 0
    docs = json.loads(capsys.readouterr().out)
    assert isinstance(docs, list) and [d["project"] for d in docs] == ["demo"]
    for d in docs:
        assert schema.validate("queue", d, schema.STRICT) == ([], [])
        assert all(e["project"] == d["project"] for e in d["entries"])


def test_the_denials_outside_every_project_carry_their_group(monkeypatch):
    """collect's last group, '(other folders)': v and each entry's project too."""
    denial = {"id": "perm-0123abcd", "call": "Bash: rm -rf build", "via": "permission rule", "reason": "denied",
              "first": "2026-11-02T10:00:00Z", "last": "2026-11-02T10:00:00Z", "count": 1, "sessions": ["s1"],
              "cwds": ["/elsewhere"], "branches": []}
    monkeypatch.setattr(queue, "order_stamps", lambda: {})
    (doc,) = queue.collect([], today=date(2026, 11, 3), with_graph=False,
                           scanned={"denials": [denial], "guards": []})
    assert doc["project"] == queue.OUTSIDE and doc["v"] == queue.V
    assert schema.validate("queue", doc, schema.STRICT) == ([], [])
    assert [e["project"] for e in doc["entries"]] == [queue.OUTSIDE]

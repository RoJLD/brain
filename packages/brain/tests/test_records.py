import errno
import json
import os
from pathlib import Path

import pytest
import yaml

from brain import cli, records, transcript

DDR = {"v": 1, "id": "ddr-2026-10-30-command-shape", "title": "Command shape", "question": "Which?",
       "options": [{"label": "brain"}, {"label": "atlas"}], "recommendation": {"option": "brain", "why": "one"},
       "multi_select": False, "status": "pending",
       "asked": {"at": "2026-10-30T10:00:00Z", "by": "aaaabbbb-1111-2222-3333-444455556666", "via": "spec"},
       "links": {"items": ["wi-one"], "adrs": ["adr-2026-10-30-x"], "specs": ["spec-x"]}}


def _root(store):
    return store.parents[1]


def test_write_check_and_graph(store, fixture_transcript):
    root = _root(store)
    stats, _, _ = transcript.session_stats(fixture_transcript)
    sr = stats.record(fixture_transcript, extra_items=["wi-one", "wi-unknown"])
    records.write(root, "sr", sr)
    records.write(root, "ddr", DDR)
    ar = {"v": 1, "id": "ar-2026-10-30-commit-demo-abcdef1234", "kind": "commit", "at": "2026-10-30T10:05:00Z",
          "repo": "RoJLD/demo", "sha": "abcdef1234", "subject": "x", "items": ["wi-two"],
          "session": {"id": "aaaabbbb-1111-2222-3333-444455556666", "tool": "claude-code"}, "source": "hook"}
    assert records.write(root, "ar", ar) is not None
    assert records.write(root, "ar", ar) is None  # append-only, once per id
    assert (root / "records" / "sr" / "2026-10" / "sr-2026-10-30-aaaabbbb.yaml").exists()
    assert records.check(root) == ([], [])
    nodes, edges, left_out = records.graph_view(root, store)
    assert {n["id"]: n["type"] for n in nodes} == {"sr-2026-10-30-aaaabbbb": "Session", DDR["id"]: "DDR",
                                                    ar["id"]: "Action"}
    assert {(e["from"], e["to"], e["type"]) for e in edges} == {
        ("sr-2026-10-30-aaaabbbb", "wi-one", "touches"),
        (DDR["id"], "sr-2026-10-30-aaaabbbb", "raised_by"),
        (DDR["id"], "adr-2026-10-30-x", "answered_in"),
        (DDR["id"], "wi-one", "about"), (DDR["id"], "spec-x", "about"),
        (ar["id"], "sr-2026-10-30-aaaabbbb", "produced_by"), (ar["id"], "wi-two", "touches")}
    assert left_out == 2  # wi-brain-record-formats and wi-unknown are not in this store
    records.write_graph(root, store)
    generated = yaml.safe_load((store / "nodes" / "_generated_records.yaml").read_text(encoding="utf-8"))
    assert len(generated) == 3


def test_check_flags_a_secret_and_a_bad_record(store):
    root = _root(store)
    records.write(root, "ddr", DDR)
    f = root / "records" / "ddr" / f"{DDR['id']}.yaml"
    f.write_text(f.read_text(encoding="utf-8") + "# key: " + "sk-" + "ant-" + "q" * 30 + "\n", encoding="utf-8")
    errors, _ = records.check(root)
    assert any("anthropic-key" in e for e in errors)
    bad = dict(DDR, id="ddr-2026-10-30-bad", options=[{"label": "only"}])
    with pytest.raises(SystemExit, match="fewer than 2"):
        records.write(root, "ddr", bad)


def test_cli_ddr_lifecycle(store, capsys):
    root = _root(store)
    args = ["--root", str(root), "record", "ddr", "--title", "Notify", "--question", "Which channel first?",
            "--option", "ntfy: self-hosted push", "--option", "Telegram: a bot", "--why", "no account needed",
            "--about-item", "wi-one", "--at", "2026-10-31T09:00:00Z"]
    assert cli.main(args) == 0
    ddr_id = "ddr-2026-10-31-notify"
    assert cli.main(["--root", str(root), "record", "ddr", "--id", ddr_id, "--answer", "ntfy",
                     "--at", "2026-10-31T09:10:00Z"]) == 0
    assert cli.main(["--root", str(root), "record", "ddr", "--id", ddr_id, "--applied", "wi-one",
                     "--session", "s-1", "--at", "2026-10-31T09:20:00Z"]) == 0
    d = yaml.safe_load((root / "records" / "ddr" / f"{ddr_id}.yaml").read_text(encoding="utf-8"))
    assert d["status"] == "integrated" and d["answer"]["choices"] == ["ntfy"]
    assert d["options"][0] == {"label": "ntfy", "consequences": "self-hosted push"}
    assert d["read"]["session"] == d["applied"]["session"] == "s-1"
    assert cli.main(["--root", str(root), "record", "check"]) == 0


def test_9_record_ddr_answers_only_what_the_session_captured(store, monkeypatch, tmp_path):
    """Review of #19, finding 9: an agent's session whose relayed answer brain decision answer refuses could record it
    with brain record ddr --id X --answer (or --file --replace) as the owner's."""
    from brain import answers
    root = _root(store)
    records.write(root, "ddr", DDR)
    f = root / "records" / "ddr" / f"{DDR['id']}.yaml"
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "sess-receiver")
    base = ["--root", str(root), "record", "ddr"]
    for extra in (["--answer", "brain", "--by", "Ada"], ["--other", "medium please"]):
        with pytest.raises(SystemExit, match="never recorded"):
            cli.main(base + ["--id", DDR["id"], *extra])
    answered = dict(DDR, status="answered", answer={"at": "2026-10-30T11:00:00Z", "by": "Ada", "via": "chat",
                                                    "choices": ["brain"]})
    other = tmp_path / "answered.yaml"
    other.write_text(yaml.safe_dump(answered), encoding="utf-8")
    with pytest.raises(SystemExit, match="never recorded"):
        cli.main(base + ["--file", str(other), "--replace"])
    assert yaml.safe_load(f.read_text(encoding="utf-8"))["status"] == "pending"
    assert cli.main(base + ["--id", DDR["id"], "--read", "--session", "s-1"]) == 0   # a stamp with no answer
    answers._append(answers.CAPTURED, [{"v": 1, "id": "ans-1", "at": "2026-10-30T11:00:00Z", "ddr": DDR["id"],
                                        "project": "demo", "session": "sess-receiver", "answer": "brain",
                                        "choices": ["brain"]}])
    assert cli.main(base + ["--id", DDR["id"], "--answer", "brain"]) == 0   # this session's question tool's
    assert cli.main(base + ["--file", str(f), "--replace"]) == 0   # the answer it already holds, unchanged
    monkeypatch.delenv("CLAUDECODE")
    assert cli.main(base + ["--id", DDR["id"], "--other", "medium please"]) == 0   # the owner's own terminal
    assert yaml.safe_load(f.read_text(encoding="utf-8"))["answer"]["other"] == "medium please"


def test_cli_imports_the_ledger(store, brain_home):
    root = _root(store)
    (brain_home / "ledger").mkdir(parents=True)
    ar = {"v": 1, "id": "ar-2026-10-31-pr-demo-3-created", "kind": "pr", "at": "2026-10-31T10:00:00Z",
          "repo": "RoJLD/demo", "pr": {"number": 3, "action": "created"},
          "session": {"id": "s-1", "tool": "claude-code"}, "source": "hook"}
    (brain_home / "ledger" / "ar-2026-10.jsonl").write_text(json.dumps(ar) + "\n", encoding="utf-8")
    assert cli.main(["--root", str(root), "record", "ar", "--import"]) == 0
    assert cli.main(["--root", str(root), "record", "ar", "--import"]) == 0
    lines = (root / "records" / "ar" / "2026-10.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(x)["id"] for x in lines] == [ar["id"]]


def _tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in (root / "records").rglob("*") if p.is_file()}


@pytest.mark.parametrize("kind", ["ddr", "ar"])
def test_an_import_run_dry_counts_and_writes_nothing(store, brain_home, capsys, kind):
    """What it says it would import is what the import then writes: a record held already and a line said twice are not
    counted twice."""
    root = _root(store)
    ledger = brain_home / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    ar = {"v": 1, "id": "ar-2026-10-30-push-demo-a", "kind": "push", "at": "2026-10-30T10:00:00Z", "repo": "ada/demo",
          "branch": "a", "session": {"id": "s-1", "tool": "claude-code"}, "source": "hook"}
    first = {"ddr": DDR, "ar": ar}[kind]
    second, third = ({**first, "id": f"{first['id']}-{n}"} for n in ("two", "three"))
    records.write(root, kind, first)
    (ledger / f"{kind}-2026-10.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in (first, second, third, second)), encoding="utf-8")
    before, argv = _tree(root), ["--root", str(root), "record", kind, "--import"]
    capsys.readouterr()
    assert cli.main([*argv, "--dry-run"]) == 0
    assert _tree(root) == before
    assert capsys.readouterr().out.startswith(f"dry run: would import 2 {kind.upper()}(s) from ")
    assert cli.main(argv) == 0 and capsys.readouterr().out.startswith(f"imported 2 {kind.upper()}(s) from ")
    assert len(records.load(root)[kind]) == 3
    assert cli.main([*argv, "--dry-run"]) == 0 and "would import 0 " in capsys.readouterr().out


def test_a_dry_import_stops_where_the_import_does(store, brain_home):
    """An action said twice, the second time not valid: both refuse it."""
    ledger = brain_home / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    ar = {"v": 1, "id": "ar-2026-10-30-push-demo-a", "kind": "push", "at": "2026-10-30T10:00:00Z", "repo": "ada/demo",
          "branch": "a", "session": {"id": "s-1", "tool": "claude-code"}, "source": "hook"}
    bad = {k: v for k, v in ar.items() if k != "repo"}
    (ledger / "ar-2026-10.jsonl").write_text(json.dumps(ar) + "\n" + json.dumps(bad) + "\n", encoding="utf-8")
    for dry_run in (True, False):
        with pytest.raises(SystemExit, match="missing 'repo'"):
            records.import_ledger(_root(store), ("ar",), dry_run=dry_run)


def test_a_dry_import_of_an_empty_store_makes_no_folder(tmp_path, brain_home):
    ledger = brain_home / "ledger"
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / "ddr-2026-10.jsonl").write_text(json.dumps(DDR) + "\n", encoding="utf-8")
    assert records.import_ledger(tmp_path / "new", ("ddr", "ar"), dry_run=True) == {"ddr": 1, "ar": 0}
    assert not (tmp_path / "new").exists()


def test_a_decision_rewritten_on_a_full_disk_keeps_its_content(store, monkeypatch):
    root, real, tries = _root(store), Path.write_bytes, []
    records.write(root, "ddr", DDR)
    before = _tree(root)

    def write_bytes(path, data):
        tries.append(data)
        if len(tries) == 1:
            real(path, data[:40])
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(path, data)
    monkeypatch.setattr(Path, "write_bytes", write_bytes)
    with pytest.raises(OSError):
        records.write(root, "ddr", {**DDR, "title": "Another title"}, replace=True)
    assert _tree(root) == before and len(tries) == 2


def test_a_decision_rewritten_is_no_new_file_of_its_folder(store):
    """The mid-session hook reads the time of records/ddr as « a new decision »: a stamp must not move it."""
    root = _root(store)
    folder = records.write(root, "ddr", DDR).parent
    os.utime(folder, (1_700_000_000, 1_700_000_000))
    before = folder.stat().st_mtime_ns
    records.write(root, "ddr", {**DDR, "title": "Another title"}, replace=True)
    assert folder.stat().st_mtime_ns == before and records.load(root)["ddr"][0][1]["title"] == "Another title"


def test_a_stamp_run_dry_leaves_the_record(store, capsys):
    root = _root(store)
    records.write(root, "ddr", DDR)
    before = _tree(root)
    assert cli.main(["--root", str(root), "record", "ddr", "--id", DDR["id"], "--read", "--dry-run"]) == 0
    assert _tree(root) == before and "would be pending, nothing written" in capsys.readouterr().out


def test_cli_item_commands(store):
    root = _root(store)
    assert cli.main(["--root", str(root), "item", "add", "wi-new", "--title", "New", "--priority", "P1",
                     "--spec", "spec-x", "--milestone", "ms-x"]) == 0
    assert cli.main(["--root", str(root), "item", "set", "wi-new", "status=doing"]) == 0
    assert cli.main(["--root", str(root), "item", "close", "wi-new", "--pr", "demo #1", "--outcome", "ok"]) == 0
    assert cli.main(["--root", str(root), "item", "set", "wi-new", "status=bogus"]) == 1


def test_text_read_in_another_code_page_is_a_warning(tmp_path):
    """les-brain-ps51-script-bom: a script without a BOM, read by Windows PowerShell 5.1."""
    ddr = tmp_path / "records" / "ddr"
    ddr.mkdir(parents=True)
    said = "title: « Le thé, déjà prêt — l'été »\n"
    (ddr / "good.md").write_text(said, encoding="utf-8")
    (ddr / "quoted.md").write_text("the mark « \u00c3\u00a9 », quoted once\n", encoding="utf-8")
    (ddr / "bad.md").write_text("ok\n" + said.encode("utf-8").decode("cp1252", "replace"), encoding="utf-8")
    (warning,) = records.check(tmp_path)[1]
    assert warning.startswith("records/ddr/bad.md:2: 1 line(s) of UTF-8 text read in another code page")

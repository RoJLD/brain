"""wi-brain-tech-watch-rubric: broad feeds (WatchSignal props.rubric) scored by the local model, only the entries the
graph cannot place, one topic scored once, the quota best at or above the threshold kept, then matched; the history's
version 2 (its scores table) and the step up from version 1 (brain.watch; docs/watch.md). fixtures/watch/
ollama-chat.json is a real answer of Ollama's chat API."""

import json
import sqlite3
from pathlib import Path

import pytest
from brain import cli, net, watch

from research_graph.cli import main as rg_main

FIX = Path(__file__).parent / "fixtures" / "watch"
DEFAULT = Path(cli.__file__).parent / "templates" / "schemas" / "default.yaml"
CHAT = (FIX / "ollama-chat.json").read_bytes()
RUBRIC = "storage formats, graph databases and local-first sync; drop funding news"

SIGNALS = f"""\
- {{id: tech-store, type: Technology, status: active, title: The store, props: {{ring: adopt, kind: library}}}}
- {{id: watch-broad, type: WatchSignal, status: active, title: A broad feed,
   props: {{source: rss, feed: 'https://broad.example.org/rss', rubric: '{RUBRIC}', threshold: 6, quota: 2,
            action: propose-item}}}}
- {{id: watch-lib, type: WatchSignal, status: active, title: The library's releases,
   props: {{source: github-releases, repo: o/lib}}}}
"""
EDGES = "- {from: tech-store, to: watch-broad, type: watched_by}\n"
TITLES = {
    "https://broad.example.org/1": ("A new graph database for local-first apps", "2026-12-09T01:00:00Z"),
    "https://broad.example.org/2": ("A new graph database for local-first apps, part two", "2026-12-09T00:30:00Z"),
    "https://broad.example.org/3": ("Startup raises a Series B", "2026-12-09T03:00:00Z"),
    "https://broad.example.org/4": ("SQLite file format internals", "2026-12-09T04:00:00Z"),
    "https://broad.example.org/5": ("Sync engines compared", "2026-12-09T05:00:00Z"),
    "https://github.com/o/lib/releases/tag/3.0": ("o/lib 3.0 is out", "2026-12-09T06:00:00Z"),
}
SCORES = {"A new graph database for local-first apps": 9, "Startup raises a Series B": 1,
          "SQLite file format internals": 7, "Sync engines compared": 8}


def brain(*argv) -> int:
    return cli.main(list(argv))


@pytest.fixture
def lab(tmp_path, monkeypatch):
    root = tmp_path / "lab"
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(DEFAULT.read_text(encoding="utf-8").replace("{owner_line}", ""),
                                       encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text("- {id: wi-x, type: WorkItem, status: todo, title: X}\n",
                                               encoding="utf-8")
    assert rg_main(["--store", str(store), "layers", "add", "tech", "--write"]) == 0
    (store / "nodes" / "tech.yaml").write_text(SIGNALS, encoding="utf-8")
    (store / "edges" / "tech.yaml").write_text(EDGES, encoding="utf-8")
    (tmp_path / "projects.yaml").write_text(f"lab: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    monkeypatch.setenv("BRAIN_NOW", "2026-12-10T08:00:00Z")
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    monkeypatch.chdir(root)
    con = watch.connect(watch.db_path("lab"))
    entries = [{"url": u, "title": t, "published": p} for u, (t, p) in TITLES.items()]
    watch.store_entries(con, {"id": "watch-broad", "source": "rss"}, entries, "2026-12-09T08:00:00Z")
    con.close()
    asked = []

    def ask(model, rubric, entry):
        asked.append((model, entry["title"]))
        return SCORES[entry["title"]], f"about {entry['title'].split()[0].lower()}"
    monkeypatch.setitem(watch.score.__kwdefaults__, "ask", ask)
    return root, store, asked


def _out(capsys):
    return json.loads(capsys.readouterr().out)


def test_score_reads_only_what_the_graph_cannot_place_one_topic_once_and_keeps_the_quota(lab, capsys):
    root, store, asked = lab
    assert brain("watch", "score", "--json") == 0
    (row,) = _out(capsys)
    assert row["signal"] == "watch-broad" and row["status"] == "scored"
    assert [t for _, t in asked] == ["Sync engines compared", "SQLite file format internals",
                                     "Startup raises a Series B", "A new graph database for local-first apps"]
    assert {m for m, _ in asked} == {"qwen3:latest"}   # the default model
    assert row["scored"] == 4 and row["same_topic"] == 1 and row["kept"] == 2   # the release: placed by watch-lib
    assert "1 over the quota of 2" in row["line"]
    con = sqlite3.connect(watch.db_path("lab"))
    kept = dict(con.execute("SELECT e.title, s.kept FROM scores s JOIN entries e ON e.id = s.entry").fetchall())
    assert kept == {"A new graph database for local-first apps": 1, "Sync engines compared": 1,
                    "SQLite file format internals": 0, "Startup raises a Series B": 0,
                    "A new graph database for local-first apps, part two": 0}   # the same topic: its twin's score
    assert brain("watch", "score", "--json") == 0   # scored once: a second run asks nothing
    assert _out(capsys)[0]["scored"] == 0 and len(asked) == 4


def test_match_takes_the_kept_entries_of_a_broad_feed_only(lab, capsys):
    root, store, asked = lab
    assert brain("watch", "match", "--json") == 0
    assert [m for m in _out(capsys) if m["signal"] == "watch-broad"] == []   # not scored yet: nothing
    assert brain("watch", "score") == 0
    capsys.readouterr()
    assert brain("watch", "match", "--json") == 0
    broad = [m for m in _out(capsys) if m["signal"] == "watch-broad"]
    assert sorted(m["title"] for m in broad) == ["A new graph database for local-first apps", "Sync engines compared"]
    assert broad[0]["node"] == "tech-store" and broad[0]["why"].startswith("scored ")
    assert "/10 by qwen3:latest: about " in broad[0]["why"]


def test_a_model_down_or_answering_garbage_fails_its_signal_and_keeps_what_was_scored(lab, capsys, monkeypatch):
    calls = []

    def flaky(model, rubric, entry):
        calls.append(entry["title"])
        if len(calls) == 2:
            raise watch.WatchError("the model answered no score (JSONDecodeError)")
        return 8, "fine"
    monkeypatch.setitem(watch.score.__kwdefaults__, "ask", flaky)
    assert brain("watch", "score", "--json") == 1
    (row,) = _out(capsys)
    assert row["status"] == "failed" and "no score" in row["line"]
    con = sqlite3.connect(watch.db_path("lab"))
    assert con.execute("SELECT count(*) FROM scores").fetchone()[0] == 1   # the first one kept

    def down(model, rubric, entry):
        raise net.Unavailable("http:localhost", "http:localhost unavailable since 07:59 (refused); skipped until 08:04")
    monkeypatch.setitem(watch.score.__kwdefaults__, "ask", down)
    assert brain("watch", "score") == 1
    assert "skipped until 08:04" in capsys.readouterr().out


def test_a_model_host_off_the_machine_is_refused_unless_listed(lab, capsys, monkeypatch):
    root, store, asked = lab
    monkeypatch.setenv("OLLAMA_HOST", "https://models.example.org")
    assert brain("watch", "score", "--json") == 0
    (row,) = _out(capsys)
    assert row["status"] == "skipped" and "would leave it" in row["line"] and asked == []
    monkeypatch.setenv("OLLAMA_HOST", "127.0.0.1:11434")
    assert watch.ollama_url() == "http://127.0.0.1:11434" and watch._model_refused() == ""


def test_ask_model_reads_ollama_s_real_answer_and_refuses_garbage(monkeypatch):
    sent = []

    def post(url, body):
        sent.append((url, body))
        return CHAT
    score, why = watch.ask_model("qwen3:latest", RUBRIC, {"title": "Distributed SQLite clocks", "summary": ""},
                                 post=post)
    assert (score, why) == (7, "Addresses clock skew in distributed SQLite but lacks depth on local-first sync.")
    url, body = sent[0]
    assert url == "http://localhost:11434/api/chat"
    assert body["format"] == "json" and body["think"] is False and body["options"]["temperature"] == 0
    assert "Item title: Distributed SQLite clocks" in body["messages"][1]["content"]
    for bad in (b"<html>", b'{"message": {"content": "no json"}}', b'{"message": {"content": "{\\"score\\": 42}"}}'):
        with pytest.raises(watch.WatchError):
            watch.ask_model("m", RUBRIC, {"title": "t"}, post=lambda u, b, bad=bad: bad)


def test_a_version_1_history_steps_up_to_2_on_its_first_write_and_reads_before(tmp_path):
    path = tmp_path / "old.sqlite"
    con = sqlite3.connect(path)
    con.executescript(watch.SCHEMA.split("CREATE TABLE IF NOT EXISTS scores")[0])
    con.execute("PRAGMA user_version = 1")
    con.execute("INSERT INTO entries (url, url_key, title, source, signal, fetched) VALUES "
                "('https://a.example/x', 'a.example/x', 'x', 'rss', 's', '2026-12-01T00:00:00Z')")
    con.commit()
    con.close()
    ro = watch.connect(path, write=False)   # an older history reads as it is: no scores yet
    assert [e["scores"] for e in watch._entries(ro)] == [{}]
    ro.close()
    rw = watch.connect(path)
    assert rw.execute("PRAGMA user_version").fetchone()[0] == 2 and "scores" in watch._tables(rw)
    assert rw.execute("SELECT count(*) FROM entries").fetchone()[0] == 1   # the data kept
    rw.close()


@pytest.mark.parametrize("a, b, same", [("A new graph database for local-first apps",
                                         "A new graph database for local-first apps, part two", True),
                                        ("SQLite file format internals", "Sync engines compared", False),
                                        ("", "", False)])
def test_two_titles_are_one_topic_when_their_words_overlap(a, b, same):
    assert watch.same_topic(watch.words(a), watch.words(b)) is same


def test_rubric_props_are_read_and_bounded(lab):
    root, store, asked = lab
    sig = {s["id"]: s for s in watch.signals(store)}
    assert (sig["watch-broad"]["threshold"], sig["watch-broad"]["quota"], sig["watch-broad"]["model"]) == \
        (6, 2, "qwen3:latest")
    assert (sig["watch-lib"]["rubric"], sig["watch-lib"]["threshold"], sig["watch-lib"]["quota"]) == ("", 6, 10)
    assert watch._int("99", 6, 0, 10) == 10 and watch._int("x", 6, 0, 10) == 6


def test_list_shows_each_score_and_whether_it_was_kept(lab, capsys):
    assert brain("watch", "score") == 0
    capsys.readouterr()
    assert brain("watch", "list", "--signal", "watch-broad") == 0
    out = capsys.readouterr().out
    assert "watch-broad scored 9/10 by qwen3:latest, kept: about a" in out
    assert "watch-broad scored 1/10 by qwen3:latest, not kept: about startup" in out

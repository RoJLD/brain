"""wi-brain-tech-watch-sources: brain watch fetch from the arXiv API (three seconds between two of its calls),
Hacker News' search API and Hugging Face's models API into the same history, and their matches (brain.watch;
docs/watch.md). The payloads under fixtures/watch are real answers of these APIs, trimmed, people's names replaced."""

import json
import sqlite3
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from brain import cli, watch

from research_graph.cli import main as rg_main

FIX = Path(__file__).parent / "fixtures" / "watch"
DEFAULT = Path(cli.__file__).parent / "templates" / "schemas" / "default.yaml"
ARXIV_API = (FIX / "arxiv-api.atom").read_bytes()
HN = (FIX / "hn-search.json").read_bytes()
HF_MODELS = (FIX / "hf-models.json").read_bytes()
HF_MODEL = (FIX / "hf-model.json").read_bytes()

SIGNALS = """\
- {id: tech-store, type: Technology, status: active, title: The store, props: {ring: adopt, kind: library}}
- {id: rq-posters, type: ResearchQuestion, status: open, title: Posters in repositories, props: {problem: p}}
- {id: watch-arxiv-dl, type: WatchSignal, status: active, title: Digital libraries on arXiv,
   props: {source: arxiv, query: 'cat:cs.DL', action: library-record}}
- {id: watch-arxiv-ml, type: WatchSignal, status: active, title: Another arXiv query,
   props: {source: arxiv, query: 'all:"graph database"'}}
- {id: watch-hn-sqlite, type: WatchSignal, status: active, title: SQLite on Hacker News,
   props: {source: hn, query: sqlite, action: propose-item}}
- {id: watch-hf-google, type: WatchSignal, status: active, title: An organisation's new models,
   props: {source: huggingface, repo: google}}
- {id: watch-hf-gemma, type: WatchSignal, status: active, title: One model's changes,
   props: {source: huggingface, repo: google/gemma-3-1b-it, action: revisit-question}}
- {id: watch-by-author, type: WatchSignal, status: active, title: An author, props: {source: manual, authors: Bo Sample}}
"""
EDGES = """\
- {from: tech-store, to: watch-hn-sqlite, type: watched_by}
- {from: tech-store, to: watch-hf-gemma, type: watched_by}
- {from: rq-posters, to: watch-arxiv-dl, type: watched_by}
"""


def brain(*argv) -> int:
    return cli.main(list(argv))


class Resp:
    def __init__(self, body):
        self.body, self.headers = body, {"ETag": '"e"'}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=-1):
        return self.body[:n] if n >= 0 else self.body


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
    monkeypatch.chdir(root)
    calls, waits, clock = [], [], [100.0]

    def opener(req):
        calls.append(req.full_url)
        u = urlsplit(req.full_url)
        if u.hostname == "export.arxiv.org":
            return Resp(ARXIV_API)
        if u.hostname == "hn.algolia.com":
            return Resp(HN)
        if u.path.endswith("/google/gemma-3-1b-it"):
            return Resp(HF_MODEL)
        return Resp(HF_MODELS)

    def sleep(s):
        waits.append(round(s, 3))
        clock[0] += s
    monkeypatch.setattr(watch.fetch_feed, "__defaults__", ("", "", opener))
    monkeypatch.setattr(watch.fetch_json, "__defaults__", ("", "", opener))
    monkeypatch.setattr(watch, "_sleep", sleep)
    monkeypatch.setattr(watch, "_clock", lambda: clock[0])
    return root, store, calls, waits


def _out(capsys):
    return json.loads(capsys.readouterr().out)


# --- the parsers, on the APIs' real payloads -------------------------------------------------------------------------

def test_the_arxiv_api_answer_reads_with_its_abs_url_id_and_every_author():
    e = watch.parse_feed(ARXIV_API)
    assert [x["url"] for x in e] == ["https://arxiv.org/abs/2612.13588v1", "https://arxiv.org/abs/2612.13497v2"]
    assert e[0]["author"].startswith("Ada Example, Bo Sample, Cy Placeholder")
    assert e[0]["published"] == "2026-12-08T17:47:46Z"
    assert watch.ids_of(e[0]["url"]) == (None, "2612.13588")


def test_hacker_news_hits_read_at_the_url_they_link_with_points_and_comments():
    e = watch.parse_hn(HN)
    assert e[0]["url"] == "https://simonwillison.net/2026/Dec/9/dbshare-town/"
    assert e[0]["title"] == "Dbshare.town publishes SQLite databases via AT Protocol and Bluesky"
    assert e[0]["author"] == "ada_example" and e[0]["published"] == "2026-12-10T04:06:14Z"
    assert "8 points, 0 comments on Hacker News: https://news.ycombinator.com/item?id=50833349" == e[0]["summary"]
    ask = json.dumps({"hits": [{"objectID": "7", "title": "Ask HN: a question", "author": "a", "points": 1,
                                "created_at": "2026-12-10T00:00:00Z", "url": None}]}).encode()
    assert watch.parse_hn(ask)[0]["url"] == "https://news.ycombinator.com/item?id=7"


def test_hugging_face_lists_new_models_and_one_model_at_its_commit():
    models = watch.parse_hf(HF_MODELS)
    assert [m["url"] for m in models] == ["https://huggingface.co/google/magenta-realtime-3",
                                          "https://huggingface.co/google/medgemma-2-26B-A4B-it"]
    assert models[0]["published"] == "2026-12-07T16:20:48Z" and models[0]["author"] == "google"
    assert "arxiv:" not in models[1]["summary"]
    (one,) = watch.parse_hf(HF_MODEL)
    assert one["url"] == "https://huggingface.co/google/gemma-3-1b-it/commit/dcc83ea841ab6100d6b47a070329e1ba4cf78752"
    assert one["title"] == "google/gemma-3-1b-it updated (dcc83ea)" and one["published"] == "2025-04-04T13:12:40Z"


@pytest.mark.parametrize("parse, payload", [(watch.parse_hn, b"<html>a challenge</html>"),
                                            (watch.parse_hn, b'{"message": "rate limited"}'),
                                            (watch.parse_hf, b"\xff\xfe"), (watch.parse_hf, b'"a string"')])
def test_an_api_answering_garbage_is_a_watch_error(parse, payload):
    with pytest.raises(watch.WatchError):
        parse(payload)


# --- the URLs each signal reads --------------------------------------------------------------------------------------

def _sig(**props):
    base = {"id": "watch-s", "source": "", "repo": "", "feed": "", "query": ""}
    return {**base, **props}


def test_each_source_reads_its_api_url_and_says_what_it_lacks():
    a = urlsplit(watch.source_url(_sig(source="arxiv", query='all:"graph db"')))
    assert a.hostname == "export.arxiv.org" and parse_qs(a.query) == {
        "search_query": ['all:"graph db"'], "sortBy": ["submittedDate"], "sortOrder": ["descending"],
        "max_results": ["30"]}
    h = urlsplit(watch.source_url(_sig(source="hn", query="sqlite wal")))
    assert h.hostname == "hn.algolia.com" and parse_qs(h.query)["query"] == ["sqlite wal"]
    assert watch.source_url(_sig(source="huggingface", repo="google/gemma-3-1b-it")) == \
        "https://huggingface.co/api/models/google/gemma-3-1b-it"
    assert parse_qs(urlsplit(watch.source_url(_sig(source="huggingface", repo="google"))).query)["author"] == \
        ["google"]
    assert parse_qs(urlsplit(watch.source_url(_sig(source="huggingface", query="rerank"))).query)["search"] == \
        ["rerank"]
    for sig, why in ((_sig(source="arxiv"), "no query"), (_sig(source="hn"), "no query"),
                     (_sig(source="huggingface"), "no repo"), (_sig(source="huggingface", repo="a/b/c"), "org/model"),
                     (_sig(source="github-releases"), "no repo"), (_sig(source="rss"), "no feed")):
        with pytest.raises(watch.WatchError, match=why):
            watch.source_url(sig)


# --- fetch and match -------------------------------------------------------------------------------------------------

def test_fetch_spaces_the_arxiv_calls_and_stores_every_source(lab, capsys):
    root, store, calls, waits = lab
    assert brain("watch", "fetch", "--json") == 0
    rows = {r["signal"]: r for r in _out(capsys)}
    assert {k: r["status"] for k, r in rows.items()} == {
        "watch-arxiv-dl": "fetched", "watch-arxiv-ml": "fetched", "watch-by-author": "skipped",
        "watch-hf-gemma": "fetched", "watch-hf-google": "fetched", "watch-hn-sqlite": "fetched"}
    assert waits == [3.0]   # two arXiv calls in one run: three seconds between them, no wait before the first
    assert rows["watch-arxiv-dl"]["new"] == 2 and rows["watch-arxiv-ml"]["seen"] == 2   # the same two papers
    assert rows["watch-hn-sqlite"]["new"] == 2 and rows["watch-hf-google"]["new"] == 2
    assert sum(1 for c in calls if "export.arxiv.org" in c) == 2
    con = sqlite3.connect(watch.db_path("lab"))
    assert con.execute("SELECT count(*) FROM entries WHERE arxiv IS NOT NULL").fetchone()[0] == 2
    assert con.execute("SELECT count(*) FROM sightings WHERE signal = 'watch-arxiv-ml'").fetchone()[0] == 2


def test_a_server_query_owns_its_entries_and_a_hf_repo_is_named_by_its_url(lab, capsys):
    root, store, calls, waits = lab
    assert brain("watch", "fetch") == 0
    capsys.readouterr()
    assert brain("watch", "match", "--json") == 0
    plan = _out(capsys)
    by = {}
    for m in plan:
        by.setdefault(m["signal"], []).append(m)
    assert {m["why"] for m in by["watch-arxiv-dl"]} == {"fetched for it, its query: cat:cs.DL"}
    assert {m["node"] for m in by["watch-arxiv-dl"]} == {"rq-posters"}
    assert len(by["watch-arxiv-ml"]) == 2   # it fetched them too
    assert len(by["watch-hn-sqlite"]) == 2 and by["watch-hn-sqlite"][0]["node"] == "tech-store"
    # the organisation's signal claims its own models and the one model's commit page, never a bare word
    google = {m["url"] for m in by["watch-hf-google"]}
    assert "https://huggingface.co/google/gemma-3-1b-it/commit/dcc83ea841ab6100d6b47a070329e1ba4cf78752" in google
    assert len(google) == 3
    assert {m["why"] for m in by["watch-by-author"]} == {"by Bo Sample"}   # one of several authors
    assert {m["url"] for m in by["watch-by-author"]} <= {"https://arxiv.org/abs/2612.13588v1",
                                                         "https://arxiv.org/abs/2612.13497v2"}
    sig = {"id": "watch-hf-google", "source": "huggingface", "repo": "google", "query": "", "terms": [],
           "authors": []}
    other = {"signal": "x", "signals": {"x"}, "title": "Google ships a model", "summary": "", "author": "",
             "url": "https://example.org/google-news"}
    assert watch.why(sig, other) == ""


def test_apply_on_the_new_sources_writes_the_graph(lab, capsys):
    root, store, calls, waits = lab
    from brain import graph
    assert brain("watch", "fetch") == 0
    capsys.readouterr()
    assert brain("watch", "match", "--apply", "--json") == 0
    done = _out(capsys)
    outcomes = {(m["signal"], m["url"]): m["outcome"] for m in done}
    assert any(o.startswith("proposed wi-watch-dbshare-town") for (s, _), o in outcomes.items()
               if s == "watch-hn-sqlite")
    tech = graph.node_index(store)["tech-store"][1]
    assert "google/gemma-3-1b-it updated (dcc83ea)" in tech["props"]["open"] and tech["status"] == "active"
    assert all(o.startswith("waits for brain library") for (s, _), o in outcomes.items() if s == "watch-arxiv-dl")


def test_the_egress_guard_judges_each_api_url(lab, capsys, monkeypatch):
    from brain import egress
    seen = []

    def check(tool, inp, cwd, cfg=None):
        seen.append(inp["url"])
        return ("content", "refused", None) if "algolia" in inp["url"] else None
    monkeypatch.setattr(egress, "check_tool", check)
    root, store, calls, waits = lab
    assert brain("watch", "fetch", "--json") == 0
    rows = {r["signal"]: r for r in _out(capsys)}
    assert rows["watch-hn-sqlite"]["status"] == "skipped" and not any("algolia" in c for c in calls)
    assert any(u.startswith("https://export.arxiv.org/api/query?search_query=cat%3Acs.DL") for u in seen)


def test_an_atom_entry_is_dated_by_its_publication_not_its_update():
    (e, _) = watch.parse_feed(ARXIV_API)[:2]
    assert e["published"] == "2026-12-08T17:47:46Z"
    swapped = (b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><updated>2026-12-09T00:00:00Z</updated>'
               b'<published>2024-01-02T00:00:00Z</published><link href="https://a.example/x"/><title>t</title>'
               b"</entry></feed>")
    assert watch.parse_feed(swapped)[0]["published"] == "2024-01-02T00:00:00Z"


def test_a_hugging_face_error_object_is_a_failure_not_zero_models():
    with pytest.raises(watch.WatchError, match="Repository not found"):
        watch.parse_hf(b'{"error": "Repository not found"}')


def test_a_tracked_author_written_last_name_first_matches_whole():
    sig = {"id": "watch-a", "source": "manual", "repo": "", "query": "", "terms": [], "authors": ["Doe, Jane"]}
    entry = {"signal": "x", "signals": {"x"}, "title": "t", "summary": "", "url": "https://a.example/p",
             "author": "Doe, Jane"}
    assert watch.why(sig, entry) == "by Doe, Jane"


def test_an_arxiv_call_that_fails_is_not_retried_inside_its_three_seconds(monkeypatch):
    import urllib.error

    from brain import net
    calls = []

    def busy(req):
        calls.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 503, "busy", {}, None)
    monkeypatch.setattr(net, "_sleep", lambda s: None)
    with pytest.raises(watch.WatchError, match="HTTP 503"):
        watch.fetch_feed("https://export.arxiv.org/api/query?search_query=x", opener=busy)
    assert len(calls) == 1
    calls.clear()
    with pytest.raises(watch.WatchError, match="HTTP 503"):
        watch.fetch_feed("https://feeds.example.org/rss", opener=busy)
    assert len(calls) == 1 + net.RETRIES   # another host keeps the helper's retries

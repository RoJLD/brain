"""wi-brain-tech-watch: brain watch fetch (GitHub releases through gh api, RSS or Atom feeds) into a project's SQLite
history deduplicated by URL, DOI and arXiv id; brain watch match attaching entries to the nodes that watch them,
without a model, and applying each signal's action (brain.watch; docs/watch.md). The payloads under
fixtures/watch are real answers of the sources, trimmed."""

import json
import sqlite3
import subprocess
import urllib.error
from pathlib import Path

import pytest
from brain import cli, graph, net, watch

from research_graph.cli import main as rg_main

FIX = Path(__file__).parent / "fixtures" / "watch"
DEFAULT = Path(cli.__file__).parent / "templates" / "schemas" / "default.yaml"
RELEASES = (FIX / "github-releases.json").read_text(encoding="utf-8")
ATOM = (FIX / "github-releases.atom").read_bytes()
PEPS = (FIX / "peps.rss").read_bytes()
ARXIV = (FIX / "arxiv.rss").read_bytes()


def brain(*argv) -> int:
    return cli.main(list(argv))


def _store(root: Path) -> Path:
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(DEFAULT.read_text(encoding="utf-8").replace("{owner_line}", ""),
                                       encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text("- {id: wi-bench, type: WorkItem, status: todo, title: Bench it}\n",
                                               encoding="utf-8")
    assert rg_main(["--store", str(store), "layers", "add", "tech", "--write"]) == 0
    return store


SIGNALS = """\
- {id: tech-cli-lib, type: Technology, status: active, title: The CLI library, props: {ring: adopt, kind: library}}
- {id: rq-async-c-api, type: ResearchQuestion, status: open, title: Async in the C API, props: {problem: coroutines}}
- {id: watch-click-releases, type: WatchSignal, status: active, title: Click's releases,
   props: {source: github-releases, repo: pallets/click, action: revisit-question}}
- {id: watch-click-atom, type: WatchSignal, status: active, title: Click's release feed,
   props: {source: rss, feed: 'https://github.com/pallets/click/releases.atom', action: digest-only}}
- {id: watch-peps, type: WatchSignal, status: active, title: New PEPs about the C API,
   props: {source: rss, feed: 'https://peps.python.org/peps.rss', query: '"C API"', action: propose-item}}
- {id: watch-arxiv-dl, type: WatchSignal, status: active, title: Digital libraries,
   props: {source: rss, feed: 'https://rss.arxiv.org/rss/cs.DL', authors: 'Eve Fixture', action: library-record}}
- {id: watch-hf, type: WatchSignal, status: active, title: A model family, props: {source: huggingface, repo: google/gemma-3-1b-it}}
- {id: watch-old, type: WatchSignal, status: retired, title: Retired, props: {source: rss, feed: 'https://a.example'}}
"""
EDGES = """\
- {from: tech-cli-lib, to: watch-click-releases, type: watched_by}
- {from: tech-cli-lib, to: watch-click-atom, type: watched_by}
- {from: rq-async-c-api, to: watch-peps, type: watched_by}
"""
HF_MODEL = (FIX / "hf-model.json").read_bytes()
FEEDS = {"https://github.com/pallets/click/releases.atom": ATOM, "https://peps.python.org/peps.rss": PEPS,
         "https://huggingface.co/api/models/google/gemma-3-1b-it": HF_MODEL,
         "https://rss.arxiv.org/rss/cs.DL": ARXIV}


@pytest.fixture
def lab(tmp_path, monkeypatch):
    """Two registered projects, lab (with the signals) and other (an empty tech layer), and fake sources."""
    roots = {}
    for name in ("lab", "other"):
        root = tmp_path / name
        store = _store(root)
        roots[name] = (root, store)
    store = roots["lab"][1]
    (store / "nodes" / "tech.yaml").write_text(SIGNALS, encoding="utf-8")
    (store / "edges" / "tech.yaml").write_text(EDGES, encoding="utf-8")
    (tmp_path / "projects.yaml").write_text(
        "".join(f"{n}: {{root: {r.as_posix()}}}\n" for n, (r, _) in roots.items()), encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    monkeypatch.setenv("BRAIN_NOW", "2026-12-09T08:00:00Z")
    calls = {"gh": [], "http": []}

    def gh(argv):
        calls["gh"].append(argv)
        return subprocess.CompletedProcess(argv, 0, RELEASES, "")

    class Resp:
        def __init__(self, body, headers):
            self.body, self.headers = body, headers

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n=-1):
            return self.body[:n] if n >= 0 else self.body

    def opener(req):
        calls["http"].append((req.full_url, dict(req.header_items())))
        return Resp(FEEDS[req.full_url], {"ETag": '"v1"', "Last-Modified": "Wed, 09 Dec 2026 05:00:00 GMT"})

    monkeypatch.setattr(watch, "_gh", gh)
    monkeypatch.setattr(watch, "_open", opener)
    monkeypatch.setattr(watch.fetch_releases, "__defaults__", (gh,))
    monkeypatch.setattr(watch.fetch_feed, "__defaults__", ("", "", opener))
    monkeypatch.setattr(watch.fetch_json, "__defaults__", ("", "", opener))
    monkeypatch.chdir(roots["lab"][0])
    return roots, calls


def _rows(out: str) -> list[dict]:
    return json.loads(out)


# --- the parsers, on the sources' real payloads ----------------------------------------------------------------------

def test_the_parsers_read_rss_atom_and_gh_api_releases():
    peps = watch.parse_feed(PEPS)
    assert [e["url"] for e in peps] == ["https://peps.python.org/pep-8108/", "https://peps.python.org/pep-0852/"]
    assert peps[0]["published"] == "2026-11-09T00:00:00Z" and peps[0]["author"] == "Ada Example"
    atom = watch.parse_feed(ATOM)
    assert atom[0]["url"] == "https://github.com/pallets/click/releases/tag/8.5.1"
    assert atom[0]["summary"].startswith("This is the Click 8.5.1 fix release") and "<p>" not in atom[0]["summary"]
    arxiv = watch.parse_feed(ARXIV)
    assert arxiv[1]["author"] == "Eve Fixture" and arxiv[0]["published"] == "2026-12-09T05:00:00Z"
    rel = watch.parse_releases("pallets/click", RELEASES)
    assert [r["title"] for r in rel] == ["pallets/click 8.5.1", "pallets/click 8.5.0"]
    assert rel[0]["url"] == atom[0]["url"]   # the same release by two sources: one entry in the history


@pytest.mark.parametrize("data, why", [
    (b"<html><body>a login page</body></html>", "not RSS or Atom"),
    (b"\x00\xff garbage", "not XML"),
    (b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]><rss><channel/></rss>',
     "declares entities"),
])
def test_a_feed_that_is_not_one_or_declares_entities_is_refused(data, why):
    with pytest.raises(watch.WatchError, match=why):
        watch.parse_feed(data)


@pytest.mark.parametrize("payload", ["not json", '{"message": "Not Found"}'])
def test_gh_api_garbage_is_a_watch_error(payload):
    with pytest.raises(watch.WatchError):
        watch.parse_releases("pallets/click", payload)


def test_url_key_folds_scheme_host_port_tracking_and_slash():
    k = watch.url_key("https://peps.python.org/pep-8108/")
    for same in ("http://PEPS.python.org/pep-8108", "https://www.peps.python.org:443/pep-8108/?utm_source=rss#top",
                 "https://peps.python.org/pep-8108?fbclid=1"):
        assert watch.url_key(same) == k
    assert watch.url_key("https://peps.python.org/pep-8108/?page=2") != k
    assert watch.ids_of("https://arxiv.org/pdf/2612.11746v3") == (None, "2612.11746")
    assert watch.ids_of("https://doi.org/10.1000/ABC.1)")[0] == "10.1000/abc.1"


def test_terms_keep_a_quoted_phrase_and_survive_an_unclosed_quote():
    assert watch.terms('"C API" async') == ["c api", "async"]
    assert watch.terms('"C API') == ['"c', "api"]


# --- fetch -----------------------------------------------------------------------------------------------------------

def test_fetch_stores_each_signal_once_deduplicated_and_skips_the_others(lab, capsys):
    roots, calls = lab
    assert brain("watch", "fetch", "--json") == 0
    rows = {r["signal"]: r for r in _rows(capsys.readouterr().out)}
    assert set(rows) == {"watch-arxiv-dl", "watch-click-atom", "watch-click-releases", "watch-hf", "watch-peps"}
    assert rows["watch-hf"]["new"] == 1   # the model at its current revision
    assert rows["watch-arxiv-dl"]["new"] == 2 and rows["watch-peps"]["new"] == 2
    # the Atom feed and gh api name the same two releases: whichever comes first stores them, the other sees them
    assert rows["watch-click-atom"]["new"] + rows["watch-click-releases"]["new"] == 2
    assert rows["watch-click-atom"]["seen"] + rows["watch-click-releases"]["seen"] == 2
    assert calls["gh"][0][-1] == "repos/pallets/click/releases?per_page=30"
    con = sqlite3.connect(watch.db_path("lab"))
    assert con.execute("SELECT count(*) FROM entries").fetchone()[0] == 7
    assert con.execute("PRAGMA user_version").fetchone()[0] == watch.VERSION
    assert con.execute("SELECT arxiv FROM entries WHERE arxiv IS NOT NULL ORDER BY arxiv").fetchall() == \
        [("2612.11746",), ("2612.11795",)]


def test_a_second_fetch_waits_an_hour_sends_the_etag_back_and_reads_a_304_as_unchanged(lab, capsys, monkeypatch):
    roots, calls = lab
    assert brain("watch", "fetch") == 0
    capsys.readouterr()
    assert brain("watch", "fetch", "--json") == 0
    assert {r["status"] for r in _rows(capsys.readouterr().out) if r["source"] != "huggingface"} == {"waiting"}

    def not_modified(req):
        calls["http"].append((req.full_url, dict(req.header_items())))
        raise urllib.error.HTTPError(req.full_url, 304, "Not Modified", {}, None)
    monkeypatch.setattr(watch.fetch_feed, "__defaults__", ("", "", not_modified))
    assert brain("watch", "fetch", "--signal", "watch-peps", "--force", "--json") == 0
    (row,) = _rows(capsys.readouterr().out)
    assert row["status"] == "unchanged"
    headers = calls["http"][-1][1]
    assert headers.get("If-none-match") == '"v1"' and headers.get("If-modified-since")
    assert "brain-watch" in headers.get("User-agent", "")


def test_a_source_down_slow_or_answering_garbage_fails_its_signal_only(lab, capsys, monkeypatch):
    roots, calls = lab

    def slow(argv):
        raise subprocess.TimeoutExpired(argv, 30)
    monkeypatch.setattr(watch.fetch_releases, "__defaults__", (slow,))

    def garbage(req):
        return type("R", (), {"__enter__": lambda s: s, "__exit__": lambda s, *a: False,
                              "read": lambda s, n=-1: b"<html>a challenge page</html>", "headers": {}})()
    monkeypatch.setattr(watch.fetch_feed, "__defaults__", ("", "", garbage))
    assert brain("watch", "fetch", "--json") == 0
    rows = {r["signal"]: r for r in _rows(capsys.readouterr().out)}
    assert rows["watch-click-releases"]["status"] == "failed"
    assert rows["watch-peps"]["status"] == "failed" and "not RSS or Atom" in rows["watch-peps"]["line"]
    # a failed run is tried again at once, never held back by the hour
    monkeypatch.setattr(watch.fetch_releases, "__defaults__", (lambda argv: subprocess.CompletedProcess(
        argv, 1, "", "gh: Not Found (HTTP 404)\n"),))
    assert brain("watch", "fetch", "--signal", "watch-click-releases", "--json") == 1
    (row,) = _rows(capsys.readouterr().out)
    assert row["status"] == "failed" and "exit 1: gh: Not Found" in row["line"]


def test_a_service_whose_breaker_is_open_is_skipped_in_one_line(lab, capsys, monkeypatch):
    def down(argv):
        raise net.Unavailable("gh:api", "gh:api unavailable since 07:55 (timed out); skipped until 08:00")
    monkeypatch.setattr(watch.fetch_releases, "__defaults__", (down,))
    assert brain("watch", "fetch", "--signal", "watch-click-releases") == 1
    assert "skipped until 08:00" in capsys.readouterr().out


def test_a_signal_s_entries_are_written_whole_or_not_at_all(lab):
    roots, _ = lab
    sig = {"id": "watch-x", "source": "rss"}
    con = watch.connect(watch.db_path("lab"))
    good = {"url": "https://a.example/1", "title": "one"}
    with pytest.raises(KeyError):
        watch.store_entries(con, sig, [good, {"url": "https://a.example/2"}], "2026-12-09T08:00:00Z")
    assert con.execute("SELECT count(*) FROM entries").fetchone()[0] == 0
    assert watch.store_entries(con, sig, [good, good], "2026-12-09T08:00:00Z") == (1, 1)
    con.close()


def test_each_project_keeps_its_own_history(lab, capsys):
    roots, _ = lab
    assert brain("watch", "fetch") == 0
    capsys.readouterr()
    assert brain("--project", "other", "watch", "list", "--json") == 0
    assert _rows(capsys.readouterr().out)["entries"] == []
    assert brain("--project", "other", "watch", "fetch", "--json") == 0
    assert _rows(capsys.readouterr().out) == []
    assert watch.db_path("other") != watch.db_path("lab")
    con = sqlite3.connect(watch.db_path("other"))
    assert con.execute("SELECT count(*) FROM entries").fetchone()[0] == 0


def test_a_history_of_a_newer_engine_is_read_only(lab, capsys):
    path = watch.db_path("lab")
    path.parent.mkdir(parents=True)
    con = sqlite3.connect(path)
    con.executescript(watch.SCHEMA)
    con.execute(f"PRAGMA user_version = {watch.VERSION + 1}")
    con.commit()
    con.close()
    assert brain("watch", "list") == 0
    assert brain("watch", "fetch") == 1
    assert f"written by a newer brain (v {watch.VERSION + 1}" in capsys.readouterr().err


def test_a_file_that_is_not_sqlite_is_named_not_overwritten(lab, capsys):
    path = watch.db_path("lab")
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not a database at all" * 100)
    assert brain("watch", "fetch") == 1
    assert "not a watch history" in capsys.readouterr().err
    assert path.read_bytes().startswith(b"not a database")


def test_the_egress_guard_refuses_a_url_carrying_private_content(lab, capsys, monkeypatch, tmp_path):
    from brain import egress
    seen = []

    def check(tool, inp, cwd, cfg=None):
        seen.append((tool, inp["url"]))
        return ("content", "WebFetch to web:peps.python.org carries the brain's private content", None) \
            if "peps" in inp["url"] else None
    monkeypatch.setattr(egress, "check_tool", check)
    assert brain("watch", "fetch", "--json") == 0
    rows = {r["signal"]: r for r in _rows(capsys.readouterr().out)}
    assert rows["watch-peps"]["status"] == "skipped" and "the egress guard" in rows["watch-peps"]["line"]
    assert ("WebFetch", "https://api.github.com/repos/pallets/click/releases") in seen
    assert rows["watch-arxiv-dl"]["status"] == "fetched"


def test_the_egress_guard_on_for_real_finds_a_secret_in_a_feed_url(lab, monkeypatch, tmp_path):
    cfg = json.loads(Path(__import__("os").environ["BRAIN_CONFIG"]).read_text(encoding="utf-8"))
    cfg.setdefault("guards", {})["egress"] = {"on": True, "mode": "refuse"}
    f = tmp_path / "config.json"
    f.write_text(json.dumps(cfg), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(f))
    token = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
    assert watch._egress(f"https://feeds.example.org/rss?token={token}", ".")
    assert watch._egress("https://peps.python.org/peps.rss", ".") == ""


# --- match and its actions -------------------------------------------------------------------------------------------

def test_match_is_a_plan_then_apply_records_and_applies_each_action(lab, capsys):
    roots, _ = lab
    root, store = roots["lab"]
    assert brain("watch", "fetch") == 0
    capsys.readouterr()
    assert brain("watch", "match", "--json") == 0
    plan = _rows(capsys.readouterr().out)
    pairs = {(m["signal"], m["node"], m["url"]) for m in plan}
    click = "https://github.com/pallets/click/releases/tag/8.5.1"
    assert ("watch-click-releases", "tech-cli-lib", click) in pairs and ("watch-click-atom", "tech-cli-lib", click) \
        in pairs   # fetched for one, naming the other's repo: both
    peps = [m for m in plan if m["signal"] == "watch-peps"]
    assert [m["url"] for m in peps] == ["https://peps.python.org/pep-0852/"]   # its terms: "C API" only
    assert peps[0]["node"] == "rq-async-c-api"
    arxiv = [m for m in plan if m["signal"] == "watch-arxiv-dl"]
    assert len(arxiv) == 2 and arxiv[0]["node"] == "watch-arxiv-dl"   # no watcher: the signal itself
    con = sqlite3.connect(watch.db_path("lab"))
    assert con.execute("SELECT count(*) FROM matches").fetchone()[0] == 0   # a plan writes nothing
    con.close()
    before = (store / "nodes" / "work.yaml").read_text(encoding="utf-8")

    assert brain("watch", "match", "--apply", "--json") == 0
    done = _rows(capsys.readouterr().out)
    outcomes = {(m["signal"], m["url"]): m["outcome"] for m in done}
    proposed = outcomes[("watch-peps", "https://peps.python.org/pep-0852/")]
    assert proposed.startswith("proposed wi-watch-pep-852-asynchronous-functions-in-the-c-")
    nid = proposed.split()[1]
    node = graph.node_index(store)[nid][1]
    assert node["type"] == "WorkItem" and node["status"] == "todo"
    assert node["props"]["watch_url"] == "https://peps.python.org/pep-0852/" and node["props"]["watched"] == \
        "rq-async-c-api" and node["props"]["idea"].startswith("brain watch, 2026-12-09: watch-peps matched")
    assert (store / "nodes" / "work.yaml").read_text(encoding="utf-8") != before
    tech = graph.node_index(store)["tech-cli-lib"][1]
    assert "does it reopen tech-cli-lib? evidence, not a switch" in tech["props"]["open"]
    assert tech["status"] == "active" and tech["props"]["ring"] == "adopt"   # never a status or ring change
    assert outcomes[("watch-arxiv-dl", "https://arxiv.org/abs/2612.11795")].startswith("waits for brain library")
    assert outcomes[("watch-click-atom", click)] == "kept for the digest"
    applied = [m for m in done if m["signal"] == "watch-click-releases"]
    assert [m["outcome"] for m in applied].count(f"props.open set on tech-cli-lib") == 1   # the second keeps the first
    assert any("has a question open already" in m["outcome"] for m in applied)

    assert brain("watch", "match", "--json") == 0
    assert _rows(capsys.readouterr().out) == []   # recorded: nothing new, nothing applied twice
    assert brain("watch", "list", "--signal", "watch-peps") == 0
    out = capsys.readouterr().out
    assert "PEP 852" in out and "-> rq-async-c-api [propose-item] its terms: c api" not in out
    assert "fetched for it, its terms: c api: proposed wi-watch-" in out
    capsys.readouterr()
    assert rg_main(["--store", str(store), "--repo-root", str(root), "check"]) in (0, 1)
    assert nid not in capsys.readouterr().out   # the proposed item passes the store's check


def test_an_author_tracked_and_an_unknown_action_match_and_keep_for_the_digest(lab, capsys):
    roots, _ = lab
    root, store = roots["lab"]
    with (store / "nodes" / "tech.yaml").open("a", encoding="utf-8") as f:
        f.write("- {id: watch-by-author, type: WatchSignal, status: active, title: An author's papers,\n"
                "   props: {source: manual, authors: [Eve Fixture], action: ping-me}}\n")
    assert brain("watch", "fetch") == 0
    capsys.readouterr()
    assert brain("watch", "match", "--apply", "--json") == 0
    mine = [m for m in _rows(capsys.readouterr().out) if m["signal"] == "watch-by-author"]
    assert [(m["url"], m["why"], m["outcome"]) for m in mine] == [
        ("https://arxiv.org/abs/2612.11795", "by Eve Fixture", "kept for the digest")]
    assert brain("watch") == 0
    out = capsys.readouterr().out
    assert "watch-by-author  manual -  -> ping-me (other)" in out and "watch-old" not in out


def test_signals_without_the_tech_layer_say_how_to_add_it(tmp_path, monkeypatch, capsys):
    root = tmp_path / "bare"
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "schema.yaml").write_text(DEFAULT.read_text(encoding="utf-8").replace("{owner_line}", ""),
                                       encoding="utf-8")
    (tmp_path / "projects.yaml").write_text(f"bare: {{root: {root.as_posix()}}}\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(tmp_path / "projects.yaml"))
    monkeypatch.chdir(root)
    assert brain("watch") == 1
    assert "layers add tech" in capsys.readouterr().err


def test_the_usage_lines_pass_the_real_parser():
    parser = cli.build_parser()
    for argv in (["watch"], ["watch", "--json"], ["watch", "signals", "--json"],
                 ["watch", "fetch", "--signal", "watch-a", "--signal", "watch-b", "--force", "--json"],
                 ["watch", "match", "--apply", "--json"], ["watch", "list", "--signal", "s", "--days", "7",
                                                          "--limit", "5", "--json"],
                 ["watch", "--project", "lab", "fetch"]):
        parser.parse_args(argv)


def test_a_title_with_quotes_newlines_and_markup_round_trips_into_the_graph(lab, capsys, monkeypatch):
    roots, _ = lab
    root, store = roots["lab"]
    title = 'PEP 999: "C API" it\'s 100% $HOME: a # b &amp; <c>'
    rss = (b'<?xml version="1.0"?><rss version="2.0"><channel><title>t</title><item><title>'
           + title.replace("&amp;", "&amp;amp;").replace("<c>", "&lt;c&gt;").encode()
           + b'\nsecond line</title><link>https://peps.python.org/pep-0999/</link>'
           b"<description>x</description></item></channel></rss>")
    FEEDS["https://peps.python.org/peps.rss"] = rss
    try:
        assert brain("watch", "fetch", "--signal", "watch-peps") == 0
        capsys.readouterr()
        assert brain("watch", "match", "--apply", "--json") == 0
        (m,) = [m for m in _rows(capsys.readouterr().out) if m["signal"] == "watch-peps"]
    finally:
        FEEDS["https://peps.python.org/peps.rss"] = PEPS
    nid = m["outcome"].split()[1]
    node = graph.node_index(store)[nid][1]
    assert node["title"] == 'Look at: PEP 999: "C API" it\'s 100% $HOME: a # b &amp; second line'
    assert node["props"]["watch_url"] == "https://peps.python.org/pep-0999/"


def test_an_empty_history_file_reads_as_no_history(lab, capsys):
    path = watch.db_path("lab")
    path.parent.mkdir(parents=True)
    sqlite3.connect(path).close()
    assert brain("watch", "match", "--json") == 0
    assert _rows(capsys.readouterr().out) == []
    assert brain("watch", "fetch", "--signal", "watch-peps") == 0


def test_every_signal_that_fetched_an_entry_owns_it_whatever_came_first(lab, capsys):
    roots, _ = lab
    # the releases signal first: the Atom signal (no repo, no query) only sees the two releases, yet owns them too
    assert brain("watch", "fetch", "--signal", "watch-click-releases") == 0
    assert brain("watch", "fetch", "--signal", "watch-click-atom", "--json") == 0
    out = capsys.readouterr().out
    assert '"seen": 2' in out
    assert brain("watch", "match", "--json") == 0
    atom = [m for m in _rows(capsys.readouterr().out) if m["signal"] == "watch-click-atom"]
    assert len(atom) == 2 and {m["why"] for m in atom} == {"fetched for it"}


def test_a_summary_citing_a_paper_is_not_that_paper(lab):
    roots, _ = lab
    con = watch.connect(watch.db_path("lab"))
    post = {"url": "https://blog.example.org/a-post", "title": "A post",
            "summary": "about https://arxiv.org/abs/2612.11746 and doi 10.1000/xyz"}
    paper = {"url": "https://arxiv.org/abs/2612.11746v2", "title": "The paper"}
    assert watch.store_entries(con, {"id": "watch-a", "source": "rss"}, [post, paper], "2026-12-09T08:00:00Z") == \
        (2, 0)
    con.close()


@pytest.mark.parametrize("url, hit", [("https://github.com/pallets/click/releases/tag/8.5.1", True),
                                      ("https://github.com/pallets/clickhouse/releases/tag/1.0", False),
                                      ("https://github.com/pallets/click-extra/releases/tag/1.0", False),
                                      ("https://github.com/pallets/click.js", False),
                                      ("https://example.org/notes", False)])
def test_a_repo_is_named_whole_never_as_a_prefix(url, hit):
    sig = {"id": "watch-r", "source": "github-releases", "repo": "pallets/click", "query": "", "terms": [],
           "authors": []}
    entry = {"signal": "watch-other", "signals": {"watch-other"}, "title": "t", "summary": "", "url": url,
             "author": ""}
    assert bool(watch.why(sig, entry)) is hit


def test_a_connection_cut_mid_body_fails_its_signal_only(lab, capsys, monkeypatch):
    import http.client

    def cut(url, etag="", modified=""):
        raise http.client.IncompleteRead(b"<rss", 100)
    monkeypatch.setitem(watch.fetch.__kwdefaults__, "feed", cut)
    assert brain("watch", "fetch", "--json") == 0
    rows = {r["signal"]: r for r in _rows(capsys.readouterr().out)}
    assert rows["watch-peps"]["status"] == "failed" and rows["watch-click-releases"]["status"] == "fetched"


def test_list_refuses_days_below_one(lab, capsys):
    assert brain("watch", "list", "--days", "0") == 2
    assert "1 or more" in capsys.readouterr().err

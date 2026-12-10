"""wi-brain-tech-watch-digest: the digest's technology watch section, the window's entries of brain watch's history
by the node their matches reached (brain.digest, brain.watch.window; docs/watch.md)."""

from brain import digest, resume, watch
from test_digest import NOW, TODAY, _project


def _history(project: str) -> None:
    """Four entries: three fetched in the window (one matched to two nodes by two signals, one matched once, one not
    matched yet), one fetched before it."""
    con = watch.connect(watch.db_path(project))
    rss = {"id": "watch-feed", "source": "rss"}
    rel = {"id": "watch-rel", "source": "github-releases"}
    watch.store_entries(con, rel, [{"url": "https://github.com/o/lib/releases/tag/2.0", "title": "o/lib 2.0",
                                    "published": "2026-11-01T10:00:00Z"}], "2026-11-01T12:00:00Z")
    watch.store_entries(con, rss, [{"url": "https://blog.example.org/a", "title": "A post | with a pipe",
                                    "published": "2026-10-30T08:00:00Z"},
                                   {"url": "https://blog.example.org/b", "title": "Not matched yet"}],
                        "2026-10-31T09:00:00Z")
    watch.store_entries(con, rss, [{"url": "https://blog.example.org/old", "title": "Old"}], "2026-10-01T09:00:00Z")
    ids = {r[1]: r[0] for r in con.execute("SELECT id, url FROM entries")}
    rows = [(ids["https://github.com/o/lib/releases/tag/2.0"], "watch-rel", "tech-lib", "revisit-question",
             "props.open set on tech-lib"),
            (ids["https://github.com/o/lib/releases/tag/2.0"], "watch-feed", "tech-lib", "digest-only",
             "kept for the digest"),
            (ids["https://github.com/o/lib/releases/tag/2.0"], "watch-rel", "rq-x", "revisit-question", ""),
            (ids["https://blog.example.org/a"], "watch-feed", "tech-lib", "digest-only", "kept for the digest"),
            (ids["https://blog.example.org/old"], "watch-feed", "tech-lib", "digest-only", "kept for the digest")]
    with con:
        con.executemany("INSERT INTO matches (entry, signal, node, action, why, matched, applied, outcome) "
                        "VALUES (?, ?, ?, ?, 'w', '2026-11-01', '2026-11-01', ?)", rows)
    con.close()


def test_the_window_groups_entries_by_node_newest_first(tmp_path, monkeypatch, store):
    _project(tmp_path, monkeypatch, store)
    assert watch.window("demo", "2026-10-26", "2026-11-02") == {}   # no history: no section
    _history("demo")
    w = watch.window("demo", "2026-10-26", "2026-11-02")
    assert w["entries"] == 3 and w["unmatched"] == 1
    assert [n["node"] for n in w["nodes"]] == ["tech-lib", "rq-x"]   # most entries first
    assert [e["title"] for e in w["nodes"][0]["entries"]] == ["o/lib 2.0", "A post | with a pipe"]
    assert w["nodes"][0]["entries"][0]["outcome"] == "props.open set on tech-lib"   # one line per entry and node
    assert watch.window("other", "2026-10-26", "2026-11-02") == {}   # another project's history is its own


def test_the_digest_has_a_watch_section_before_the_journal(tmp_path, monkeypatch, store):
    p = _project(tmp_path, monkeypatch, store)
    _history("demo")
    data = digest.gather(p, offline=True, today=TODAY)
    assert data["watch"]["entries"] == 3
    text = digest.render(p, data, budget=0, now=NOW)
    heads = [ln.split(" (")[0] for ln in text.splitlines() if ln.startswith("## ")]
    assert heads.index("## Technology watch") == heads.index("## Journal") - 1
    section = text.split("## Technology watch")[1].split("\n## ")[0]
    assert section.startswith(" (3 entries, 2 nodes; `brain watch list`)\n")
    assert "- tech-lib (2 entries)\n" in section
    assert "  - 2026-11-01 o/lib 2.0 <https://github.com/o/lib/releases/tag/2.0> [revisit-question: props.open " \
           "set on tech-lib]" in section
    assert "A post | with a pipe" in section and "Old" not in section
    assert "1 fetched, not matched yet: `brain watch match`." in section
    low = digest.render(p, data, budget=resume.tokens(text) // 3, now=NOW)
    assert "3 entries fetched, 2 nodes reached: `brain watch list`." in low or "technology watch" in low


def test_a_history_the_engine_cannot_read_is_said_not_fatal(tmp_path, monkeypatch, store):
    p = _project(tmp_path, monkeypatch, store)
    path = watch.db_path("demo")
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not sqlite" * 50)
    text = digest.build(p, offline=True, today=TODAY, now=NOW, budget=0)
    assert "## Technology watch\nThe watch history could not be read:" in text


def test_a_long_node_shows_five_entries_then_points_to_the_list(tmp_path, monkeypatch, store):
    p = _project(tmp_path, monkeypatch, store)
    con = watch.connect(watch.db_path("demo"))
    sig = {"id": "watch-feed", "source": "rss"}
    watch.store_entries(con, sig, [{"url": f"https://a.example/{i}", "title": f"Post {i}",
                                    "published": f"2026-10-2{i}T00:00:00Z"} for i in range(7, 10)]
                        + [{"url": f"https://a.example/x{i}", "title": f"Post x{i}",
                            "published": f"2026-11-0{i}T00:00:00Z"} for i in range(1, 5)], "2026-11-01T00:00:00Z")
    with con:
        con.execute("INSERT INTO matches (entry, signal, node, action, why, matched) SELECT id, 'watch-feed', "
                    "'tech-lib', 'digest-only', 'w', '2026-11-01' FROM entries")
    con.close()
    text = digest.build(p, offline=True, today=TODAY, now=NOW, budget=0)
    section = text.split("## Technology watch")[1].split("\n## ")[0]
    assert section.count("  - 2026-") == digest.WATCH_SHOWN and "  - and 2 more (`brain watch list`)" in section
    assert section.index("Post x4") < section.index("Post x1")   # newest first


def test_a_sqlite_error_in_the_history_is_said_not_fatal(tmp_path, monkeypatch, store):
    import sqlite3
    p = _project(tmp_path, monkeypatch, store)
    _history("demo")

    def locked(*a, **k):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(watch, "window", locked)
    text = digest.build(p, offline=True, today=TODAY, now=NOW, budget=0)
    assert "The watch history could not be read: database is locked" in text


def test_a_third_party_title_formats_nothing_in_the_digest():
    assert digest._plain("# `rm -rf` <script> is   out") == "'rm -rf' ‹script› is out"
    assert digest._plain("- a list mark") == "a list mark"

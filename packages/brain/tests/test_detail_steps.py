"""A queue row's detail, the cases test_detail does not reach: a question's ask, a band and what it holds, a DDR's ADR
links and its answer. Behaviour tests through detail.of: they hold on _queue before its split into steps and after."""

import test_detail

from brain import decisions, detail, queue, status

AT = test_detail.AT
demo = test_detail.demo   # the fixture: the store's project with a spec, an ADR and a DDR


def test_a_question_shows_its_title_and_detail_and_its_band_what_it_holds(monkeypatch):
    monkeypatch.setattr(queue, "explain", lambda e: f"band {e['band']} explained")
    e = {"id": "q-1", "kind": "question", "category": "scope", "source": "", "project": "demo", "age_days": 3,
         "since": "2026-11-01", "blocking": True, "due": "2026-11-09", "title": "Which  layout?",
         "detail": "the cockpit's", "band": "now", "band_why": "blocks a P1",
         "held": [{"id": "wi-a", "priority": "P1", "milestone": "ms-x", "p50": "2026-12-01", "slip": 0.5},
                  {"id": "wi-b", "priority": "P2"}, {"id": "wi-c"}],
         "how": "answer it", "unblocks": 0}
    d = detail.of("queue", e)
    s = dict(d["sections"])
    assert d["sections"][0] == ("q-1", ["question:scope in demo, since 2026-11-01 (3 d), blocking, due 2026-11-09"])
    assert s["Question"] == ["Which  layout?", "the cockpit's"]
    band = next(h for h in s if h.startswith("Band: "))
    assert band.endswith("(blocks a P1)")
    assert s[band] == ["band now explained", "wi-a P1 · ms-x p50 2026-12-01 · +0.5 d per day of waiting", "wi-b P2"]
    assert s["How"] == ["answer it"] and "Unblocks (0)" not in s


def test_a_ddr_links_its_adrs_and_shows_its_answer(demo):
    p, _ = demo
    ddr, _ = decisions.ask(p.root, title="Keep the ADR", question="Keep it?", at=AT, why="both",
                           options=["Keep", "Drop"], adrs=["adr-2026-10-30-x"], project="demo")
    decisions.answer(p.root, ddr["id"], ["Keep"], notes="as  it is", at=AT)
    row = {"id": ddr["id"], "kind": "decision", "source": "ddr", "project": "demo"}   # answered: off the queue
    d = detail.of("queue", row, project=p, store=status._store(p))
    s = dict(d["sections"])
    assert s["Linked"] == ["ADRs: adr-2026-10-30-x"]
    answer = next(h for h in s if h.startswith("Answer ("))
    assert s[answer][0].startswith("Keep, by ") and s[answer][1] == "notes: as it is"
    assert any(x.get("kind") == "file" and "decisions.md" in str(x.get("path")) for x in d["links"])


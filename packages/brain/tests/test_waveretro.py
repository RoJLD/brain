"""brain wave retro (wi-brain-wave-retro, brain.waveretro): the close of a wave measured at zero token from git and the
graph. A fixture repo built here: PRs merged as GitHub merges them, with branches that merged main in (rounds) on a
code file, on a CHANGELOG and cleanly; a squash merge; an ADR renumbered; PRs before and after the window. A fixture
store: three waves, items delivered, stale and decided ones, DDRs, a lesson that watches two thresholds."""

import json
import os
import shutil
import subprocess

import pytest
import yaml
from conftest import GIT_ENV, git_init, run_git

from brain import cli, decisions, waveretro

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="git not available")

SCHEMA = (
    "node_types: [WorkItem, Milestone, Lesson, DDR]\n"
    "edge_types: [part_of, depends_on, learned_from, enforced_by, led_to]\n"
    "statuses: [todo, doing, blocked, done, dropped, pending, reached, open, enforced, resolved, regressed, archived]\n"
    "required_props:\n  Lesson: [trigger, anti_pattern, check]\n")
NODES = """\
- {id: wave-s1, type: Milestone, status: reached, title: Wave s1, props: {kind: wave, seq: 1, release: 1.0.0,
   reached: "2030-01-02: closed by brain wave close (1 done)"}}
- {id: wave-s2, type: Milestone, status: reached, title: Wave s2, props: {kind: wave, seq: 2, release: 1.1.0,
   reached: "2030-01-10: closed by brain wave close (2 done)"}}
- {id: wave-s3, type: Milestone, status: pending, title: Wave s3, props: {kind: wave, seq: 3}}
- {id: wi-hub, type: WorkItem, status: done, title: The hub's counter, props: {pr: "engine #11, demo/engine#12",
   where: hub.py, created: "2030-01-02"}}
- {id: wi-log, type: WorkItem, status: done, title: "A log line, in src/other.py", props: {created: "2030-01-02"}}
- {id: wi-old, type: WorkItem, status: todo, title: An old startable item, props: {priority: P2,
   created: "2029-12-01"}}
- {id: wi-young, type: WorkItem, status: todo, title: A young item, props: {priority: P1, created: "2030-01-05"}}
- {id: wi-blocked, type: WorkItem, status: todo, title: Old but blocked, props: {created: "2029-12-01"}}
- {id: wi-decided, type: WorkItem, status: todo, title: Decided long ago, props: {created: "2030-01-08"}}
- {id: wi-recent, type: WorkItem, status: todo, title: Decided lately, props: {created: "2030-01-08"}}
"""
EDGES = """\
- {from: wi-hub, to: wave-s2, type: part_of}
- {from: wi-log, to: wave-s2, type: part_of}
- {from: wi-blocked, to: wi-young, type: depends_on}
"""
LESSONS = """\
- {id: les-demo-log-race, type: Lesson, status: open, title: Parallel PRs race on the CHANGELOG and the ADR number,
   props: {trigger: parallel PRs, anti_pattern: one shared log, check: brain wave retro, severity: medium,
   signal: merges, retro_check: "changelog-rounds, adr-renumbers"}}
- {id: les-demo-archived, type: Lesson, status: archived, title: An archived one, props: {trigger: t,
   anti_pattern: a, check: c, retro_check: changelog-rounds}}
"""


def _env(day: str, hour: str = "10") -> dict:
    stamp = f"{day}T{hour}:00:00Z"
    return dict(os.environ, **GIT_ENV, GIT_AUTHOR_DATE=stamp, GIT_COMMITTER_DATE=stamp)


def _git(repo, day, *args, check=True):
    return subprocess.run(["git", "-C", str(repo), *args], check=check, capture_output=True, text=True,
                          env=_env(day))


def _write(repo, files: dict) -> None:
    for path, text in files.items():
        f = repo / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8", newline="\n")


def _commit(repo, files: dict, message: str, day: str) -> None:
    _write(repo, files)
    run_git(repo, "add", "-A")
    _git(repo, day, "commit", "-q", "-m", message)


def _branch(repo, name: str, files: dict, day: str) -> None:
    run_git(repo, "checkout", "-q", "-b", name, "main")
    _commit(repo, files, f"work on {name}", day)
    run_git(repo, "checkout", "-q", "main")


def _merge_main(repo, name: str, resolved: dict, day: str) -> None:
    """A round: main merged into the branch, the conflicts resolved as ``resolved`` says."""
    run_git(repo, "checkout", "-q", name)
    _git(repo, day, "merge", "-q", "--no-ff", "--no-commit", "main", check=False)
    _write(repo, resolved)
    run_git(repo, "add", "-A")
    _git(repo, day, "commit", "-q", "-m", f"Merge branch 'main' into {name}")
    run_git(repo, "checkout", "-q", "main")


def _land(repo, n: int, name: str, title: str, day: str) -> None:
    _git(repo, day, "merge", "-q", "--no-ff", "-m", f"Merge pull request #{n} from demo/{name}\n\n{title}", name)


@pytest.fixture
def engine(tmp_path, monkeypatch):
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    repo = git_init(tmp_path / "engine")
    _commit(repo, {"README.md": "engine\n", "CHANGELOG.md": "# Changelog\n", "hub.py": "x = 0\n",
                   "changes/README.md": "fragments\n"}, "base", "2030-01-01")
    _branch(repo, "early", {"docs/a.md": "a\n"}, "2030-01-01")
    _land(repo, 1, "early", "Before the window", "2030-01-01")
    for n in range(10, 15):   # five PRs on one code file: four rounds resolve it
        _branch(repo, f"b{n}", {"hub.py": f"x = {n}\n"}, "2030-01-03")
    _land(repo, 10, "b10", "Hub ten", "2030-01-03")
    for n in range(11, 15):
        _merge_main(repo, f"b{n}", {"hub.py": f"x = {n}  # after {n - 1}\n"}, "2030-01-03")
        _land(repo, n, f"b{n}", f"Hub {n}", "2030-01-03")
    _branch(repo, "b2", {"CHANGELOG.md": "# Changelog\n- two\n", "src/two.py": "two = 2\n"}, "2030-01-04")
    _branch(repo, "b3", {"CHANGELOG.md": "# Changelog\n- three\n", "changes/wi-log.md": "section: Added\n\n- x\n"},
            "2030-01-04")
    _branch(repo, "b4", {"src/four.py": "four = 4\n"}, "2030-01-04")
    _land(repo, 2, "b2", "Two", "2030-01-04")
    _merge_main(repo, "b3", {"CHANGELOG.md": "# Changelog\n- two\n- three\n"}, "2030-01-04")
    _land(repo, 3, "b3", "Three", "2030-01-04")
    _merge_main(repo, "b4", {}, "2030-01-04")   # a clean merge of main: a round that resolved nothing
    _land(repo, 4, "b4", "Four", "2030-01-04")
    _commit(repo, {"src/five.py": "five = 5\n"}, "Squashed five (#5)", "2030-01-05")
    _commit(repo, {"docs/adr.md": "ADR-012\n"}, "The map's ADR is ADR-012: #4 took ADR-011", "2030-01-06")
    _commit(repo, {"docs/adr2.md": "ADR-010\n"}, "ADR-010: the map, its first draft", "2030-01-06")
    _branch(repo, "late", {"docs/late.md": "late\n"}, "2030-01-12")
    _land(repo, 8, "late", "After the window", "2030-01-12")
    return repo


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "brain"
    store = r / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(NODES, encoding="utf-8", newline="\n")
    (store / "nodes" / "lessons.yaml").write_text(LESSONS, encoding="utf-8", newline="\n")
    (store / "edges" / "work.yaml").write_text(EDGES, encoding="utf-8", newline="\n")
    (store / "edges" / "lessons.yaml").write_text("", encoding="utf-8", newline="\n")
    opts = ["Yes: do it", "No: leave it"]
    for slug, items, answered in (("old", ["wi-decided"], "2030-01-01T09:00:00Z"),
                                  ("recent", ["wi-recent"], "2030-01-08T09:00:00Z"),
                                  ("elsewhere", ["wi-of-another-store"], "2030-01-01T09:00:00Z"),
                                  ("done-item", ["wi-hub"], "2030-01-01T09:00:00Z")):
        ddr, _ = decisions.ask(r, title=f"Q {slug}", question="Do it?", options=opts, why="cheap",
                               at="2030-01-01T08:00:00Z", items=items, project="demo", slug=slug)
        decisions.answer(r, ddr["id"], ["Yes"], by="Ada", at=answered)
    return r


def _retro(root, engine, **kw):
    return waveretro.retro(root / "notes" / "graph", [("engine", engine)], "wave-s2", root, today="2030-02-01", **kw)


def test_the_window_reads_the_wave_s_prs_and_their_rounds(root, engine):
    r = _retro(root, engine)
    assert (r.since, r.until, r.previous) == ("2030-01-02", "2030-01-10", "wave-s1")
    assert [p.number for p in r.prs] == [10, 11, 12, 13, 14, 2, 3, 4, 5]   # not #1 (before), not #8 (after)
    s = r.summary
    assert (s["prs"], s["squash"], s["rounds"], s["with_round"], s["max_rounds"]) == (9, 1, 6, 6, 1)
    assert s["rounds_per_pr"] == 0.75
    assert s["kinds"] == {"source": 1, "doc": 0, "code": 4, "nothing": 1}
    by = {p.number: p for p in r.prs}
    assert [x.files for x in by[11].rounds] == [["hub.py"]] and by[11].rounds[0].kind == "code"
    assert by[3].rounds[0].files == ["CHANGELOG.md"] and by[3].rounds[0].kind == "source"
    assert by[4].rounds[0].files == [] and by[4].rounds[0].kind == "nothing"
    assert by[10].rounds == [] and by[5].squash and by[3].fragments == ["changes/wi-log.md"]


def test_hot_files_monoliths_changelog_rounds_and_renumbers(root, engine):
    r = _retro(root, engine)
    assert r.hot()[0] == {"file": "engine:hub.py", "class": "code", "prs": 4}
    assert waveretro.monoliths(r.prs) == [{"file": "engine:hub.py", "class": "code", "prs": 4}]
    assert waveretro.changelog_rounds(r.prs) == 1
    assert len(r.renumbers) == 1 and r.renumbers[0].endswith("The map's ADR is ADR-012: #4 took ADR-011")


def test_surfaces_stale_items_and_decided_but_not_applied(root, engine):
    r = _retro(root, engine)
    rows = {x["item"]: x for x in r.surfaces}
    assert rows["wi-hub"]["prs"] == ["engine #11", "engine #12"]   # props.pr, owner/repo#N read alike
    assert (rows["wi-hub"]["precision"], rows["wi-hub"]["recall"]) == (1.0, 1.0)
    assert rows["wi-log"]["prs"] == ["engine #3"]                  # by its changelog fragment
    assert rows["wi-log"]["precision"] == 0.0 and rows["wi-log"]["touched"] == 0   # a log and a fragment: no work
    assert r.stale == {"P2": [{"id": "wi-old", "title": "An old startable item", "age": 40}]}   # not the blocked one
    # answered 7+ days before the end, still todo, of this store: not the recent one, nor another store's, nor done
    assert [(d["ddr"].rsplit("-", 1)[-1], d["items"]) for d in r.decided] == [("old", ["wi-decided"])]


def test_thresholds_name_their_lessons_and_seen_marks_them_once_per_wave(root, engine):
    r = _retro(root, engine)
    crossed = {c["key"]: c for c in r.crossed}
    assert set(crossed) == {"changelog-rounds", "adr-renumbers", "monolith", "stale-startable",
                            "decided-not-applied"}
    assert crossed["changelog-rounds"]["lessons"] == ["les-demo-log-race"]   # the archived one is not asked
    assert crossed["monolith"]["lessons"] == [] and crossed["changelog-rounds"]["seen"] == []
    store = root / "notes" / "graph"
    lesson = lambda: next(n for n in yaml.safe_load((store / "nodes" / "lessons.yaml").read_text("utf-8"))  # noqa
                          if n["id"] == "les-demo-log-race")
    assert "seen" not in lesson()["props"]   # without --seen nothing is written
    r = _retro(root, engine, seen=True)
    assert {c["key"]: c["seen"] for c in r.crossed if c["seen"]} == {"changelog-rounds": ["les-demo-log-race"]}
    assert str(lesson()["props"]["seen"]) == "2"
    edges = yaml.safe_load((store / "edges" / "lessons.yaml").read_text("utf-8"))
    assert {"from": "les-demo-log-race", "to": "wave-s2", "type": "learned_from"} in [
        {k: e[k] for k in ("from", "to", "type")} for e in edges]
    r = _retro(root, engine, seen=True)   # a second run of the same wave counts it no more
    assert not any(c["seen"] for c in r.crossed) and str(lesson()["props"]["seen"]) == "2"
    assert any("already, from this wave" in line for line in waveretro.render(r))


def test_the_cli_text_json_and_refusals(root, engine, capsys):
    base = ["--root", str(root), "wave", "retro"]
    assert cli.main([*base, "1.1.0", "--repo-dir", str(engine), "--json"]) == 0   # its release resolves it
    data = json.loads(capsys.readouterr().out)
    assert data["format"] == waveretro.FORMAT and data["wave"] == "wave-s2"
    assert data["window"] == {"since": "2030-01-02", "until": "2030-01-10", "previous": "wave-s1"}
    assert data["before"] is None   # wave-s1 has no wave before it: its window cannot be told
    assert cli.main([*base, "wave-s2", "--repo-dir", str(engine)]) == 0
    out = capsys.readouterr().out
    assert "wave retro wave-s2 (1.1.0, reached): 2030-01-02..2030-01-10" in out
    assert "monolith candidate: engine:hub.py: resolved in the rounds of 4 PRs" in out
    assert "threshold crossed: changelog-rounds (1)" in out and "les-demo-log-race (--seen marks them)" in out
    assert cli.main([*base, "wave-s9", "--repo-dir", str(engine)]) == 1
    assert "wave-s9: no such wave" in capsys.readouterr().err
    assert cli.main([*base, "wave-s2", "--repo-dir", str(engine), "--since", "2030-13-01"]) == 1
    assert "a day, YYYY-MM-DD" in capsys.readouterr().err
    assert cli.main([*base, "wave-s1", "--repo-dir", str(engine)]) == 1   # no wave before it: --since
    assert "--since YYYY-MM-DD" in capsys.readouterr().err
    assert cli.main([*base, "wave-s1", "--repo-dir", str(engine), "--since", "2030-01-01", "--json"]) == 0
    assert [p["pr"] for p in json.loads(capsys.readouterr().out)["prs"]] == ["engine #1"]


def test_a_repo_that_cannot_be_read_is_said(root, tmp_path, capsys):
    bare = tmp_path / "not-a-repo"
    bare.mkdir()
    assert cli.main(["--root", str(root), "wave", "retro", "wave-s2", "--repo-dir", str(bare)]) == 1
    assert "not-a-repo: not read:" in capsys.readouterr().out


@pytest.mark.parametrize("path,cls", [
    ("CHANGELOG.md", "log"), ("docs/decisions.md", "log"), ("notes/journal.md", "log"),
    ("packages/brain/changes/wi-x.md", "log"), ("notes/graph/nodes/work.yaml", "graph"),
    ("lab/graph/edges/work.yaml", "graph"), ("notes/graph/nodes/_generated_decisions.yaml", "graph"),
    ("packages/brain/src/brain/contracts.lock.json", "generated"), ("FEATURES.md", "generated"),
    ("docs/reference/README.md", "generated"), ("notes/kanban_graph.md", "generated"),
    ("tests/run-tests.ps1", "registry"), ("VERSION", "registry"), ("README.md", "doc"), ("docs/formats.md", "doc"),
    ("hub.ps1", "code"), ("src/a.py", "code"), ("docs\\guide.md", "doc"),
])
def test_classify(path, cls):
    assert waveretro.classify(path) == cls


@pytest.mark.parametrize("message,hit", [
    ("The splash import is ADR-102, not ADR-100 (the stages lot holds 100)", True),
    ("App insides: its ADR is ADR-093 (demo-apps#140 took ADR-092)", True),
    ("Renumber the page spec's ADR to 087 (main took 085 and 086)", True),
    ("Ecosystem map, what changed: ADR-069 becomes ADR-070", True),
    ("The verdicts are ADR-104: the open demo-apps#160 claims ADR-103 first", True),
    ("Ecosystem map: the levels and ids, v1 (ADR-086)", False),
    ("Hub took 3 tries, not 2", False),   # no ADR named
])
def test_renumbers_adr(message, hit):
    assert waveretro.renumbers_adr(message) is hit

"""brain wave close-merged (wi-brain-close-from-fragments, brain.closemerged): the PRs merged since the last release
tag, read from git alone, each mapped to its items by the changelog fragment it added or an id in its title; the plan,
then --write closes those a fragment is named after, with their PR, outcome and merge date (an item a title alone names,
or one that still holds work, is said and left open: wi-brain-wave-close-merged-finished-only). Fixtures only: a repo built here, the tests' Ada."""

import json
import os
import shutil
import subprocess

import pytest
import yaml
from conftest import GIT_ENV, git_init, run_git

from brain import cli, closemerged

pytestmark = pytest.mark.skipif(not shutil.which("git"), reason="git not available")

SCHEMA = ("node_types: [WorkItem, Milestone]\nedge_types: [part_of, depends_on]\n"
          "statuses: [todo, doing, blocked, done, dropped, pending, reached]\n")
NODES = """\
- {id: wave-1.0.0, type: Milestone, status: reached, title: "Wave 1.0.0", props: {kind: wave, release: 1.0.0}}
- {id: wave-1.1.0, type: Milestone, status: pending, title: "Wave 1.1.0", props: {kind: wave, release: 1.1.0}}
- {id: wave-1.2.0, type: Milestone, status: pending, title: "Wave 1.2.0", props: {kind: wave, release: 1.2.0}}
- {id: wi-start, type: WorkItem, status: todo, title: "Start", props: {priority: P1}}
- {id: wi-start-two, type: WorkItem, status: todo, title: "Start, two"}
- {id: wi-doing, type: WorkItem, status: doing, title: "Doing"}
- {id: wi-done, type: WorkItem, status: done, title: "Done already", props: {pr: "engine #0"}}
- {id: wi-waits, type: WorkItem, status: todo, title: "No PR yet"}
- {id: wi-next, type: WorkItem, status: todo, title: "Next wave"}
"""
EDGES = """\
- {from: wi-start, to: wave-1.1.0, type: part_of}
- {from: wi-start-two, to: wave-1.1.0, type: part_of}
- {from: wi-doing, to: wave-1.1.0, type: part_of}
- {from: wi-done, to: wave-1.1.0, type: part_of}
- {from: wi-waits, to: wave-1.1.0, type: part_of}
- {from: wi-next, to: wave-1.2.0, type: part_of}
"""


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "brain"
    store = r / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(SCHEMA, encoding="utf-8")
    (store / "edges.yaml").write_text("", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(NODES, encoding="utf-8", newline="\n")
    (store / "edges" / "work.yaml").write_text(EDGES, encoding="utf-8", newline="\n")
    return r


def _commit(repo, files: dict, message: str, day: str = "2030-01-02") -> None:
    for path, text in files.items():
        f = repo / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    run_git(repo, "add", "-A")
    env = dict(os.environ, **GIT_ENV, GIT_AUTHOR_DATE=f"{day}T10:00:00", GIT_COMMITTER_DATE=f"{day}T10:00:00")
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", message], check=True, env=env)


def _pr(repo, n: int, title: str, files: dict, day: str, squash: bool = False) -> None:
    """A PR merged as GitHub merges one: a merge commit (or a squash commit), on main."""
    run_git(repo, "checkout", "-q", "-b", f"pr{n}", "main")
    _commit(repo, files, title, day)
    run_git(repo, "checkout", "-q", "main")
    env = dict(os.environ, **GIT_ENV, GIT_AUTHOR_DATE=f"{day}T12:00:00", GIT_COMMITTER_DATE=f"{day}T12:00:00")
    if squash:
        subprocess.run(["git", "-C", str(repo), "merge", "-q", "--squash", f"pr{n}"], check=True, env=env,
                       capture_output=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", f"{title} (#{n})"], check=True, env=env)
    else:
        subprocess.run(["git", "-C", str(repo), "merge", "-q", "--no-ff", "-m",
                        f"Merge pull request #{n} from demo/pr{n}\n\n{title}", f"pr{n}"], check=True, env=env)


@pytest.fixture
def engine(tmp_path, monkeypatch):
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    repo = git_init(tmp_path / "engine")
    _commit(repo, {"README.md": "engine\n", "changes/README.md": "fragments\n",
                   "changes/wi-start-two.md": "section: Added\n\n- before the tag\n"}, "base", "2030-01-01")
    run_git(repo, "tag", "v1.0.0")
    _pr(repo, 1, "The start (fragment)", {"changes/wi-start.md": "section: Added\n\n- start\n"}, "2030-01-03")
    _pr(repo, 2, "Fix wi-doing; wi-done's follow-up", {"src/a.py": "x = 1\n"}, "2030-01-04", squash=True)
    _pr(repo, 3, "An upgrade step", {"packages/brain/changes/wi-next-upgrade.md": "section: Upgrade\n\n1. x\n"},
        "2030-01-05")
    _pr(repo, 4, "Release chores", {"CHANGELOG.md": "# Changelog\n"}, "2030-01-06")
    _pr(repo, 5, "Start again (wi-start)", {"src/b.py": "y = 2\n"}, "2030-01-07")
    _commit(repo, {"src/c.py": "z = 3\n"}, "A direct commit naming wi-waits", "2030-01-08")
    return repo


def _nodes(root):
    return {n["id"]: n for n in yaml.safe_load((root / "notes" / "graph" / "nodes" / "work.yaml").read_text("utf-8"))}


def test_the_plan_maps_fragments_and_titles_and_lists_the_rest(root, engine):
    p = closemerged.plan(root / "notes" / "graph", [("engine", engine)], "1.1.0", root=root)
    assert p.ranges == {"engine": "v1.0.0 (2030-01-01)..HEAD"}   # no origin here: the HEAD
    assert [x.number for x in p.prs] == [1, 2, 3, 4, 5]   # the direct commit merged no PR; the tag's past is not read
    assert {i: [x.ref for x in v] for i, v in p.to_close.items()} == {
        "wi-start": ["engine #1"], "wi-next": ["engine #3"]}   # by a fragment alone: #5 only names wi-start
    assert {i: [x.ref for x in v] for i, v in p.named.items()} == {"wi-doing": ["engine #2"]}
    assert list(p.closed) == ["wi-done"]
    assert p.outside == ["wi-next"]
    assert [x.number for x in p.unmapped] == [4]
    assert p.waiting == ["wi-start-two", "wi-waits"]   # its fragment came before the tag; a commit that is no PR
    assert p.prs[1].title == "Fix wi-doing; wi-done's follow-up" and p.prs[0].fragments == ["changes/wi-start.md"]


def test_write_closes_with_the_prs_the_titles_and_the_merge_date(root, engine, capsys):
    base = ["--root", str(root), "wave", "close-merged", "1.1.0", "--repo-dir", str(engine)]
    assert cli.main(base) == 0
    out = capsys.readouterr().out
    assert 'to close: wi-start --pr "engine #1" --outcome "The start (fragment)"' in out
    assert "named by a merged pull request, not closed: wi-doing (engine #2)" in out
    assert "to close: wi-next (not in this wave)" in out and "names no item: engine #4 Release chores" in out
    assert "no merged PR: wi-waits" in out and "not written: --write" in out
    assert _nodes(root)["wi-start"]["status"] == "todo"
    assert cli.main(base + ["--write"]) == 0
    assert ("2 item(s) closed, 1 already closed, 0 with work left, 1 named only, 2 with no merged PR; written"
            in capsys.readouterr().out)
    nodes = _nodes(root)
    assert nodes["wi-start"]["status"] == "done"
    assert nodes["wi-start"]["props"]["pr"] == "engine #1"
    assert nodes["wi-start"]["props"]["done"] == "2030-01-03 The start (fragment)"
    assert nodes["wi-doing"]["status"] == "doing" and not nodes["wi-doing"].get("props")   # named only: left open
    assert nodes["wi-done"]["props"] == {"pr": "engine #0"}   # already closed: untouched
    assert cli.main(base + ["--json"]) == 0   # closed now: nothing left to close
    data = json.loads(capsys.readouterr().out)
    assert data["close"] == {} and set(data["closed"]) == {"wi-start", "wi-next", "wi-done"}
    assert data["named"]["wi-doing"][0]["pr"] == "engine #2" and data["kept"] == {}


def test_a_tagged_release_reads_up_to_its_tag(root, engine):
    run_git(engine, "tag", "v1.1.0", "HEAD~2")   # PR 5 and the direct commit after the tag
    p = closemerged.plan(root / "notes" / "graph", [("engine", engine)], "1.1.0")
    assert p.ranges == {"engine": "v1.0.0 (2030-01-01)..v1.1.0"}
    assert [x.number for x in p.prs] == [1, 2, 3, 4]
    assert [x.ref for x in p.to_close["wi-start"]] == ["engine #1"]


def test_since_and_until_override_the_range(root, engine):
    p = closemerged.plan(root / "notes" / "graph", [("engine", engine)], "1.1.0", since="HEAD~3", until="HEAD~1")
    assert [x.number for x in p.prs] == [4, 5]


@pytest.mark.parametrize("option", ["--since", "--until"])
def test_a_ref_git_would_read_as_an_option_is_refused(root, engine, tmp_path, capsys, option):
    kept = tmp_path / "kept.txt"
    kept.write_text("mine", encoding="utf-8")
    assert cli.main(["--root", str(root), "wave", "close-merged", "1.1.0", "--repo-dir", str(engine),
                     f"{option}=--output={kept}"]) == 1
    assert "is no ref" in capsys.readouterr().err and kept.read_text(encoding="utf-8") == "mine"


def test_no_tag_before_the_release_is_said_and_exits_1(root, engine, capsys):
    assert cli.main(["--root", str(root), "wave", "close-merged", "1.1.0", "--repo-dir", str(engine),
                     "--since", ""]) == 0   # an empty --since is the default: the tag
    capsys.readouterr()
    run_git(engine, "tag", "-d", "v1.0.0")
    assert cli.main(["--root", str(root), "wave", "close-merged", "1.1.0", "--repo-dir", str(engine)]) == 1
    assert "no release tag before 1.1.0 (--since REF)" in capsys.readouterr().err
    assert cli.main(["--root", str(root), "wave", "close-merged", "9.9.9", "--repo-dir", str(engine)]) == 1
    assert "no wave of that release" in capsys.readouterr().err


@pytest.mark.parametrize("body, want", [
    ("Merge pull request #12 from demo/x\n\nThe title\n", (12, "The title")),
    ("Merge pull request #12 from demo/x\n", (12, "")),
    ("The title (#7)\n\n* a squashed commit\n", (7, "The title")),
    ("A direct commit\n", None),
    ("Merge branch 'main' into feature\n", None),
])
def test_pr_of(body, want):
    assert closemerged._pr_of(body) == want


def test_items_of_a_fragment_a_suffix_and_a_title():
    ids = {"wi-a", "wi-a-b", "wi-c", "wi-close"}
    pr = closemerged.MergedPR("r", 1, "Fixes WI-C, and wi-zz.", "sha", "2030-01-01",
                              ["changes/wi-a-b-upgrade.md", "packages/x/changes/wi-a.md", "changes/other.md",
                               "changes/wi-close-from-fragments.md"])
    hits, stray = closemerged.items_of(pr, ids)
    assert hits == ["wi-a-b", "wi-a", "wi-c"]   # the title's id in any case
    assert stray == ["changes/other.md", "changes/wi-close-from-fragments.md"]   # no prefix match beyond a suffix
    assert closemerged.is_fragment("changes/wi-a.md") and closemerged.is_fragment("packages/brain/changes/wi-a.md")
    assert not closemerged.is_fragment("changes/README.md") and not closemerged.is_fragment("docs/wi-a.md")
    assert not closemerged.is_fragment("packages/brain/tests/fixtures/changes/wi-a.md")
    assert not closemerged.is_fragment("changes/sub/wi-a.md")
    revert = closemerged.MergedPR("r", 2, 'Revert "Fixes WI-C (#1)"', "sha", "2030-01-02", ["changes/wi-a.md"])
    assert closemerged.items_of(revert, ids) == ([], []) and revert.reverts == "Fixes WI-C"


def test_the_wave_by_its_id_a_revert_and_an_earlier_pr_kept(root, engine, capsys):
    _pr(engine, 9, "Revert \"Fix wi-doing; wi-done's follow-up\"", {"src/d.py": "w = 4\n"}, "2030-01-09")
    nodes = root / "notes" / "graph" / "nodes" / "work.yaml"
    text = nodes.read_text(encoding="utf-8")
    nodes.write_text(text.replace('title: "Start", props: {priority: P1}',
                                  'title: "Start", props: {priority: P1, pr: "engine #0"}'), encoding="utf-8")
    p = closemerged.plan(root / "notes" / "graph", [("engine", engine)], "wave-1.1.0")
    assert p.version == "1.1.0" and "wi-doing" not in p.named   # its only PR was reverted
    assert p.reverted == {"engine #2": "engine #9"} and 9 not in [x.number for x in p.unmapped]
    assert "wi-doing" in p.waiting
    assert closemerged.refs(p, "wi-start") == "engine #0, engine #1"
    assert cli.main(["--root", str(root), "wave", "close-merged", "wave-1.1.0", "--repo-dir", str(engine)]) == 0
    assert "reverted: engine #2 by engine #9" in capsys.readouterr().out


def test_write_is_refused_while_a_repo_is_not_read(root, engine, tmp_path, capsys):
    other = git_init(tmp_path / "untagged")
    _commit(other, {"x.txt": "x\n"}, "base")
    base = ["--root", str(root), "wave", "close-merged", "1.1.0", "--repo-dir", str(engine), "--repo-dir", str(other)]
    assert cli.main(base) == 0   # the plan is said, the repo not read named
    captured = capsys.readouterr()
    assert "untagged: no release tag before 1.1.0" in captured.err and "to close: wi-start" in captured.out
    assert cli.main(base + ["--write"]) == 1
    assert "nothing written" in capsys.readouterr().err and _nodes(root)["wi-start"]["status"] == "todo"
    named = ["--root", str(root), "wave", "close-merged", "1.1.0", "--repo-dir", str(engine), "--repo", "core"]
    assert cli.main(named) == 0 and 'to close: wi-start --pr "core #1"' in capsys.readouterr().out


def test_several_repos_read_side_by_side_answer_in_their_order(root, engine, tmp_path):
    other = git_init(tmp_path / "untagged")
    _commit(other, {"x.txt": "x\n"}, "base")
    store = root / "notes" / "graph"
    repos = [("one", engine), ("none", other), ("two", engine), ("three", engine)]
    alone = {name: closemerged.plan(store, [(name, path)], "1.1.0") for name, path in repos}
    p = closemerged.plan(store, repos, "1.1.0")
    assert [x.ref for x in p.prs] == [x.ref for name, _ in repos for x in alone[name].prs]
    assert list(p.ranges.items()) == [(n, alone[n].ranges[n]) for n, _ in repos if n in alone[n].ranges]
    assert list(p.skipped) == ["none"] and p.skipped["none"] == alone["none"].skipped["none"]
    assert [x.ref for x in p.to_close["wi-start"]] == ["one #1", "two #1", "three #1"]


def _props(root, item: str, props: str) -> None:
    """``item``'s props in the store, as flow YAML."""
    f = root / "notes" / "graph" / "nodes" / "work.yaml"
    lines = []
    for line in f.read_text(encoding="utf-8").splitlines():
        if line.startswith("- {id: " + item + ","):
            line = line.split(", props:")[0].rstrip("}") + ", props: {" + props + "}}"
        lines.append(line)
    f.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


@pytest.mark.parametrize("props, why", [
    ('left: "the install"', "left: the install"),
    ('left_2030_01_04: "the docs page"', "left: the docs page"),
    ('left_before_release: "the install"', "left: the install"),
    ('left_removed_x: "the docs"', "left: the docs"),
    ('open: "which machine?"', "open: which machine?"),
    ('open_questions: "one or two?"', "open: one or two?"),
    ('external_blocker: "Ada signs"', "waits on: Ada signs"),
    ('progress_2030_01_04: "the first half merged; left: the second one"', "left: the second one"),
    ("audit_repo: engine", "standing: no merge closes it"),
])
def test_an_item_that_still_holds_work_is_left_open_and_said(root, engine, capsys, props, why):
    _props(root, "wi-start", props)
    base = ["--root", str(root), "wave", "close-merged", "1.1.0", "--repo-dir", str(engine)]
    assert cli.main(base + ["--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["kept"] == {"wi-start": why} and set(data["close"]) == {"wi-next"}
    assert "wi-start" not in data["waiting"]   # a merged PR names it: it is not « no merged PR »
    assert cli.main(base + ["--write"]) == 0
    assert f"work left, not closed: wi-start ({why})" in capsys.readouterr().out
    assert _nodes(root)["wi-start"]["status"] == "todo" and _nodes(root)["wi-next"]["status"] == "done"


@pytest.mark.parametrize("props", ['opened_2030_01_04: "by Ada"', 'left: ""',
                                   'progress_2030_01_04: "all merged, nothing left"',
                                   'progress_2030_01_04: "all merged; left: nothing"',
                                   'progress_2030_01_04: "left: the rest", progress_2030_01_05: "the rest merged"',
                                   'open_before_2030_01_04: "which?"',
                                   'open_question_answered: "yes"', 'open_moved_2030_01_04: "to wi-next"'])
def test_a_record_that_leaves_nothing_holds_nothing(root, engine, props):
    _props(root, "wi-start", props)
    p = closemerged.plan(root / "notes" / "graph", [("engine", engine)], "1.1.0", root=root)
    assert "wi-start" in p.to_close and p.kept == {}

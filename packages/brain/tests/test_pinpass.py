"""wi-brain-pin-pr-one-pass, first slice: brain release pin vX.Y.Z --write runs the whole mechanical part of a pin PR
(brain.pinpass): the pin, the features' statuses from the release's changelog, the ADR and journal skeletons, then
brain sync, each step idempotent, an interrupted run resumed by the same command (docs/release.md, « 4. The pin and
the machines »)."""

import json
import subprocess

import pytest

from brain import cli, features, graph, notes, pinpass, release, update

CHANGELOG = """\
## 0.5.1 — 2026-11-20 — Later things

### Upgrade

1. **Declare the new store** in `config.json` `classes.stores`.

### Added

- The whole of A (`wi-a1`, `wi-a2`).
- One half of B (`wi-b1`).
- C, still open (`wi-c1`); D is done: feat-dd: partial.
- E, of another repo (`wi-e1`). G again (`wi-g1`).

## 0.5.0 — 2026-11-12 — Before

- F, before the pin (`wi-f1`).
"""
CONFIG = {"v": 1, "engine": {"repo": "owner/engine", "pin": "v0.5.0"}}
FEATURES = {"feat-a": "planned", "feat-b": "planned", "feat-c": "planned", "feat-dd": "planned", "feat-e": "planned",
            "feat-f": "planned", "feat-g": "have", "feat-h": "no"}
ITEMS = {"wi-a1": "done", "wi-a2": "done", "wi-b1": "done", "wi-b2": "todo", "wi-c1": "doing", "wi-e1": "done",
         "wi-f1": "done", "wi-g1": "done"}


def _git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=a", "-c", "user.email=a@example.com", *args], check=True,
                   capture_output=True)


@pytest.fixture
def brain(tmp_path, monkeypatch):
    """A made-up brain, its pin committed on main, on a pin branch."""
    root = tmp_path / "planning"
    store = root / "notes" / "graph"
    (store / "nodes").mkdir(parents=True)
    (store / "edges").mkdir()
    (store / "schema.yaml").write_text(
        "node_types: [ADR, WorkItem, Feature]\nedge_types: [delivers, decided_by]\n"
        "statuses: [active, todo, doing, done, dropped, have, partial, planned, 'no']\n", encoding="utf-8")
    (store / "nodes" / "work.yaml").write_text(
        "".join(f"- {{id: {i}, type: WorkItem, status: {s}, title: {i}}}\n" for i, s in ITEMS.items()),
        encoding="utf-8")
    (store / "nodes" / "features.yaml").write_text(
        "".join(f"- {{id: {f}, type: Feature, status: '{s}', title: {f}, props: {{domain: x, value: medium, repo: "
                f"{'other' if f == 'feat-e' else 'engine'}}}}}\n" for f, s in FEATURES.items()), encoding="utf-8")
    (store / "edges" / "features.yaml").write_text(
        "".join(f"- {{from: {i}, to: feat-{i[3]}, type: delivers}}\n" for i in ITEMS), encoding="utf-8")
    (root / "notes" / "decisions.md").write_text("# Decisions\n", encoding="utf-8")
    (root / "notes" / "journal.md").write_text("# Journal\n", encoding="utf-8")
    (root / "config.json").write_text(json.dumps(CONFIG, indent=2) + "\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q", "-b", "main", str(root)], check=True, capture_output=True)
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "base")
    _git(root, "switch", "-qc", "chore/pin")
    monkeypatch.setattr(update, "changelog", lambda repo, tag, since, opener=None:
                        update.sections(CHANGELOG, since, tag[1:]))
    return root


class Runner:
    """git for real, gh with no PR, and brain's own commands: adr new run in this process, sync recorded."""

    def __init__(self, sync=0):
        self.sync, self.ran, self.env = sync, [], None

    def __call__(self, argv, **kw):
        if argv[0] == "git":
            return subprocess.run(argv, **kw)
        if argv[0] == "gh":
            return subprocess.CompletedProcess(argv, 0, "[]", "")
        args = argv[argv.index("brain") + 1:]
        self.ran.append(args[2:4] if args[2] != "sync" else args[2:])
        self.env = kw.get("env")
        if args[2] == "sync":
            return subprocess.CompletedProcess(argv, self.sync, "warning: a view kept\nview: x written", "refused"
                                               if self.sync else "")
        return subprocess.CompletedProcess(argv, cli.main(args), "", "")


def _write(root, runner, capsys):
    p = release.pin_plan(root, "v0.5.1", runner=runner)
    steps = pinpass.steps(p, runner=runner)
    release.pin_write(p)
    capsys.readouterr()
    code = pinpass.run(p, steps, runner=runner)
    return code, capsys.readouterr().out


def _statuses(root):
    index = graph.node_index(root / "notes" / "graph")
    return {f: index[f][1]["status"] for f in FEATURES}


def test_the_plan_names_each_step_and_writes_nothing(brain):
    p = release.pin_plan(brain, "v0.5.1", runner=Runner())
    steps = {s.name: s for s in pinpass.steps(p, runner=Runner())}
    assert list(steps) == ["features", "adr", "journal", "sync"]
    assert {s.state for s in steps.values()} == {"todo"}
    assert "feat-a planned -> have" in steps["features"].line and "feat-b planned -> partial" in steps["features"].line
    subprocess.run(["git", "-C", str(brain), "diff", "--exit-code"], check=True)


def test_the_statuses_follow_the_release_s_changelog(brain, capsys):
    """have once every item that delivers the feature is done, partial while one is left; never lowered, never from
    another repo's feature, never from a release before the pin; what is left is said."""
    code, out = _write(brain, Runner(), capsys)
    assert code == 0
    assert _statuses(brain) == {**FEATURES, "feat-a": "have", "feat-b": "partial", "feat-dd": "partial"}
    p = release.pin_plan(brain, "v0.5.1", runner=Runner())
    left = "\n".join(pinpass.feature_moves(p).left)
    assert "feat-c" in left and "wi-c1 doing" in left and "feat-e" in left and "feat-f" not in left


def test_the_skeletons_say_the_facts_and_leave_the_rest_to_do(brain, capsys):
    runner = Runner()
    code, out = _write(brain, runner, capsys)
    adr = (brain / "notes" / "decisions.md").read_text(encoding="utf-8")
    journal = (brain / "notes" / "journal.md").read_text(encoding="utf-8")
    assert code == 0 and adr.count("Engine pinned at v0.5.1") == 1 and journal.count("Engine pinned at v0.5.1") == 1
    assert "Later things" in adr and "v0.5.0" in adr and "**Why.** TODO" in adr and "**Revisit if.** TODO" in adr
    assert "**Target compatibility.** TODO" in adr
    assert "0.5.1 step 1: Declare the new store" in " ".join(journal.split()) and "TODO" in journal
    assert runner.ran == [["adr", "new"], ["sync", "--offline"]]   # the views last: they read what was written before
    assert runner.env["BRAIN_CONFIG"] == str(brain / "config.json")
    assert "warning: a view kept" in out and "view: x written" not in out


def test_a_second_run_only_renders_again(brain, capsys):
    _write(brain, Runner(), capsys)
    features.set_feature(brain / "notes" / "graph", "feat-a", ["status=partial"])   # the review lowers one
    logs = [(brain / "notes" / f).read_bytes() for f in ("decisions.md", "journal.md")]
    runner = Runner()
    code, out = _write(brain, runner, capsys)
    assert code == 0 and runner.ran == [["sync", "--offline"]]
    assert _statuses(brain)["feat-a"] == "partial"   # a hand change after the skeletons stands
    assert [(brain / "notes" / f).read_bytes() for f in ("decisions.md", "journal.md")] == logs


def test_an_interrupted_run_says_where_it_stopped_and_the_same_command_resumes(brain, capsys, monkeypatch):
    def refused(*a, **k):
        raise notes.NotesError("the journal is locked")
    with monkeypatch.context() as m:
        m.setattr(notes, "journal_add", refused)
        code, out = _write(brain, Runner(), capsys)
    assert code == 1 and "journal  failed" in out and "the journal is locked" in out and "sync     not run" in out
    assert "stopped  at journal" in out and "the same command" in out
    p = release.pin_plan(brain, "v0.5.1", runner=Runner())
    assert (p.prev, p.base) == ("v0.5.1", "v0.5.0")   # config.json moved: the old pin is the default branch's
    assert p.upgrade == ["0.5.1 step 1: Declare the new store"]
    steps = pinpass.steps(p, runner=Runner())
    assert [s.state for s in steps] == ["same", "same", "todo", "todo"]
    assert pinpass.resumed(p, steps) == "resume   from journal: the steps before it are done"
    runner = Runner()
    assert _write(brain, runner, capsys)[0] == 0 and runner.ran == [["sync", "--offline"]]


def test_a_sync_refused_is_a_stop_with_its_reason(brain, capsys):
    code, out = _write(brain, Runner(sync=1), capsys)
    assert code == 1 and "sync     failed (exit 1)" in out and "refused" in out and "stopped  at sync" in out


def test_a_pin_the_default_branch_holds_writes_no_record(brain, capsys):
    _git(brain, "switch", "-q", "main")
    release.pin_write(release.pin_plan(brain, "v0.5.1", runner=Runner()))
    _git(brain, "commit", "-qam", "pin")
    _git(brain, "switch", "-qC", "chore/later")
    p = release.pin_plan(brain, "v0.5.1", runner=Runner())
    assert [s.state for s in pinpass.steps(p, runner=Runner())] == ["skip", "skip", "skip", "todo"]


def test_an_unread_changelog_sets_no_status_and_does_not_stop_the_pass(brain, capsys, monkeypatch):
    monkeypatch.setattr(update, "changelog", lambda *a, **k: None)
    code, out = _write(brain, Runner(), capsys)
    assert code == 0 and _statuses(brain) == FEATURES
    assert "Engine pinned at v0.5.1" in (brain / "notes" / "decisions.md").read_text(encoding="utf-8")


def test_a_brain_with_no_store_and_no_logs_has_nothing_to_run(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps(CONFIG), encoding="utf-8")
    p = release.pin_plan(tmp_path, "v0.5.1", runner=Runner())
    assert [s.state for s in pinpass.steps(p, runner=Runner())] == ["skip"] * 4


def test_a_store_that_does_not_read_is_refused_before_the_pin_moves(brain, capsys, monkeypatch):
    monkeypatch.setattr(release, "waiting_prs", lambda root, tag, runner=None: ([], ""))
    (brain / "notes" / "graph" / "schema.yaml").write_text("node_types: [Feature", encoding="utf-8")
    before = (brain / "config.json").read_bytes()
    assert cli.main(["release", "pin", "v0.5.1", "--planning", str(brain), "--write"]) == 2
    assert "do not read" in capsys.readouterr().err and (brain / "config.json").read_bytes() == before


def test_the_command_runs_the_pass_and_json_plans_it(brain, capsys, monkeypatch):
    runner = Runner()
    monkeypatch.setattr(release, "waiting_prs", lambda root, tag, runner=None: ([], ""))
    monkeypatch.setattr(pinpass, "RUNNER", runner)
    base = ["release", "pin", "v0.5.1", "--planning", str(brain)]
    assert cli.main([*base, "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["base"] == "v0.5.0" and [s["step"] for s in data["steps"]] == ["features", "adr", "journal", "sync"]
    assert cli.main(base) == 0
    assert "run      sync:" in capsys.readouterr().out and runner.ran == []
    assert cli.main([*base, "--write"]) == 0
    assert runner.ran == [["adr", "new"], ["sync", "--offline"]]
    runner.sync = 1
    capsys.readouterr()
    assert cli.main([*base, "--write"]) == 1
    out = capsys.readouterr().out
    assert "resume   from sync" in out and "stopped  at sync" in out
    _git(brain, "add", "-A")
    _git(brain, "commit", "-qm", "x")
    _git(brain, "switch", "-q", "main")
    assert cli.main([*base, "--write"]) == 2   # nothing written on the default branch

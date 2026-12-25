"""wi-brain-pin-pr-one-pass, first slice: brain release pin vX.Y.Z --write runs the whole mechanical part of a pin PR
(brain.pinpass): the pin, the features' statuses from the release's changelog, the ADR and journal skeletons, then
brain sync, each step idempotent, an interrupted run resumed by the same command (docs/release.md, « 4. The pin and
the machines »)."""

import json
import subprocess
from dataclasses import replace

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
FEATURES = {"feat-a": "planned", "feat-b": "planned", "feat-c": "planned", "feat-dd": "planned", "feat-ee": "planned",
            "feat-f": "planned", "feat-gg": "have", "feat-hh": "no"}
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
                f"{'other' if f == 'feat-ee' else 'engine'}}}}}\n" for f, s in FEATURES.items()), encoding="utf-8")
    (store / "edges" / "features.yaml").write_text(
        "".join(f"- {{from: {i}, to: feat-{i[3] * (1 + (i[3] in 'egh'))}, type: delivers}}\n" for i in ITEMS), encoding="utf-8")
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
    assert "feat-c" in left and "wi-c1 doing" in left and "feat-ee" in left and "feat-f" not in left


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
    assert "no Upgrade step after v0.5.0" in "\n".join(release.pin_lines(replace(p, upgrade=[])))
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


def test_an_unread_changelog_settles_nothing_the_next_run_sets_the_statuses(brain, capsys, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(update, "changelog", lambda *a, **k: None)
        code, out = _write(brain, Runner(), capsys)
    assert code == 0 and _statuses(brain) == FEATURES
    for log in ("decisions.md", "journal.md"):
        text = " ".join((brain / "notes" / log).read_text(encoding="utf-8").split())
        assert f"TODO: {pinpass.UNREAD}" in text
    p = release.pin_plan(brain, "v0.5.1", runner=Runner())
    steps = pinpass.steps(p, runner=Runner())
    assert [s.state for s in steps] == ["todo", "same", "same", "todo"] and pinpass.UNREAD in steps[2].line
    assert p.upgrade == ["0.5.1 step 1: Declare the new store"]
    assert _write(brain, Runner(), capsys)[0] == 0 and _statuses(brain)["feat-a"] == "have"


@pytest.mark.parametrize("split", [False, True])
def test_a_tag_pinned_again_after_a_rollback_gets_its_own_records(brain, capsys, split):
    if split:
        for log in ("decisions", "journal"):
            (brain / "notes" / log).mkdir()
            (brain / "notes" / log / "README.md").write_text("x\n", encoding="utf-8")
    assert _write(brain, Runner(), capsys)[0] == 0
    _git(brain, "add", "-A")
    _git(brain, "commit", "-qm", "pin")
    _git(brain, "switch", "-q", "main")
    _git(brain, "merge", "-q", "chore/pin")
    config = brain / "config.json"
    config.write_text("v0.5.0".join(config.read_text(encoding="utf-8").split("v0.5.1")), encoding="utf-8")
    _git(brain, "commit", "-qam", "rollback")
    _git(brain, "switch", "-qc", "chore/again")
    runner = Runner()
    assert _write(brain, runner, capsys)[0] == 0 and runner.ran == [["adr", "new"], ["sync", "--offline"]]
    _git(brain, "add", "-A")
    _git(brain, "commit", "-qm", "pin again")
    assert _write(brain, runner := Runner(), capsys)[0] == 0 and runner.ran == [["sync", "--offline"]]
    titles = [s["title"] for s in notes.log_sections(brain / "notes" / "journal.md", "journal")]
    assert titles == ["Engine pinned at v0.5.1"] * 2


def _moves(brain, monkeypatch, text):
    monkeypatch.setattr(update, "changelog", lambda repo, tag, since, opener=None:
                        update.sections(text, since, tag[1:]))
    return pinpass.feature_moves(release.pin_plan(brain, "v0.5.1", runner=Runner()))


def test_of_two_releases_the_newer_one_s_word_counts(brain, monkeypatch):
    config = brain / "config.json"
    config.write_text("v0.4.0".join(config.read_text(encoding="utf-8").split("v0.5.0")), encoding="utf-8")
    text = "## 0.5.1 — d — t\n\n- feat-dd: have\n\n## 0.5.0 — d — t\n\n- feat-dd: partial\n"
    assert _moves(brain, monkeypatch, text).to_set == [("feat-dd", "planned", "have")]


def test_an_item_done_after_the_tag_keeps_its_feature_partial(brain, monkeypatch):
    """main is often ahead of the tag at pin time: an item done there is not in the release yet."""
    text = "## 0.5.1 — d — t\n\n- A (`wi-a1`).\n"
    got = _moves(brain, monkeypatch, text)
    assert got.to_set == [("feat-a", "planned", "partial")]
    assert got.left == ["feat-a is partial, not have: done, not named by the changelog: wi-a2"]
    earlier = _moves(brain, monkeypatch, text + "\n## 0.4.0 — d — t\n\n- A, first (`wi-a2`).\n")
    assert earlier.to_set == [("feat-a", "planned", "have")] and earlier.left == []   # shipped before the old pin
    features.set_feature(brain / "notes" / "graph", "feat-a", ["status=partial"])
    got = _moves(brain, monkeypatch, text)
    assert got.to_set == [] and got.left == ["feat-a stays partial: done, not named by the changelog: wi-a2"]


def test_a_registry_that_does_not_parse_ends_with_its_reason(brain, capsys, monkeypatch):
    monkeypatch.setattr(release, "waiting_prs", lambda root, tag, runner=None: ([], ""))
    (brain / "projects.yaml").write_text("projects: [\n", encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(brain / "projects.yaml"))
    before = (brain / "config.json").read_bytes()
    for more in ([], ["--write"]):
        assert cli.main(["release", "pin", "v0.5.1", "--planning", str(brain), *more]) == 2
        assert "do not read" in capsys.readouterr().err
    assert (brain / "config.json").read_bytes() == before


def test_a_branch_cut_before_the_pin_merged_is_told_to_update(brain, capsys, monkeypatch):
    monkeypatch.setattr(release, "waiting_prs", lambda root, tag, runner=None: ([], ""))
    _git(brain, "switch", "-q", "main")
    config = brain / "config.json"
    config.write_text("v0.5.1".join(config.read_text(encoding="utf-8").split("v0.5.0")), encoding="utf-8")
    _git(brain, "commit", "-qam", "pin")
    _git(brain, "switch", "-q", "chore/pin")
    logs = [(brain / "notes" / f).read_bytes() for f in ("decisions.md", "journal.md")]
    assert cli.main(["release", "pin", "v0.5.1", "--planning", str(brain), "--write"]) == 2
    assert "the default branch holds it already: update this branch" in capsys.readouterr().err
    assert [(brain / "notes" / f).read_bytes() for f in ("decisions.md", "journal.md")] == logs
    assert "v0.5.0" in config.read_text(encoding="utf-8")


def test_an_unread_changelog_claims_no_release(brain, monkeypatch):
    """A mistyped tag has no changelog to read either: its ADR does not say it is released."""
    def context():
        step = next(s for s in pinpass.steps(release.pin_plan(brain, "v0.5.1", runner=Runner()), runner=Runner())
                    if s.name == "adr")
        return step.argv[step.argv.index("--context") + 1]
    assert "v0.5.1 is released" in context()
    monkeypatch.setattr(update, "changelog", lambda *a, **k: None)
    assert "released" not in context() and pinpass.UNREAD in context()


def test_a_status_declared_and_not_set_is_said_with_why(brain, monkeypatch):
    got = _moves(brain, monkeypatch, "## 0.5.1 — d — t\n\n- feat-hh: have; feat-gg: partial; feat-zz: have; feat-ee: "
                                     "have\n")
    left = "\n".join(got.left)
    assert got.to_set == [] and len(got.left) == 4
    assert "feat-hh stays no: the owner's no" in left and "feat-gg stays have: the changelog says partial" in left
    assert "no such feature" in left and "feat-ee stays planned: a PR of engine" in left


def test_the_engine_s_repo_goes_by_the_name_the_brain_gives_it(brain, monkeypatch, tmp_path):
    from brain import projects, public
    monkeypatch.setattr(projects, "repos_of", lambda p: [projects.Repo("other", tmp_path)])
    monkeypatch.setattr(public, "remote_of", lambda path, cfg, name: ("", "Owner/Engine"))
    got = _moves(brain, monkeypatch, "## 0.5.1 — d — t\n\n- feat-ee: have; feat-dd: have\n")
    assert got.to_set == [("feat-ee", "planned", "have")] and got.left[0].startswith("feat-dd stays planned")


def test_no_default_branch_found_is_never_taken_for_a_merged_pin(brain, capsys):
    _git(brain, "branch", "-m", "main", "trunk")
    release.pin_write(release.pin_plan(brain, "v0.5.1", runner=Runner()))
    assert release.pin_plan(brain, "v0.5.1", runner=Runner()).base == "v0.5.0"   # HEAD's, while not committed
    _git(brain, "commit", "-qam", "pin")
    p = release.pin_plan(brain, "v0.5.1", runner=Runner())
    assert "no default branch" in pinpass.steps(p, runner=Runner())[1].line


def test_a_log_that_does_not_decode_is_refused(brain):
    (brain / "notes" / "journal.md").write_bytes(b"# Journal \xe9\n")
    with pytest.raises(release.ReleaseError, match="do not read"):
        pinpass.steps(release.pin_plan(brain, "v0.5.1", runner=Runner()), runner=Runner())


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
    assert "again    only sync is left" in out and "stopped  at sync" in out
    _git(brain, "add", "-A")
    _git(brain, "commit", "-qm", "x")
    _git(brain, "switch", "-q", "main")
    assert cli.main([*base, "--write"]) == 2   # nothing written on the default branch

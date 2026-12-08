"""brain.compiled (wi-brain-compiled-content, spec one-brain §4.7 and §8 bis): the job writes the snapshot of main's
rules and each level within its budget; the session start reads only those files, in bash builtins."""

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

import brain
from brain import cli, compiled, config
from conftest import git_init, run_git

SUBJECTS = Path(__file__).parent / "fixtures" / "rules-diff" / "subjects.yaml"
PLUGIN = Path(brain.__file__).resolve().parent / "adapters" / "claude"
HOOKS = PLUGIN / "hooks"

GLOBAL = """# Ada's rules

## Git

- Never commit without being asked. <!-- lock -->
- Don't ever commit unless asked.

## Style

- Write commits in English.
- Prefer short sentences,
  and plain words.

A paragraph of taste.
"""


def _brain(tmp_path, cfg_extra=None, rules=GLOBAL) -> Path:
    repo = git_init(tmp_path / "brain")
    shutil.copy(SUBJECTS, repo / "subjects.yaml")
    (repo / "rules.md").write_text(rules, encoding="utf-8")
    data = {"v": 1, "identity": {"owner": "Ada"}, "rules": ["rules.md"], "rules_diff": {"subjects": "subjects.yaml"},
            **(cfg_extra or {})}
    (repo / "config.json").write_text(json.dumps(data), encoding="utf-8")
    (repo / "projects.yaml").write_text("ada:\n  root: .\n", encoding="utf-8")
    run_git(repo, "add", "-A")
    run_git(repo, "commit", "-q", "-m", "rules")
    return repo


@pytest.fixture
def ada(tmp_path, monkeypatch, brain_home):
    if not shutil.which("git"):
        pytest.skip("git not available")
    from conftest import GIT_ENV

    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    repo = _brain(tmp_path)
    monkeypatch.setenv("BRAIN_CONFIG", str(repo / "config.json"))
    Path(brain_home).mkdir(parents=True, exist_ok=True)
    return repo


def _cfg(repo):
    return config.load(repo)


# --- the units ---

def test_units_are_headings_blanks_and_rules_classed_by_the_subject_list():
    subs = __import__("brain.rulesdiff", fromlist=["x"]).load_subjects(SUBJECTS)
    segs = compiled.segments(GLOBAL, subs)
    assert compiled.join(segs) == GLOBAL
    rules = [(s.line, s.cls) for s in segs if s.cls not in ("heading", "blank")]
    assert rules == [(5, "lock"), (6, "guardrail"), (10, "preference"), (11, "preference"), (14, "preference")]
    # with no subject list nothing is a preference: nothing is ever cut, and a subagent gets every rule
    assert {s.cls for s in compiled.segments(GLOBAL) if s.cls not in ("heading", "blank")} == {"lock", "guardrail"}


def test_a_heading_left_with_no_rule_is_dropped():
    segs = [s for s in compiled.segments(GLOBAL, None) if s.heading != "Style" or s.cls in ("heading", "blank")]
    assert "## Style" not in compiled.join(segs)
    assert "\n\n\n" not in compiled.join(segs)


# --- the budget ---

def _levels(text, subs=None):
    return {"global": compiled.segments(text, subs, "global"), "machine": [], "project": []}


def test_a_level_over_its_cap_holds_its_preferences_out_from_its_end(tmp_path):
    subs = __import__("brain.rulesdiff", fromlist=["x"]).load_subjects(SUBJECTS)
    index = tmp_path / "index.md"
    text = GLOBAL + "\n- A first long preference, " + "words " * 40 + "\n- A second, " + "words " * 40 + "\n"
    kept = [s for s in compiled.segments(text, subs) if s.line < 16]
    cap = len(compiled.join(kept) + compiled.held_line(2, index))   # room for all but the last two preferences
    caps = {"global": cap, "machine": 100, "project": 100}
    out, held, over = compiled.fit(_levels(text, subs), {}, caps, 10000, index)
    assert [s.line for s in held] == [16, 17] and not over
    assert "Never commit" in out["global"] and "Write commits in English" in out["global"]
    assert "2 preference rule(s) held out" in out["global"] and "index.md" in out["global"]
    assert len(out["global"]) <= cap


def test_a_lock_or_a_guardrail_is_never_cut_even_over_the_budget(tmp_path):
    subs = __import__("brain.rulesdiff", fromlist=["x"]).load_subjects(SUBJECTS)
    caps = {"global": 20, "machine": 100, "project": 100}
    out, held, over = compiled.fit(_levels(GLOBAL, subs), {}, caps, 10000, tmp_path / "i.md")
    assert over and {s.cls for s in held} == {"preference"}
    assert "Never commit" in out["global"] and "Don't ever commit" in out["global"]


def test_the_total_cuts_the_global_level_first_and_keeps_the_local_ones(tmp_path):
    subs = __import__("brain.rulesdiff", fromlist=["x"]).load_subjects(SUBJECTS)
    levels = _levels(GLOBAL + "\n- A long preference, " + "words " * 60 + "\n", subs)
    levels["machine"] = compiled.segments("- Prefer bash on this machine.\n", subs, "machine")
    caps = dict(compiled.CAPS)
    whole = sum(len(compiled.join(v)) for v in levels.values())
    out, held, over = compiled.fit(levels, {}, caps, whole - 10, tmp_path / "i.md")
    assert held and {s.level for s in held} == {"global"}
    assert out["machine"] == "- Prefer bash on this machine.\n" and not over


def test_the_caps_are_bounded_by_claude_codes_cut(ada):
    st = compiled.settings(config.Config(None, ada, {"compiled": {"on": True, "caps": {"global": 20000,
                                                                                         "machine": 500}}}))
    assert st.on and st.caps["global"] == compiled.CAPS["global"] and st.caps["machine"] == 500
    assert compiled.settings(config.Config(None, ada, {})).on is False


# --- the job ---

def test_the_snapshot_is_mains_commit_never_the_working_copy(ada, brain_home):
    (ada / "rules.md").write_text("- An edit not committed.\n", encoding="utf-8")
    state = compiled.run(_cfg(ada), fetch=False)
    home = Path(brain_home)
    sha = run_git(ada, "rev-parse", "HEAD").strip()
    assert state["sha"] == sha and state["ref"] == "main" and state["fetch"] == "skipped"
    assert (home / "content" / "current" / "sha").read_text(encoding="utf-8").strip() == sha
    text = (home / "compiled" / "_default" / "global.txt").read_text(encoding="utf-8")
    assert "Never commit" in text and "not committed" not in text
    assert sorted(p.name for p in (home / "content" / "current").iterdir()) == [
        "config.json", "meta.json", "rules.md", "sha", "subjects.yaml"]


def test_a_failed_fetch_is_said_in_one_line_and_the_last_state_kept(ada, brain_home, tmp_path):
    run_git(ada, "remote", "add", "origin", str(tmp_path / "nowhere"))
    run_git(ada, "update-ref", "refs/remotes/origin/main", "HEAD")
    state = compiled.run(_cfg(ada))
    assert state["fetch"] == "failed" and state["ref"] == "origin/main"
    text = (Path(brain_home) / "compiled" / "_default" / "global.txt").read_text(encoding="utf-8")
    assert text.startswith("Offline: these are the rules of main@") and text.count("Offline") == 1
    assert "Never commit" in text


def test_a_fetched_ref_is_read_after_the_fetch(ada, brain_home, tmp_path):
    bare = git_init(tmp_path / "remote.git", bare=True)
    run_git(ada, "remote", "add", "origin", str(bare))
    run_git(ada, "push", "-q", "origin", "main")
    other = tmp_path / "other"
    run_git(tmp_path, "clone", "-q", str(bare), str(other))
    (other / "rules.md").write_text("- Never commit without being asked.\n- A rule merged elsewhere.\n",
                                    encoding="utf-8")
    run_git(other, "commit", "-qam", "more")
    run_git(other, "push", "-q", "origin", "main")
    state = compiled.run(_cfg(ada))
    assert state["fetch"] == "ok" and state["sha"] == run_git(other, "rev-parse", "HEAD").strip()
    assert "merged elsewhere" in (Path(brain_home) / "compiled" / "_default" / "global.txt").read_text(
        encoding="utf-8")


def test_a_frozen_ref_is_never_fetched(ada, brain_home):
    sha = run_git(ada, "rev-parse", "HEAD").strip()
    cfg = config.Config(_cfg(ada).file, ada, {**_cfg(ada).data, "compiled": {"on": True, "ref": sha}})
    state = compiled.run(cfg)
    assert state["fetch"] == "frozen" and state["sha"] == sha


def test_the_machine_level_is_its_own_file_and_its_dated_facts(ada, brain_home):
    home = Path(brain_home)
    (home / "machine").mkdir()
    (home / "machine" / "rules.md").write_text("- Prefer bash on this machine.\n", encoding="utf-8")
    (home / "facts.json").write_text(json.dumps({"v": 1, "machine": "Box-1", "at": "2026-12-01T10:00:00Z", "facts": {
        "os": {"value": "windows"}, "gpu": {"value": True}, "ecc": {"value": None}, "cpu_cores": {"value": 8},
        "serial": {"value": "SECRET-123"}}}), encoding="utf-8")
    compiled.run(_cfg(ada), fetch=False)
    text = (home / "compiled" / "_default" / "machine.txt").read_text(encoding="utf-8")
    assert text == ("- Prefer bash on this machine.\nThis machine, box-1 (facts of 2026-12-01): os windows, gpu yes, "
                    "cpu_cores 8.\n")
    sub = (home / "compiled" / "_default" / "subagent.txt").read_text(encoding="utf-8")
    assert "Never commit" in sub and "Don't ever commit" in sub and "Write commits in English" not in sub
    assert sub.endswith("cpu_cores 8.\n") and "SECRET" not in sub


def test_a_project_file_reaches_its_project_only(ada, brain_home, tmp_path):
    """The counted set per project: two projects in the fixture, one's file never in the other's text."""
    home = Path(brain_home)
    (tmp_path / "alpha").mkdir()
    (tmp_path / "beta").mkdir()
    (ada / "projects.yaml").write_text(
        f"alpha: {{root: {(tmp_path / 'alpha').as_posix()}}}\n"
        f"beta: {{root: {(tmp_path / 'beta').as_posix()}}}\n", encoding="utf-8")
    (home / "machine" / "projects").mkdir(parents=True)
    (home / "machine" / "projects" / "alpha.md").write_text("- Alpha's local rule.\n", encoding="utf-8")
    state = compiled.run(_cfg(ada), fetch=False)
    assert state["projects"] == ["_default", "alpha"]
    assert (home / "compiled" / "alpha" / "project.txt").read_text(encoding="utf-8") == "- Alpha's local rule.\n"
    assert (home / "compiled" / "_default" / "project.txt").read_text(encoding="utf-8") == ""
    assert compiled.project_for(_cfg(ada), tmp_path / "alpha" / "src") == "alpha"
    assert compiled.project_for(_cfg(ada), tmp_path / "beta") == "_default"
    assert compiled.project_for(_cfg(ada), tmp_path / "alphabet") == "_default"


def test_a_floor_only_machine_gets_no_machine_or_project_level(ada, brain_home):
    home = Path(brain_home)
    (home / "machine").mkdir()
    (home / "machine" / "rules.md").write_text("- Prefer bash on this machine.\n", encoding="utf-8")
    cfg = _cfg(ada)
    cfg = config.Config(cfg.file, cfg.root, {**cfg.data, "floor": {"only": True}})
    compiled.run(cfg, fetch=False)
    assert (home / "compiled" / "_default" / "machine.txt").read_text(encoding="utf-8") == ""


def test_the_heartbeat_holds_counts_and_filtered_names_only(ada, brain_home):
    home = Path(brain_home)
    (home / "memory-sync").mkdir()
    (home / "memory-sync" / "last.json").write_text(json.dumps({
        "at": "2026-12-08T12:00:00Z", "result": "ok", "imported": ["a", "b"], "exported": ["c"], "conflicts": [],
        "hits": ["memory/x.md"], "pr": "https://github.com/x/y/pull/1", "branch": "memory/box/2026-12-08"}),
        encoding="utf-8")
    compiled.run(_cfg(ada), fetch=False)
    hb = json.loads((home / "heartbeat.json").read_text(encoding="utf-8"))
    assert hb["memory"] == {"at": "2026-12-08T12:00:00Z", "result": "ok", "imported": 2, "exported": 1,
                            "conflicts": 0, "held": 1, "left": 0}
    assert "github" not in json.dumps(hb) and "memory/x" not in json.dumps(hb)
    assert hb["engine"] == brain.__version__ and len(hb["rules"]["sha"]) == 12


def test_status_machines_reads_the_branches_and_alerts_a_silent_one(ada, brain_home, tmp_path, capsys):
    compiled.run(_cfg(ada), fetch=False)
    old = {"v": 1, "machine": "hub", "at": "2026-11-01T00:00:00Z", "engine": "0.9.0", "engine_min_ok": True,
           "rules": {"sha": "abc", "fetch": "ok", "at": ""}, "memory": {}}
    run_git(ada, "checkout", "-q", "-b", "machines/hub")
    (ada / "machines" / "hub").mkdir(parents=True)
    (ada / "machines" / "hub" / "heartbeat.json").write_text(json.dumps(old), encoding="utf-8")
    run_git(ada, "add", "-A")
    run_git(ada, "commit", "-qm", "heartbeat")
    run_git(ada, "update-ref", "refs/remotes/origin/machines/hub", "HEAD")
    run_git(ada, "checkout", "-q", "main")
    rows = {r["machine"]: r for r in compiled.machines(_cfg(ada))}
    assert len(rows) == 2 and rows["hub"]["silent"] and rows["hub"]["source"] == "origin/machines/hub"
    mine = next(r for name, r in rows.items() if name != "hub")
    assert not mine["silent"] and mine["source"] == "local"
    out = "\n".join(compiled.render_machines(list(rows.values())))
    assert out.startswith("ALERT: silent for more than 7 days: hub\n")
    assert cli.main(["--root", str(ada), "status", "--machines", "--json"]) == 0
    assert "hub" in [r["machine"] for r in json.loads(capsys.readouterr().out)]


# --- the commands ---

def test_rules_compile_and_explain(ada, brain_home, capsys):
    assert cli.main(["rules", "compile", "--no-fetch"]) == 0
    out = capsys.readouterr().out
    assert "compiled main@" in out and "compiled.on is off" in out
    assert cli.main(["rules", "explain"]) == 0
    out = capsys.readouterr().out
    assert "global" in out and "lock 1, guardrail 1, preference 3" in out
    assert cli.main(["rules", "explain", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["meta"]["levels"]["global"]["units"]["lock"] == 1
    assert cli.main(["rules", "compile", "--clear"]) == 0
    assert "removed" in capsys.readouterr().out and not (Path(brain_home) / "compiled").exists()
    assert cli.main(["rules", "explain"]) == 0
    assert "nothing compiled here" in capsys.readouterr().out


def test_explain_check_fails_when_a_guardrail_is_over_the_budget(ada, brain_home, capsys):
    cfg = json.loads((ada / "config.json").read_text(encoding="utf-8"))
    cfg["compiled"] = {"on": True, "caps": {"global": 30}}
    (ada / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    assert cli.main(["rules", "compile", "--no-fetch"]) == 0
    assert "over the budget" in capsys.readouterr().out
    assert cli.main(["rules", "explain"]) == 0
    capsys.readouterr()
    assert cli.main(["rules", "explain", "--check"]) == 1


def test_compile_without_a_commit_exits_2(tmp_path, monkeypatch, brain_home, capsys):
    (tmp_path / "config.json").write_text('{"v": 1, "identity": {"owner": "Ada"}}', encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(tmp_path / "config.json"))
    git_init(tmp_path)
    assert cli.main(["rules", "compile", "--no-fetch"]) == 2
    assert "brain rules compile:" in capsys.readouterr().err


# --- the SessionEnd hook ---

def test_session_end_starts_the_job_once_a_minute_when_on(ada, brain_home, monkeypatch):
    cfg = json.loads((ada / "config.json").read_text(encoding="utf-8"))
    spawned = []
    assert compiled.session_end(spawn=spawned.append) == "" and not spawned   # off: nothing
    cfg["compiled"] = {"on": True}
    (ada / "config.json").write_text(json.dumps(cfg), encoding="utf-8")
    assert compiled.session_end(spawn=spawned.append) == "started" and len(spawned) == 1
    assert compiled.session_end(spawn=spawned.append) == "" and len(spawned) == 1
    assert "hook_main(['run'])" in spawned[0][-1]


def test_session_end_off_clears_what_is_left(ada, brain_home):
    compiled.run(_cfg(ada), fetch=False)
    assert compiled.session_end(spawn=lambda argv: None) == "cleared"
    assert not (Path(brain_home) / "compiled").exists()


def test_the_hook_never_fails(monkeypatch, brain_home):
    def boom(*a, **k):
        raise RuntimeError("x")

    monkeypatch.setattr(compiled, "session_end", boom)
    assert compiled.hook_main(["session-end"], stdin=__import__("io").BytesIO(b"{}")) == 0
    assert "compiled-session-end: RuntimeError" in (Path(brain_home) / "ledger" / "errors.log").read_text(
        encoding="utf-8")


# --- the bash hooks (the render of the level hooks and the job under compiled.on: test_render.py) ---

def _bash():
    bash = shutil.which("bash")
    if not bash:
        pytest.skip("bash not available")
    return bash


def _hook(script, args, env, cwd=None, stdin=""):
    full = {k: v for k, v in os.environ.items() if k not in ("BRAIN_CONFIG", "CLAUDE_BRAIN_DIR")}
    full.update({"CLAUDE_PLUGIN_ROOT": PLUGIN.as_posix(), **env})
    r = subprocess.run([_bash(), (HOOKS / script).as_posix(), *args], capture_output=True, text=True, env=full,
                       cwd=cwd, input=stdin, encoding="utf-8", check=True, timeout=60)
    return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout.strip() else None


def test_compile_sh_runs_the_decision_and_prints_nothing(ada, brain_home):
    """The SessionEnd launcher: Python decides (compiled.on off here: the folder left is removed), prints nothing,
    exits 0; with no Python found it does nothing and still exits 0."""
    import sys

    compiled.run(_cfg(ada), fetch=False)
    env = {"BRAIN_CONFIG": str(ada / "config.json"), "BRAIN_HOME": str(brain_home), "BRAIN_PYTHON": sys.executable}
    assert _hook("compile.sh", [], env, stdin='{"session_id": "s-1"}') is None
    assert not (Path(brain_home) / "compiled").exists()
    compiled.run(_cfg(ada), fetch=False)
    none = {**env, "BRAIN_PYTHON": "", "BRAIN_HOME": str(Path(brain_home) / "elsewhere"), "PATH": "/nowhere"}
    assert _hook("compile.sh", [], none) is None
    assert (Path(brain_home) / "compiled").exists()


def _on(repo, on=True):
    data = json.loads((repo / "config.json").read_text(encoding="utf-8"))
    data["compiled"] = {"on": on, "caps": {"machine": 500}}
    (repo / "config.json").write_text(json.dumps(data, indent=1), encoding="utf-8")


def test_inject_rules_reads_the_compiled_global_level_only_when_on(ada, brain_home):
    _on(ada)
    compiled.run(_cfg(ada), fetch=False)
    (ada / "rules.md").write_text("- A working-copy edit.\n", encoding="utf-8")
    env = {"BRAIN_CONFIG": str(ada / "config.json"), "BRAIN_HOME": str(brain_home)}
    start = _hook("inject-rules.sh", ["SessionStart"], env)
    assert "Never commit" in start and "working-copy edit" not in start
    sub = _hook("inject-rules.sh", ["SubagentStart"], env)
    assert "Never commit" in sub and "Write commits in English" not in sub
    _on(ada, on=False)   # off: the rules as before, at once, compiled folder or not
    assert _hook("inject-rules.sh", ["SessionStart"], env) == "- A working-copy edit.\n"


def test_inject_rules_says_when_the_compiled_rules_are_stale(ada, brain_home):
    _on(ada)
    compiled.run(_cfg(ada), fetch=False)
    (Path(brain_home) / "compiled" / "stamp").write_text(f"{int(time.time()) - 9 * 86400}\n", encoding="utf-8")
    env = {"BRAIN_CONFIG": str(ada / "config.json"), "BRAIN_HOME": str(brain_home)}
    text = _hook("inject-rules.sh", ["SessionStart"], env)
    assert text.startswith("The compiled rules are 9 days old")


def test_inject_level_prints_its_level_for_the_folders_project(ada, brain_home, tmp_path):
    home = Path(brain_home)
    (tmp_path / "alpha" / "src").mkdir(parents=True)
    (ada / "projects.yaml").write_text(f"alpha: {{root: {(tmp_path / 'alpha').as_posix()}}}\n", encoding="utf-8")
    (home / "machine" / "projects").mkdir(parents=True)
    (home / "machine" / "rules.md").write_text('- A "machine" rule \\ here.\n', encoding="utf-8")
    (home / "machine" / "projects" / "alpha.md").write_text("- Alpha's local rule.\n", encoding="utf-8")
    compiled.run(_cfg(ada), fetch=False)
    _on(ada)
    env = {"BRAIN_HOME": str(brain_home), "BRAIN_CONFIG": str(ada / "config.json")}
    assert _hook("inject-level.sh", ["SessionStart", "machine"], env) == '- A "machine" rule \\ here.\n'
    _on(ada, on=False)   # off: nothing at once, the compiled folder still there
    assert _hook("inject-level.sh", ["SessionStart", "machine"], env) is None
    _on(ada)

    def event(folder):   # Claude Code's own spelling of the folder, JSON-escaped (E:\\x on Windows, /x elsewhere)
        return json.dumps({"session_id": "s-1", "cwd": str(folder)})

    assert json.loads(event(tmp_path))["cwd"] == str(tmp_path)
    assert _hook("inject-level.sh", ["SessionStart", "project"], env, stdin=event(tmp_path / "alpha" / "src")) == \
        "- Alpha's local rule.\n"
    assert _hook("inject-level.sh", ["SessionStart", "project"], env, stdin=event(tmp_path / "alphabet")) is None
    assert _hook("inject-level.sh", ["SessionStart", "project"], env, stdin=event(tmp_path)) is None
    assert _hook("inject-level.sh", ["SessionStart", "global"], env) is None   # not a level of this hook
    shutil.rmtree(home / "compiled")
    assert _hook("inject-level.sh", ["SessionStart", "machine"], env) is None


def test_the_level_hook_starts_no_process_before_the_stamp():
    """Its only subshells read config.json's compiled.on (brain_config, floor_setting), after the stamp's test: a
    machine with nothing compiled pays no fork."""
    code = "\n".join(line.split("  #")[0] for line in (HOOKS / "inject-level.sh").read_text(encoding="utf-8")
                     .splitlines() if not line.lstrip().startswith("#"))
    assert code.count("$(") == 2 and code.index('compiled/stamp" ] || exit 0') < code.index("$(")
    for word in ("tr ", "sed ", "awk ", "grep ", "dirname", "cat ", "`"):
        assert word not in code, word

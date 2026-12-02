"""The workspace at session start (wi-brain-workspace-session-start, spec-brain-workspaces 4.3): the SessionStart and
SubagentStart hook injects one banner line and only the active packs' rule deltas, each within its line budget, read
from the cached workspace; nothing outside a registered project; never fails; brain lint rules counts each pack's
lines against its budget. Fictitious names only."""

import io
import json
import os
import subprocess
import sys

import pytest
from brain import cli, lint, projects, workspace
from test_capture import PLUGIN, _bash

PACKS = """\
packs:
  core:
    core: true
    rules: [rules/global.md]
  software:
    from: engine
    projects: [demo]
    rules: [rules/packs/software.md]
  lab:
    projects: [demo]
    rules: [rules/packs/lab.md, rules/packs/gone.md]
"""


@pytest.fixture
def brain(store, monkeypatch):
    """demo (a cli at build) with the engine's software pack and a lab pack, each with a rules delta; the core's rules
    are inject-rules.sh's and never repeated here."""
    root = store.parents[1]
    monkeypatch.setenv("BRAIN_PROJECTS", str(root / "projects.yaml"))
    monkeypatch.delenv("BRAIN_CONFIG", raising=False)
    (root / "projects.yaml").write_text("demo:\n  root: .\n  lifecycle: {typologies: [cli], stage: build}\n",
                                        encoding="utf-8")
    rules = root / "source" / "rules"
    (rules / "packs").mkdir(parents=True)
    (root / "source" / "packs.yaml").write_text(PACKS, encoding="utf-8")
    (rules / "global.md").write_text("- a core rule\n", encoding="utf-8")
    (rules / "packs" / "software.md").write_bytes(b"- merge by a pull request\r\n- a test\tfor each change\r\n")
    (rules / "packs" / "lab.md").write_text("".join(f"- lab rule {i}\n" for i in range(1, 46)), encoding="utf-8")
    return root


def test_the_banner_and_each_pack_s_delta_within_its_budget(brain):
    text = workspace.session_text(brain)
    lines = text.split("\n")
    assert lines[0] == ("workspace: demo · cli · build · packs core, software, lab (brain workspace explain says "
                        "where each part comes from)")
    assert "a core rule" not in text                         # the core's rules are inject-rules.sh's
    assert "## Rules of the pack software (stage build)\n- merge by a pull request\n- a test for each change" in text
    assert "- lab rule 40\n(+5 lines past the pack's budget of 40: brain lint rules)" in text
    assert "lab rule 41" not in text
    rows = {r["pack"]: r for r in workspace.pack_rules(workspace.resolve(brain, projects.get("demo", brain)))}
    assert rows["lab"]["count"] == 45 and rows["lab"]["over"] and rows["lab"]["missing"] == ["rules/packs/gone.md"]
    assert rows["software"] == {"pack": "software", "files": ["rules/packs/software.md"], "missing": [], "budget": 40,
                                "count": 2, "over": False,
                                "text": "- merge by a pull request\n- a test for each change"}


def test_the_text_stays_within_the_hook_cap_and_a_shared_file_is_injected_once(brain):
    long = "".join(f"- {'x' * 300} {i}\n" for i in range(40))
    (brain / "source" / "rules" / "packs" / "lab.md").write_text(long, encoding="utf-8")
    (brain / "source" / "packs.yaml").write_text(
        PACKS.replace("[rules/packs/software.md]", "[rules/packs/software.md, rules/packs/lab.md]"), encoding="utf-8")
    text = workspace.session_text(brain)
    assert len(text) <= workspace.HOOK_CAP and text.endswith("at the hook's 10,000-character cap: brain lint rules)")
    rows = workspace.pack_rules(workspace.resolve(brain, projects.get("demo", brain)))
    assert [r["files"] for r in rows] == [["rules/packs/software.md", "rules/packs/lab.md"], []]   # lab.md once
    assert workspace.capped("short") == "short"
    report = lint.lint([projects.get("demo", brain)])
    assert report["sizes"][0]["workspace_chars"] > workspace.HOOK_CAP and lint.over_cap(report)
    assert "of the 10,000-character hook cap OVER: cut" in "\n".join(lint.render(report))


def test_a_missing_rules_file_is_named_by_the_lint(brain):
    report = lint.lint([projects.get("demo", brain)])
    lab = next(s for s in report["sizes"][0]["sources"] if s["kind"] == "pack" and s["owner"] == "lab")
    assert lab["missing"] == ["rules/packs/gone.md"]
    assert "missing: rules/packs/gone.md" in "\n".join(lint.render(report))


def test_a_broken_engine_is_logged_an_engine_behind_is_silent(tmp_path, monkeypatch):
    hooks = tmp_path / "plugin" / "hooks"
    hooks.mkdir(parents=True)
    (hooks / "workspace.py").write_bytes((PLUGIN / "hooks" / "workspace.py").read_bytes())
    old = tmp_path / "old" / "brain"
    old.mkdir(parents=True)
    (old / "__init__.py").write_text("", encoding="utf-8")
    (old / "workspace.py").write_text("import yaml_that_is_gone\n", encoding="utf-8")   # a broken dependency
    (old / "capture.py").write_text("def _log_error(event, exc):\n    print('logged', event, exc.name)\n",
                                    encoding="utf-8")
    run = ("import runpy, sys; sys.path.insert(0, {old!r}); sys.argv = ['workspace.py', 'SessionStart']; "
           "runpy.run_path({hook!r}, run_name='__main__')").format(old=str(old.parent), hook=str(hooks / "workspace.py"))
    out = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", run], input=b"{}", capture_output=True, timeout=60)
    assert out.returncode == 0 and out.stdout.decode().strip() == "logged workspace-start yaml_that_is_gone"
    (old / "workspace.py").write_text("X = 1\n", encoding="utf-8")   # a brain.workspace with no hook_main: behind
    out = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c", run], input=b"{}", capture_output=True, timeout=60)
    assert out.returncode == 0 and out.stdout == b""


def test_a_session_in_a_subfolder_or_a_project_s_repo_gets_its_workspace_outside_none(brain, tmp_path):
    sub = brain / "src" / "deep"
    sub.mkdir(parents=True)
    assert workspace.session_project(sub).name == "demo"
    repo = tmp_path / "demo-code"
    repo.mkdir()
    (brain / "projects.yaml").write_text(
        f"demo:\n  root: .\n  repos: [{{path: {repo.as_posix()}, name: demo-code}}]\n", encoding="utf-8")
    assert workspace.session_project(repo).name == "demo"
    elsewhere = tmp_path / "loose"
    elsewhere.mkdir()
    assert workspace.session_project(elsewhere) is None and workspace.session_text(elsewhere) == ""


def test_the_hook_prints_its_context_for_both_events_and_never_fails(brain, capsys, monkeypatch):
    for event in ("SessionStart", "SubagentStart"):
        assert workspace.hook_main([event], io.BytesIO(json.dumps({"cwd": str(brain)}).encode())) == 0
        out = json.loads(capsys.readouterr().out)["hookSpecificOutput"]
        assert out["hookEventName"] == event and out["additionalContext"].startswith("workspace: demo")
    assert workspace.hook_main(["SessionStart"], io.BytesIO(b"not json")) == 0   # cwd '.': the test's folder
    capsys.readouterr()

    def broken(cwd):
        raise RuntimeError("boom")
    monkeypatch.setattr(workspace, "session_text", broken)
    assert workspace.hook_main(["SessionStart"], io.BytesIO(b"{}")) == 0
    assert capsys.readouterr().out == ""


def test_the_hook_reads_the_cache_and_resolves_again_when_an_input_changed(brain):
    workspace.session_text(brain)
    f = workspace.cache_file("demo")
    assert f.is_file() and json.loads(f.read_text(encoding="utf-8"))["project"] == "demo"
    (brain / "source" / "packs.yaml").write_text(PACKS.replace("  lab:\n    projects: [demo]\n", "  lab:\n    "
                                                               "projects: [other]\n"), encoding="utf-8")
    assert "Rules of the pack lab" not in workspace.session_text(brain)


def test_the_launcher_from_git_bash_runs_the_engine_s_hook(brain):
    sh = _bash()
    if not sh:
        pytest.skip("no bash")
    env = dict(os.environ, BRAIN_PYTHON=sys.executable)
    out = subprocess.run([sh, str(PLUGIN / "hooks" / "workspace.sh"), "SubagentStart"],
                         input=json.dumps({"cwd": str(brain)}).encode(), capture_output=True, env=env, timeout=120)
    assert out.returncode == 0
    hso = json.loads(out.stdout.decode("utf-8"))["hookSpecificOutput"]
    assert hso["hookEventName"] == "SubagentStart" and "Rules of the pack software" in hso["additionalContext"]


def test_an_engine_without_brain_workspace_injects_nothing(tmp_path):
    """The hook file copied into a plugin ahead of the engine it runs on: an ImportError exits 0, silent."""
    fake = tmp_path / "old" / "brain"
    fake.mkdir(parents=True)
    (fake / "__init__.py").write_text("", encoding="utf-8")
    hooks = tmp_path / "plugin" / "hooks"
    hooks.mkdir(parents=True)
    (hooks / "workspace.py").write_bytes((PLUGIN / "hooks" / "workspace.py").read_bytes())
    out = subprocess.run([sys.executable, "-X", "utf8", "-I", "-c",
                          f"import runpy, sys; sys.path.insert(0, {str(tmp_path / 'old')!r}); sys.argv = "
                          f"['workspace.py', 'SessionStart']; runpy.run_path({str(hooks / 'workspace.py')!r}, "
                          "run_name='__main__')"],
                         input=b"{}", capture_output=True, timeout=60)
    assert out.returncode == 0 and out.stdout == b""


def test_hooks_json_runs_it_after_the_rules_on_both_events():
    hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    for event in ("SessionStart", "SubagentStart"):
        cmds = [h["command"] for h in hooks[event][0]["hooks"]]
        assert cmds[0].endswith(f"inject-rules.sh\" {event}") and cmds[1].endswith(f"workspace.sh\" {event}")


def test_lint_rules_counts_each_pack_against_its_budget(brain, monkeypatch, capsys):
    monkeypatch.chdir(brain)
    report = lint.lint([projects.get("demo", brain)])
    packs = {s["owner"]: s for s in report["sizes"][0]["sources"] if s["kind"] == "pack"}
    assert packs["software"]["lines"] == 2 and packs["software"]["budget"] == 40 and not packs["software"]["over"]
    assert packs["lab"]["lines"] == 45 and packs["lab"]["over"]
    assert packs["lab"]["chars"] == len(workspace.pack_rules(workspace.resolve(
        brain, projects.get("demo", brain)))[1]["text"])          # what is injected, not the whole file
    text = "\n".join(lint.render(report))
    assert "pack      lab:rules/packs/lab.md" in text and "45/40 lines OVER" in text
    assert cli.main(["--root", str(brain), "lint", "rules", "--project", "demo"]) in (0, 1)

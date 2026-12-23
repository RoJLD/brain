"""What the review of brain owner's commands found (brain #533), a test each: the switch's file refused to a session
(brain.guards), the card of a git worktree, the Accept line in two shells, a list that holds no text, a comment inside a
bracketed list, the change that would alter another field, midnight in the machine's time zone, brain check's scope."""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import date

import pytest
from brain import cli, decisions, gestures, guards, owner, owneredit, pushback

from conftest import run_git

TODAY = date(2026, 1, 15)
HEAD = "v: 1\nperson: ada\nupdated: 2026-01-02\n"
PRIORITY = "priority:\n  now: open the second tea house\n  set: 2026-01-01\n"


@pytest.fixture
def ada(tmp_path, monkeypatch):
    """Ada's brain on 2026-01-15, in her own terminal: its root."""
    for var in gestures.AGENT_ENV:
        monkeypatch.delenv(var, raising=False)
    root = tmp_path / "ada-brain"
    (root / "notes" / "graph").mkdir(parents=True)
    (root / "notes" / "owner").mkdir()
    (root / "notes" / "graph" / "schema.yaml").write_text("version: 1\n", encoding="utf-8")
    (root / "config.json").write_text(json.dumps({"v": 1, "identity": {"owner": "ada"}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(root / "config.json"))
    monkeypatch.setenv("BRAIN_NOW", "2026-01-15T12:00:00Z")
    _card(root, PRIORITY)
    return root


def _card(root, body: str):
    f = root / owner.CARD
    f.write_text(HEAD + body, encoding="utf-8", newline="\n")
    return f


def _run(root, capsys, *argv):
    code = cli.main(["--root", str(root), *argv])
    out = capsys.readouterr()
    return code, out.out, out.err


# --- the switch's file ---

@pytest.mark.parametrize("name", ["", "/pushback.json"])
def test_a_session_writes_neither_the_switchs_file_nor_its_folder(tmp_path, monkeypatch, name):
    from test_guards import bash, decide, payload, pwsh
    monkeypatch.delenv(guards.ALLOW_ENV, raising=False)
    target = pushback.state_file().parent.as_posix() + name
    pushback.state_file().parent.mkdir(parents=True)
    for reason in (bash(tmp_path, f"rm -r {target}"), bash(tmp_path, f"cp x.json {target}"),
                   pwsh(tmp_path, f"Remove-Item -Recurse {target}")):
        assert reason and "switch of the push-back" in reason
    if name:
        assert "switch of the push-back" in bash(tmp_path, f"echo x > {target}")
        for path in (target, target.replace("/owner/", "/owner/../owner/")):
            assert "switch of the push-back" in decide(payload("Write", tmp_path, file_path=path, content="{}"))
    assert bash(tmp_path, f"cat {target}") is None   # a read passes


def test_the_switch_refuses_an_agents_session_whatever_calls_it(monkeypatch):
    monkeypatch.setenv("CLAUDECODE", "1")
    with pytest.raises(pushback.PushbackError, match="refused in an agent's session"):
        pushback.switch("off", 1, {}, TODAY)
    assert not pushback.state_file().exists()


@pytest.mark.skipif(os.name == "nt" or not hasattr(os, "geteuid") or os.geteuid() == 0, reason="permission bits")
def test_a_state_or_a_card_that_cannot_be_written_is_said(ada, capsys):
    folder = pushback.state_file().parent
    folder.mkdir(parents=True)
    for locked, argv in ((folder, ("owner", "pushback", "off")), ((ada / owner.CARD).parent, (
            "owner", "set", "goals.short", "rest"))):
        locked.chmod(0o500)
        try:
            code, _, err = _run(ada, capsys, *argv)
        finally:
            locked.chmod(0o700)
        assert code == 2 and "cannot be written" in err and "nothing written" in err


@pytest.mark.skipif(os.name == "nt", reason="permission bits")
def test_a_card_kept_private_stays_private(ada, capsys):
    f = ada / owner.CARD
    f.chmod(0o600)
    assert _run(ada, capsys, "owner", "set", "goals.short", "rest")[0] == 0
    assert f.stat().st_mode & 0o777 == 0o600


# --- the card of a worktree ---

@pytest.mark.parametrize("var", ["BRAIN_CONFIG", "BRAIN_PERSONAL", "CLAUDE_BRAIN_DIR"])
def test_a_worktree_of_the_brain_has_its_own_card_whatever_a_variable_names(ada, tmp_path, capsys, monkeypatch, var):
    run_git(ada, "init", "-q", "-b", "main")
    run_git(ada, "add", "-A")
    run_git(ada, "commit", "-q", "-m", "ada")
    wt = tmp_path / "wt"
    run_git(ada, "worktree", "add", "-q", str(wt), "-b", "card")
    monkeypatch.delenv("BRAIN_CONFIG")
    monkeypatch.setenv(var, str(ada / "config.json" if var == "BRAIN_CONFIG" else ada))
    before = (ada / owner.CARD).read_bytes()
    assert "the priority was set 14 days" not in _run(wt, capsys, "check")[1]
    monkeypatch.setenv("BRAIN_NOW", "2026-02-15T12:00:00Z")
    assert "the priority was set 45 days ago" in _run(wt, capsys, "check")[1]
    code, _, err = _run(wt, capsys, "owner", "propose", "priority.now", "hire a baker", "--why", "x")
    assert code == 0, err
    assert len(decisions.load(wt)) == 1 and decisions.load(ada) == []
    assert _run(wt, capsys, "owner", "set", "priority.now", "hire a baker")[0] == 0
    assert owner.read_card(wt).data["priority"]["now"] == "hire a baker"
    assert (ada / owner.CARD).read_bytes() == before


def test_brain_check_warns_in_the_cards_brain_only_and_never_fails_for_it(ada, tmp_path, capsys, monkeypatch):
    lab = tmp_path / "lab"
    shutil.copytree(ada / "notes" / "graph", lab / "notes" / "graph")
    (lab / "config.json").write_text("{}", encoding="utf-8")   # an app's own file: no checkout of Ada's brain
    from brain.commands import check
    monkeypatch.setattr(check, "_check_store", lambda *a, **k: 0)   # nothing but the warning
    monkeypatch.setattr(check, "check_registry", lambda *a, **k: 0)
    monkeypatch.setenv("BRAIN_NOW", "2026-02-15T12:00:00Z")
    code, out, _ = _run(ada, capsys, "check")
    assert "the priority was set 45 days ago" in out and code == 0
    assert "the priority was set" not in _run(lab, capsys, "check")[1]


# --- the Accept line ---

VALUES = ["hire a baker", "no call in l'atelier", "no call in l\u2019atelier", "50% of $HOME", "a,b", "@home", "--help",
          "tea (green)", "a; b"]


@pytest.mark.parametrize("shell", ["bash", "pwsh"])
def test_the_accept_line_is_read_alike_by_both_shells(tmp_path, shell):
    exe = shutil.which(shell)
    if not exe or (shell == "bash" and os.name == "nt"):   # Windows' bash may be WSL's, which has another python
        pytest.skip(f"no {shell}")
    script = tmp_path / "argv.py"
    script.write_text("import json, sys\nprint(json.dumps(sys.argv[1:]))\n", encoding="utf-8")
    line = owneredit._command("constraints", VALUES, True)
    assert "in bash" not in line and "\n" not in line
    call = line.replace("brain owner set", f"{'& ' if shell == 'pwsh' else ''}'{sys.executable}' -X utf8 '{script}'", 1)
    argv = [exe, "-NoProfile", "-Command", call] if shell == "pwsh" else [exe, "-c", call]
    out = subprocess.run(argv, capture_output=True, timeout=60)
    assert json.loads(out.stdout.decode("utf-8")) == ["--add", "constraints", "--", *VALUES], out.stderr


def test_a_value_no_single_form_can_quote_gets_a_line_for_each_shell():
    line = owneredit._command("goals.short", ["l'or \"pur\" $5"], False)
    assert line == ("in bash, brain owner set goals.short 'l'\"'\"'or \"pur\" $5' ; in PowerShell 7, brain owner set "
                    "goals.short 'l''or \"pur\" $5'")


def test_the_accept_line_sets_what_was_proposed(ada, capsys):
    for value in ("--help", "-5 kg", "l'atelier"):
        assert _run(ada, capsys, "owner", "propose", "goals.short", "--why", "x", "--", value)[0] == 0
    import shlex
    for _, ddr in decisions.load(ada):
        words = shlex.split(ddr["options"][0]["consequences"].split(": ", 1)[1])
        assert _run(ada, capsys, *words[1:])[0] == 0
        assert f"« {owner.read_card(ada).data['goals']['short']} »" in ddr["question"]


# --- the edit ---

@pytest.mark.parametrize("body, field, add, after", [
    ("constraints:\n- no task on Sunday: family day\n", "constraints", False, "constraints:\n- rest\n"),
    ("constraints:\n- no task on Sunday: family day\n", "constraints", True,
     "constraints:\n- no task on Sunday: family day\n- rest\n"),
    ("level: {masters: [tea, 2048]}\n", "level.masters", True, "level: {masters: [tea, 2048, rest]}\n"),
])
def test_a_list_that_holds_no_text_is_changed_and_said(ada, capsys, body, field, add, after):
    f = _card(ada, body)
    code, out, err = _run(ada, capsys, "owner", "set", field, "rest", *(["--add"] if add else []))
    assert code == 0 and "written in" in out and err == ""
    assert f.read_text(encoding="utf-8") == HEAD.replace("2026-01-02", "2026-01-15") + after
    assert _run(ada, capsys, "owner", "propose", field, "sleep", "--add", "--why", "x")[0] == 0


@pytest.mark.parametrize("before, after", [
    ("[\n    tea,   # since 2010\n    blending   # the best\n  ]",
     "[\n    tea,   # since 2010\n    blending, baking   # the best\n  ]"),
    ("[tea, blending,]", "[tea, blending, baking,]"), ("[]", "[baking]"),
])
def test_adding_to_a_bracketed_list_keeps_its_comments(ada, before, after):
    body = "level:\n  masters: {}\n  discovering: [kilns]\n"
    _card(ada, body.replace("{}", before))
    done = owneredit.edit(ada, "level.masters", ["baking"], TODAY, add=True)
    assert done.text == HEAD.replace("2026-01-02", "2026-01-15") + body.replace("{}", after)


@pytest.mark.parametrize("body", ["way_of_working: >+\n  short\n  b\n\n", "way_of_working: |\n  short"])
def test_a_change_that_would_alter_another_field_is_refused(ada, capsys, body):
    """The read-back alone sees it: the new text is a valid card, whose way of working has changed."""
    f = _card(ada, body)
    code, _, err = _run(ada, capsys, "owner", "set", "goals.long", "a book")
    assert code == 2 and "by hand" in err and f.read_text(encoding="utf-8") == HEAD + body


# --- midnight, machine time ---

@pytest.mark.skipif(not hasattr(time, "tzset"), reason="a process cannot change its time zone here")
@pytest.mark.parametrize("zone, now, local", [("Pacific/Auckland", "2026-01-15T12:00:00Z", "2026-01-16"),
                                              ("America/Los_Angeles", "2026-01-15T06:00:00Z", "2026-01-14")])
def test_a_day_is_the_machines_own(ada, capsys, monkeypatch, zone, now, local):
    monkeypatch.setenv("TZ", zone)
    monkeypatch.setenv("BRAIN_NOW", now)
    time.tzset()
    try:
        assert owner.today().isoformat() == local
        assert json.loads(_run(ada, capsys, "owner", "pushback", "snooze", "--json")[1])["until"] == local
        assert _run(ada, capsys, "owner", "set", "priority.set", "today")[0] == 0
        assert owner.read_card(ada).data["priority"]["set"] == owner.read_card(ada).data["updated"] == local
        assert not re.search("future|days ago", _run(ada, capsys, "owner", "check")[1])
    finally:
        monkeypatch.delenv("TZ")
        time.tzset()

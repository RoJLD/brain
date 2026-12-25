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
from brain import cli, decisions, gestures, guards, owner, owneredit, pushback, stateio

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


@pytest.mark.skipif(os.name == "nt", reason="permission bits")
def test_a_write_keeps_the_files_mode_only_when_asked(tmp_path):
    f = tmp_path / "card.yaml"
    stateio.write_atomic(f, "a", keep_mode=True)   # no file yet: the umask's
    fresh = f.stat().st_mode & 0o777
    f.chmod(0o640 if fresh != 0o640 else 0o604)   # group bits too
    kept = f.stat().st_mode & 0o777
    stateio.write_atomic(f, "b", keep_mode=True)
    assert f.stat().st_mode & 0o777 == kept
    stateio.write_atomic(f, "c")
    assert f.stat().st_mode & 0o777 == fresh and f.read_text(encoding="utf-8") == "c"


@pytest.mark.parametrize("argv", [("owner", "pushback", "off"), ("owner", "set", "goals.short", "rest")])
def test_a_full_disk_names_the_file_and_an_error_after_the_write_is_no_refusal(ada, capsys, monkeypatch, argv):
    def full(*a, **k):
        raise OSError(28, "No space left on device", "card.yaml.123.tmp")
    with monkeypatch.context() as m:
        m.setattr(stateio, "write_atomic", full)
        code, _, err = _run(ada, capsys, *argv)
    assert code == 2 and "No space left on device" in err and ".tmp" not in err and err.count("nothing written") == 1
    with monkeypatch.context() as m, pytest.raises(OSError):
        m.setattr("builtins.print", full)   # a closed pipe: the file is written, « nothing written » would lie
        cli.main(["--root", str(ada), *argv])


def test_a_newer_brains_state_is_refused_in_one_sentence(ada, capsys):
    f = pushback.state_file()
    f.parent.mkdir(parents=True)
    f.write_text('{"v": 2, "state": "off"}', encoding="utf-8")
    code, _, err = _run(ada, capsys, "owner", "pushback", "on")
    assert code == 2 and "brain update" in err and err.count("nothing written") == 1


def test_a_floor_only_machine_holds_neither_the_command_nor_its_file(tmp_path, monkeypatch):
    """The floor keeps what lifts a guard; the switch lifts none, so a Write and a redirection pass alike there."""
    from test_floor import config, payload
    calls = [payload("Bash", tmp_path, command=f"echo x > {pushback.state_file().as_posix()}"),
             payload("Write", tmp_path, file_path=pushback.state_file().as_posix(), content="{}")]
    config(tmp_path, monkeypatch, only=True)
    monkeypatch.setattr(guards.floor, "unlocked", lambda *a, **k: "")   # a lock that holds (test_floor_watched's)
    assert [list(guards.refusals(c)) for c in calls] == [[], []]
    allow = (pushback.state_file().parents[1] / "usage" / "allow.json").as_posix()   # what does lift one is held
    assert list(guards.refusals(payload("Write", tmp_path, file_path=allow, content="{}")))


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


def test_a_folder_with_a_config_of_its_own_is_no_checkout_of_the_brain(ada, tmp_path):
    run_git(ada, "init", "-q", "-b", "main")
    shop, twin, bare = ada / "apps" / "shop", tmp_path / "twin", tmp_path / "bare"
    for folder in (shop, twin):
        folder.mkdir(parents=True)
        (folder / "config.json").write_text("{}", encoding="utf-8")
    run_git(twin, "init", "-q", "-b", "main")   # another repo, with a config.json
    run_git(ada, "add", "-A")
    run_git(ada, "commit", "-q", "-m", "ada")
    run_git(ada, "worktree", "add", "-q", str(bare), "-b", "bare")
    (bare / "config.json").unlink()             # the brain's repo, without one
    for folder in (shop, twin, bare):
        assert owner.card_file(folder) == ada / owner.CARD and not owner.is_home(folder), folder.name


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
    [(shells, line)] = owneredit._command("constraints", VALUES, True).items()
    assert shells == "" and "\n" not in line
    call = line.replace("brain owner set", f"{'& ' if shell == 'pwsh' else ''}'{sys.executable}' -X utf8 '{script}'", 1)
    argv = [exe, "-NoProfile", "-Command", call] if shell == "pwsh" else [exe, "-c", call]
    out = subprocess.run(argv, capture_output=True, timeout=60)
    assert json.loads(out.stdout.decode("utf-8")) == ["--add", "constraints", "--", *VALUES], out.stderr


@pytest.mark.parametrize("char", list('$`\\!"\u201c\u201d\u201e'))
def test_an_apostrophe_beside_a_character_double_quotes_do_not_hold_gets_two_lines(char):
    lines = owneredit._command("goals.short", [f"l'or {char}x"], False)
    assert list(lines) == ["PowerShell 7", "bash"]   # pasted in bash, the first runs nothing else
    assert lines["PowerShell 7"] == f"brain owner set goals.short 'l''or {char}x'"


@pytest.mark.parametrize("char", list("'\u2018\u2019\u201a\u201b"))
def test_every_quote_powershell_reads_is_doubled(char):
    assert owneredit._command("goals.short", [f"l{char}or $x"], False)["PowerShell 7"].endswith(f"'l{char}{char}or $x'")


def test_a_double_quote_is_never_left_inside_the_common_form():
    assert owneredit._quoted('an "open" day') == "" and owneredit._quoted("a $5 day") == "'a $5 day'"


def test_a_value_no_single_form_can_quote_gets_a_line_for_each_shell():
    said = owneredit._to_paste("goals.short", ["l'or \"pur\" $5"], False)
    assert said == (", in PowerShell 7: `brain owner set goals.short 'l''or \"pur\" $5'` ; in bash: `brain owner set "
                    "goals.short 'l'\"'\"'or \"pur\" $5'`")


def test_the_accept_line_sets_what_was_proposed(ada, capsys):
    for value in ("--help", "-5 kg", "l'atelier"):
        assert _run(ada, capsys, "owner", "propose", "goals.short", "--why", "x", "--", value)[0] == 0
    import shlex
    for _, ddr in decisions.load(ada):
        words = shlex.split(ddr["options"][0]["consequences"].split("`")[1])
        assert _run(ada, capsys, *words[1:])[0] == 0
        assert f"« `{owner.read_card(ada).data['goals']['short']}` »" in ddr["question"]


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
    ("[\n    # nothing yet\n  ]", "[\n    # nothing yet\n  baking]"),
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

"""wi-brain-unattended-successor-start (brain.handoverclaim): a coordinator's hand-over note offered to the run of the
owner's Manual scheduled task, taken by one session only (``brain handover write --successor-task``, ``claim``,
``task-prompt``). One test per path: claimed, none waiting, already claimed, a stale lock, several claims at once. On
the invented sessions of test_guards_remote_control's lab (F hands over; G, K and R may take over)."""

import json
import os
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest
import test_guards_remote_control as rc
from test_guards import bash, decide, payload
from test_guards_remote_control import E, F, G, K, R

from brain import budget, cli, filelock, handoverclaim, sessions, succession

lab = rc.lab
TASK = "coordinator-successor"
NOW = time.time()


@pytest.fixture(autouse=True)
def _one_moment(monkeypatch):
    """The commands run at ``NOW``, as the notes the tests offer: a note's name holds its day, so a run that crosses
    midnight UTC after this file was loaded would otherwise write a second file."""
    for module in (succession, handoverclaim):
        monkeypatch.setattr(module, "time", SimpleNamespace(time=lambda: NOW))


def offered(host=F, now=NOW, **kw):
    return handoverclaim.offer("# Hand-over\n- PR 1 open\n", TASK, host=host, now=now, **kw)


def record() -> dict:
    return json.loads(handoverclaim.state_file().read_text(encoding="utf-8"))


# --- claimed, none, already claimed ---

def test_the_run_takes_the_offered_note_and_keeps_it(lab, monkeypatch, capsys):
    assert cli.main(["handover", "write", "--id", F, "--successor", "coordinator-g", "--successor-task", TASK]) == 0
    assert f"offered to the scheduled task {TASK}" in capsys.readouterr().out
    monkeypatch.setenv(sessions.HOST_ENV, R)
    assert cli.main(["handover", "claim"]) == 0
    out = capsys.readouterr().out
    (name, row), = record()["notes"].items()
    assert name in out and F in out and "as coordinator-g" in out and "propose a card" in out
    assert record()["v"] == 1 and row["from"] == F and row["task"] == TASK and row["claim"]["host_id"] == R
    assert cli.main(["handover", "claim", "--json"]) == 0   # the same session again: the same note, not another one
    r = json.loads(capsys.readouterr().out)
    assert handoverclaim.lines(r)[0].split() == ["yours", r["note"]]
    assert r["again"] and r["note"].endswith(name) and r["claimed_at"] == row["claim"]["at"]


def test_no_note_waits_exit_3_even_when_old_notes_lie_there(lab, capsys):
    assert cli.main(["handover", "claim", "--id", R]) == handoverclaim.NONE == 3
    succession.write_note("a note of before the claims, or one whose successor is a card", host=F)
    assert cli.main(["handover", "claim", "--id", R]) == 3
    assert "nothing to take over, stop here" in capsys.readouterr().out and not handoverclaim.state_file().exists()


def test_a_note_already_taken_is_refused_to_a_second_session(lab, capsys):
    """The same refusal through each door: the newest, the note by its name, whatever its spelling."""
    f = offered()
    assert handoverclaim.claim(host=R)["claimed"]
    assert cli.main(["handover", "claim", "--id", K]) == 3
    assert f"already taken by {R}" in capsys.readouterr().out
    for spelling in (f.name, str(f), f.as_posix(), os.path.join(f.parent, ".", f.name)):
        assert cli.main(["handover", "claim", "--id", K, "--note", spelling]) == 1
        assert f"already taken by {R}" in capsys.readouterr().err
    if os.path.exists(f.with_name(f.name.upper())):   # a file system that ignores the case
        assert cli.main(["handover", "claim", "--id", K, "--note", f.name.upper()[:-3] + ".MD"]) == 1
    assert record()["notes"][f.name]["claim"]["host_id"] == R and len(record()["notes"]) == 1


def test_two_chains_each_get_their_own_note_the_newest_first(lab):
    old, new = offered(F, NOW - 600), offered(G, NOW - 60)
    assert old != new and handoverclaim.claim(host=K, now=NOW)["from"] == G
    assert handoverclaim.claim(host=R, now=NOW)["from"] == F
    assert not handoverclaim.claim(host=E, now=NOW)["claimed"]


def test_a_coordinator_never_takes_its_own_note(lab):
    f = offered()
    r = handoverclaim.claim(host=F, now=NOW)
    assert not r["claimed"] and r["skipped"] == [{"note": f.name, "why": "this session's own"}]
    with pytest.raises(succession.SuccessionError, match="this session's own note"):
        handoverclaim.claim(f.name, host=F)
    # its transcript's id changed since the app wrote its file: still its own note
    env = {sessions.HOST_ENV: F, sessions.SESSION_ENV[0]: "another-transcript"}
    assert not any(handoverclaim.claim(host=h, now=NOW, env=env)["claimed"] for h in (None, ""))


def test_an_offer_holds_six_hours_then_only_by_name(lab):
    f = offered(now=NOW - handoverclaim.OFFER_S - 60)
    r = handoverclaim.claim(host=R, now=NOW)
    assert not r["claimed"] and "over 6 h ago" in r["skipped"][0]["why"]
    assert handoverclaim.claim(f.name, host=R, now=NOW)["claimed"]


def test_a_note_removed_or_rewritten_by_another_is_not_given(lab):
    f = offered()
    f.write_text(f"From {G} (coordinator-g)\n", encoding="utf-8")
    assert "no longer" in handoverclaim.claim(host=R, now=NOW)["skipped"][0]["why"]
    f.unlink()
    assert handoverclaim.claim(host=R, now=NOW)["skipped"][0]["why"] == "its file is gone"


# --- the note by its name: the successor started from the card ---

def test_the_card_s_successor_takes_the_note_by_name_so_a_late_run_finds_nothing(lab):
    f = offered(successor="coordinator-g")
    brief = succession.write_brief(f, successor="coordinator-g", host=F, offered=True).read_text(encoding="utf-8")
    assert f"brain handover claim --note {f.name}" in brief and brief.startswith("ultracode")
    assert "claim" not in succession.write_brief(f, successor="coordinator-g", host=F).read_text(encoding="utf-8")
    r = handoverclaim.claim(f.name, host=G)
    out = "\n".join(handoverclaim.lines(r))
    assert r["claimed"] and r["child"] and "archive it as your brief says" in out and "Leave its archive" not in out
    assert not handoverclaim.claim(host=R, now=NOW)["claimed"]


def test_a_note_never_offered_is_taken_by_name_once(lab):
    f = succession.write_note("x", host=F)
    r = handoverclaim.claim(f.name, host=G)
    assert r["claimed"] and not r["again"] and r["task"] == "" and r["offered_at"] == ""
    with pytest.raises(handoverclaim.Taken, match=f"by {G}"):
        handoverclaim.claim(f.name, host=R)


@pytest.mark.parametrize("name, text", [("nope.md", None), ("", None), ("coordinator-x.md", "no id in it\n"),
                                        ("../elsewhere.md", f"From {F}\n")])
def test_what_is_no_note_of_the_folder_is_refused(lab, capsys, name, text):
    if text:
        f = handoverclaim.folder() / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    assert cli.main(["handover", "claim", "--id", R, "--note", str(handoverclaim.folder() / name)]) == 2
    assert capsys.readouterr().err.startswith("brain handover claim: ") and not handoverclaim.state_file().exists()


# --- the predecessor's side ---

def test_one_successor_per_coordinator_even_the_next_day(lab, capsys):
    """Written again after midnight, the note is another file: it must not start a second successor."""
    first = offered(now=NOW - 24 * 3600)
    assert handoverclaim.claim(host=R, now=NOW - 24 * 3600)["claimed"]
    assert cli.main(["handover", "write", "--id", F, "--successor-task", TASK]) == 2
    assert f"{first.name} was already taken by {R}" in capsys.readouterr().err
    again = succession.write_note("more for the successor", host=F, now=NOW)   # the note itself may still be written
    assert again != first and not handoverclaim.claim(host=K, now=NOW)["claimed"]
    with pytest.raises(handoverclaim.Taken):
        handoverclaim.claim(again.name, host=K)
    assert handoverclaim.claim(again.name, host=R)["claimed"]   # its own successor reads on


def test_written_again_once_taken_the_note_is_updated_and_no_second_successor_starts(lab, capsys):
    """The card's path after a run took the note: the brief's first step is refused, so its session stops."""
    f = offered()
    handoverclaim.claim(host=R)
    assert cli.main(["handover", "write", "--id", F, "--successor", "coordinator-g"]) == 2
    said = capsys.readouterr()
    assert f"the note is written, but {f.name} was taken by {R}" in said.err and "next:" not in said.out
    brief = f.with_name(f.stem + succession.BRIEF_SUFFIX).read_text(encoding="utf-8")
    assert f"0. Take the note before anything else: brain handover claim --note {f.name}" in brief
    assert cli.main(["handover", "claim", "--note", f.name, "--id", G]) == 1


def test_two_coordinators_of_one_file_name_never_share_a_row(lab, capsys):
    """The first one's note was taken, then its file removed: the other's note takes its name on disk."""
    f = offered()
    handoverclaim.claim(host=R)
    f.unlink()
    lab.put(K, parent=E, name="coordinator-f")
    assert cli.main(["handover", "write", "--id", K, "--successor-task", TASK]) == 2
    assert "one name, one coordinator" in capsys.readouterr().err and not f.exists()
    assert succession.write_note("x", host=K, now=NOW) == f   # the plain write does not read the record
    with pytest.raises(succession.SuccessionError, match="one name, one coordinator"):
        handoverclaim.claim(f.name, host=G)
    with pytest.raises(succession.SuccessionError, match="no longer"):   # nor given again to the first one's successor
        handoverclaim.claim(host=R)
    assert record()["notes"][f.name]["from"] == F and record()["notes"][f.name]["claim"]["host_id"] == R


def test_written_again_without_a_task_the_offer_is_withdrawn(lab, capsys):
    offered()
    assert cli.main(["handover", "write", "--id", F, "--successor", "coordinator-g"]) == 0
    assert "withdrawn" in capsys.readouterr().out and record()["notes"] == {}
    assert not handoverclaim.claim(host=R)["claimed"]


def test_a_second_offer_replaces_the_first(lab):
    offered(now=NOW - 24 * 3600)
    f = offered()
    assert list(record()["notes"]) == [f.name]


@pytest.mark.parametrize("task", ["", "a b", "../x", "-x", "x" * 129])
def test_a_task_id_that_is_none_writes_nothing(lab, capsys, task):
    assert cli.main(["handover", "write", "--id", F, f"--successor-task={task}"]) == 2
    assert "not a scheduled task's id" in capsys.readouterr().err and not handoverclaim.folder().exists()


def test_the_list_says_who_took_what_and_takes_nothing(lab, capsys):
    assert cli.main(["handover", "claim", "--list"]) == 0 and "no hand-over note" in capsys.readouterr().out
    f = offered(F), offered(G)
    handoverclaim.claim(f[0].name, host=R)
    before = handoverclaim.state_file().read_bytes()
    assert cli.main(["handover", "claim", "--list"]) == 0
    out = capsys.readouterr().out
    assert f"{f[0].name}  task {TASK}  already taken by {R}" in out and "waits for its successor" in out
    assert cli.main(["handover", "claim", "--list", "--json"]) == 0 and set(json.loads(capsys.readouterr().out)) == \
        {x.name for x in f}
    assert handoverclaim.state_file().read_bytes() == before


# --- who claims ---

def test_a_run_whose_app_id_is_unknown_claims_by_its_transcript(lab, monkeypatch):
    """Not documented: whether a scheduled run's environment carries the app's id."""
    monkeypatch.delenv(sessions.HOST_ENV, raising=False)
    offered()
    with pytest.raises(succession.SuccessionError, match="no session"):
        handoverclaim.claim()
    monkeypatch.setenv(sessions.SESSION_ENV[0], "cli-1")
    assert not handoverclaim.claim()["again"] and handoverclaim.claim()["again"]
    monkeypatch.setenv(sessions.SESSION_ENV[0], "cli-2")
    assert not handoverclaim.claim()["claimed"]


def test_an_id_that_is_no_app_id_is_refused(lab, capsys):
    offered()
    assert cli.main(["handover", "claim", "--id", "coordinator-g"]) == 2 and "not an app id" in capsys.readouterr().err


# --- the lock ---

@pytest.mark.parametrize("holder", ["dead", "empty"])
def test_a_stale_lock_is_broken(lab, holder):
    """A claim killed on the way: its process gone, or its lock file left empty."""
    offered()
    lock = filelock.Lock(handoverclaim.LOCK, 60)
    lock.folder.mkdir(parents=True, exist_ok=True)
    p = subprocess.Popen([sys.executable, "-c", ""])
    p.wait(timeout=60)
    lock.path.write_text("" if holder == "empty" else json.dumps(
        {"pid": p.pid, "pstart": "1", "host": filelock.host(), "token": "x", "expires": "2999-01-01T00:00:00Z"}),
        encoding="utf-8")
    old = time.time() - filelock.GRACE - 5
    os.utime(lock.path, (old, old))
    assert handoverclaim.claim(host=R)["claimed"] and not lock.path.exists()


def test_a_live_lock_is_waited_for_then_refused_with_nothing_taken(lab, monkeypatch, capsys):
    offered()
    monkeypatch.setattr(handoverclaim, "LOCK_WAIT", 0.0)
    with filelock.Lock(handoverclaim.LOCK, 60):
        assert cli.main(["handover", "claim", "--id", R]) == 2
        assert "is held by" in capsys.readouterr().err
    assert "claim" not in next(iter(record()["notes"].values()))


def test_several_claims_at_once_give_the_note_once(lab):
    offered(now=time.time())
    hosts = [f"local_{i:08d}-0000-4000-8000-000000000000" for i in range(5)]
    runs = [subprocess.Popen([sys.executable, "-m", "brain", "handover", "claim", "--id", h, "--json"],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for h in hosts]
    done = [(*p.communicate(timeout=120), p.returncode) for p in runs]
    assert sorted(code for *_, code in done) == [0, 3, 3, 3, 3], done
    winner = next(h for h, (*_, code) in zip(hosts, done) if code == 0)
    assert next(iter(record()["notes"].values()))["claim"]["host_id"] == winner


# --- the record ---

@pytest.mark.parametrize("text, why", [("{not json", "is not JSON"), ('{"v": 2, "notes": {}}', "newer brain"),
                                       ("{}", "notes is not"), ('{"v": 1}', "notes is not"),
                                       ('{"v": 1, "notes": []}', "notes is not"),
                                       ('{"v": 1, "notes": {"a.md": {}}}', "notes is not"),
                                       ('{"v": 1, "notes": {"a.md": {"from": "x", "claim": {}}}}', "names no session"),
                                       ('{"v": 1, "notes": {"a.md": {"from": "x", "claim": "y"}}}',
                                        "names no session")])
def test_a_record_that_cannot_be_trusted_gives_no_note(lab, capsys, text, why):
    """Started afresh, the record would give a note a second time: every door refuses, and the file stays."""
    f = succession.write_note("x", host=F)
    handoverclaim.state_file().write_text(text, encoding="utf-8")
    for argv in (["claim", "--id", R], ["claim", "--id", R, "--note", f.name], ["claim", "--list"],
                 ["write", "--id", F, "--successor-task", TASK], ["write", "--id", F]):
        assert cli.main(["handover", *argv]) == 2, argv
        err = capsys.readouterr().err
        assert why in err and "nothing written" not in err, argv
    assert handoverclaim.state_file().read_text(encoding="utf-8") == text


def test_a_record_the_system_refuses_to_write_is_said_and_the_brief_is_there(lab, monkeypatch, capsys):
    f = offered()

    def refuse(*_a, **_k):
        raise PermissionError(13, "Access is denied")
    monkeypatch.setattr(handoverclaim.stateio, "save", refuse)
    assert cli.main(["handover", "write", "--id", F, "--successor", "coordinator-g"]) == 2
    err = capsys.readouterr().err
    assert "an earlier offer to a scheduled task may still stand" in err and "Access is denied" in err
    assert "claim --note" in f.with_name(f.stem + succession.BRIEF_SUFFIX).read_text(encoding="utf-8")


def test_a_newer_engine_s_keys_are_kept(lab):
    f = offered()
    data = record()
    data["later"], data["notes"][f.name]["later"] = 1, {"a": 1}
    handoverclaim.state_file().write_text(json.dumps(data), encoding="utf-8")
    handoverclaim.claim(host=R)
    assert record()["later"] == 1 and record()["notes"][f.name]["later"] == {"a": 1}


# --- the prompt, and the guard ---

def test_the_task_s_prompt_is_fixed_and_asks_for_the_claim_alone(capsys):
    assert cli.main(["handover", "task-prompt"]) == 0
    out = capsys.readouterr().out
    assert out == handoverclaim.task_prompt() and out.startswith("ultracode: ")
    assert "brain handover claim\n" in out and "Exit 3" in out and succession.ROOT_WORDS.search(out)


def test_the_notice_names_the_task_only_once_its_test_run_has_passed():
    text = budget.handover_text({"handover_pct": 60})
    assert "propose the successor as a card" in text and "--successor-task" in text
    assert "has passed its test run" in text and text.index("card") < text.index("--successor-task")


def test_the_guard_lets_a_session_claim_and_never_create_a_task(lab):
    f = offered()
    root = handoverclaim.folder() / "coordinator-2026-12-10-root-aaaaaaaa.md"
    for command in ("brain handover claim", "brain handover claim --list", "brain handover task-prompt",
                    f"brain handover claim --note {f.name}", f"brain handover claim --note {root.name}"):
        assert bash(lab.cwd, command) is None, command
    tool = "mcp__scheduled-tasks__{}_scheduled_task"
    assert decide(payload(tool.format("run"), lab.cwd, taskId=TASK)) is None
    assert "scheduled" in decide(payload(tool.format("create"), lab.cwd, taskId=TASK, prompt="x"))

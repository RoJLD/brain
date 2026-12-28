"""The night queue v1 (brain.nightqueue, wi-brain-night-queue-v1): the queue, the plan, the run with its stops (a
fake quota, a fake failing lot), the coordinator's restart at its threshold, the merge gate's paths, the digest."""

from __future__ import annotations

import json
import os
import re
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from brain import cli, config, filelock, gestures, nightgate
from brain import nightqueue as nq

NOW = datetime(2026, 12, 12, 1, 0, tzinfo=timezone.utc)
RID = "2026-12-12T010000Z"
CLAUDE = "/opt/fake/claude"
BRANCH = "claude/lot"
RESULT_RE = re.compile(r"write (\S+\.result\.json)")
NOTE_RE = re.compile(r"hand-over note to (\S+\.md)")


def settings(**kw) -> dict:
    return {**nq.DEFAULTS, "claude": CLAUDE, **kw}


@pytest.fixture(autouse=True)
def fake_claude_path(monkeypatch):
    """The fake CLI's path is found as a file would be; any other path as the module finds it."""
    real = nq.claude_path
    monkeypatch.setattr(nq, "claude_path", lambda st: CLAUDE if st.get("claude") == CLAUDE else real(st))


@pytest.fixture(autouse=True)
def declared_merger(monkeypatch, tmp_path_factory):
    """config.json names this machine the merger: the night merges nowhere else."""
    cfg = tmp_path_factory.mktemp("cfg") / "config.json"
    cfg.write_text(json.dumps({"merge": {"merger": "this-box"}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    monkeypatch.setenv("BRAIN_MACHINE", "this-box")


class Fake:
    """The machine as the night sees it: the claude CLI (its version, its login, each headless turn played from a
    script), git in the lot's worktree, gh pr view, brain merge-ready, gh repo view and gh pr merge. Every call is
    recorded."""

    def __init__(self, turns=None, logged_in=True, prs=None, ship=None):
        self.turns = list(turns or [])   # per headless turn: a dict (below) or a callable(argv) -> Result
        self.logged_in = logged_in
        self.prs = prs or {}             # number -> gh pr view's JSON
        self.ship = ship or {}           # number -> brain ship --run's status for it (merged, refused, failed,
        # waiting: a red base; crash or timeout: the merger's whole run)
        self.merged = []                 # gh pr list: the branch's (a list of JSON rows, or a Result)
        self.remote = "https://github.com/Acme/lab.git"   # git remote get-url origin
        self.slug = nq.Result(1, "", "none of the git remotes point to a known GitHub host")   # gh repo view, no name
        self.dirty: dict[str, str] = {}  # worktree -> git status --porcelain
        self.branch = BRANCH             # the branch every lot's worktree is on (git rev-parse)
        self.foreign: set[str] = set()   # head commits no lot's worktree holds (git cat-file -e, --is-ancestor)
        self.calls: list[list[str]] = []
        self.where: list[tuple[list[str], Path | None]] = []   # each call with the folder it ran in

    def __call__(self, argv, cwd, timeout, env=None):
        argv = [str(a) for a in argv]
        self.where.append((argv, cwd))
        self.env = env
        self.calls.append(argv)
        return self._claude(argv) if argv[0] == CLAUDE else self._other(argv)

    def _claude(self, argv):
        if argv[1:] == ["--version"]:
            return nq.Result(0, "2.1.345 (Claude Code)\n")
        if argv[1:3] == ["auth", "status"]:
            return nq.Result(0, json.dumps({"loggedIn": self.logged_in, "authMethod": "claude.ai"
                                            if self.logged_in else "none"}))
        assert "-p" in argv, argv
        return self._turn(argv)

    def _other(self, argv):
        if argv[0] == "git":
            if "--show-toplevel" in argv:
                return nq.Result(0, argv[argv.index("-C") + 1] + "\n")
            if "rev-parse" in argv:
                return nq.Result(0, (self.branch if "--abbrev-ref" in argv else "b" * 40) + "\n")
            if "get-url" in argv:
                return nq.Result(0, self.remote + "\n")
            if "status" in argv:
                return nq.Result(0, self.dirty.get(argv[argv.index("-C") + 1], ""))
            return nq.Result(1 if self.foreign & {a.split("^")[0] for a in argv} else 0)
        if argv[:3] == ["gh", "pr", "view"]:
            n = int(argv[3])
            info = {"number": n, "title": f"Lot change {n}", "headRefName": BRANCH,
                    "headRefOid": f"{n:040d}", "body": "", "files": [{"path": "packages/brain/src/brain/x.py"}],
                    "state": "OPEN", "isDraft": False, "isCrossRepository": False, **self.prs.get(n, {})}
            return nq.Result(0, json.dumps(info))
        if argv[:3] == ["gh", "pr", "list"]:
            return self.merged if isinstance(self.merged, nq.Result) else nq.Result(0, json.dumps(self.merged))
        if argv[:4] == ["gh", "repo", "view", "--json"]:
            return self.slug
        if argv[:3] == ["gh", "repo", "view"]:
            return nq.Result(0, json.dumps({"mergeCommitAllowed": True, "squashMergeAllowed": False}))
        if argv[:3] == ["gh", "pr", "merge"]:
            return self._gh_merge(int(argv[3]))
        assert argv[1:5] == ["-I", "-m", "brain", "merge-ready"], f"unexpected call: {argv}"
        return self._merge_ready(int(argv[5]))

    def _merge_ready(self, n):
        """brain merge-ready PR --json as the command prints it: the gate's JSON, indented, exit 0 when ready.
        ``self.ship[n]``: merged, failed or timeout (ready), refused (the review stamp blocks), moved (another head)."""
        outcome = self.ship.get(n, "refused")
        ready = outcome != "refused"
        head = f"{n:040d}" if outcome != "moved" else "f" * 40
        gate = {"pr": str(n), "repo": "acme/lab", "head": head, "base": "main", "ready": ready,
                "checks": [{"check": "review", "ok": ready}]}
        return nq.Result(0 if ready else 1, json.dumps(gate, indent=1))

    def _gh_merge(self, n):
        outcome = self.ship.get(n)
        if outcome == "timeout":
            return nq.Result(124, "", "", timed_out=True)
        if outcome == "failed":
            return nq.Result(1, "", "GraphQL: Head branch was modified")
        if outcome == "raced":   # someone else merged it while the gate ran: gh says so and exits 0
            self.prs.setdefault(n, {})["state"] = "MERGED"
            return nq.Result(0, "", f"! Pull request acme/lab#{n} was already merged\n")
        self.prs.setdefault(n, {})["state"] = "MERGED"
        return nq.Result(0)


    def _turn(self, argv):
        step = self.turns.pop(0)
        if callable(step):
            return step(argv)
        prompt = argv[-1]
        note = NOTE_RE.search(prompt)
        if note and step.get("note", True):
            Path(note.group(1)).write_text("done: x; left: y\n", encoding="utf-8")
        res = RESULT_RE.search(prompt)
        if res and "result" in step:
            Path(res.group(1)).write_text(json.dumps(step["result"]), encoding="utf-8")
        out = {"type": "result", "is_error": step.get("is_error", False), "session_id": step.get("sid", "s"),
               "total_cost_usd": step.get("cost", 1.5), "result": step.get("text", "ok"),
               "usage": {"iterations": [{"input_tokens": 10, "cache_read_input_tokens": step.get("context", 1000),
                                          "cache_creation_input_tokens": 0, "output_tokens": 0}]}}
        return nq.Result(step.get("rc", 0), json.dumps(out), timed_out=step.get("timed_out", False))




def done(*prs, one_way=False):
    return {"result": {"v": 1, "status": "done", "prs": [{"repo": "acme/lab", "number": n} for n in prs],
                       "one_way_door": one_way, "note": "pushed"}}


def cont():
    return {"result": {"v": 1, "status": "continue", "prs": []}}


@pytest.fixture
def lots(tmp_path):
    """Two lots queued, each with its worktree and its brief."""
    out = []
    for name in ("wi-a", "wi-b"):
        wt = tmp_path / "wt" / name
        wt.mkdir(parents=True)
        brief = tmp_path / f"{name}.md"
        brief.write_text(f"# Brief {name}\n", encoding="utf-8")
        lot = nq.make_lot(name, str(wt), str(brief), budget=400_000, now=NOW)
        nq.add(lot)
        out.append(lot)
    return out


def quota(*pcts, at=NOW, rate=None):
    """A fake reading of the week: each call reads the next percent (the last one repeats), noted ``at``, with the
    ledger's conversion ``rate`` ($ per %, None: uncalibrated); None is a week with no reading."""
    seq = list(pcts)

    def read():
        p = seq.pop(0) if len(seq) > 1 else seq[0]
        return {"pct": p, "how": "fake" if p is not None else "no reading", "at": nq.iso(at), "usd_per_pct": rate}
    return read


def merge_on(**kw) -> dict:
    return settings(**{"merge": True, "repos": ["acme/lab"], **kw})


def queued() -> list[str]:
    return [x["id"] for x in nq.lots_of(nq.load_queue(aside=False))]


def headless(fake: Fake) -> list[list[str]]:
    return [c for c in fake.calls if c[0] == CLAUDE and "-p" in c]


# --- settings, queue, launcher, quota --------------------------------------------------------------------------------

def test_settings_take_the_defaults_for_a_value_out_of_bounds(tmp_path, monkeypatch):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"night": {"quota_stop": 120, "restart_at": 0.5, "merge": "yes", "max_turns": 3,
                                         "claude": "bin/claude", "permission_mode": "nope", "hold": ["a/*", 3]}}),
                   encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    st = nq.settings(config.load())
    assert st["quota_stop"] == 85.0 and st["restart_at"] == 0.5 and st["merge"] is False and st["max_turns"] == 3
    assert st["claude"] == str(tmp_path / "bin" / "claude") and st["permission_mode"] == "" and st["hold"] == ["a/*"]


def test_the_queue_adds_replaces_in_place_and_removes(lots, tmp_path):
    assert queued() == ["wi-a", "wi-b"]
    again = nq.make_lot("wi-a", lots[0]["cwd"], lots[0]["brief"], kind="coordinator", budget=600_000)
    assert nq.add(again) == 1 and queued() == ["wi-a", "wi-b"]
    assert nq.lots_of(nq.load_queue())[0]["kind"] == "coordinator"
    assert json.loads(nq.queue_file().read_text(encoding="utf-8"))["v"] == 1
    assert nq.remove("wi-a") and not nq.remove("wi-a") and queued() == ["wi-b"]


# a second writer: its lot added with a pause between its read of the queue and its write, until the other writer has
# read it too, or 2 s
WRITER = """
import sys, time
from pathlib import Path
from brain import nightqueue as nq
me, other, folder = sys.argv[1], sys.argv[2], Path(sys.argv[3])
save = nq._save

def slow(state, lots):
    (folder / me).touch()
    end = time.monotonic() + 2
    while not (folder / other).exists() and time.monotonic() < end:
        time.sleep(0.01)
    time.sleep(0.1)
    save(state, lots)

nq._save = slow
nq.add(nq.make_lot(me, str(folder), str(folder / "brief.md")))
"""


def test_two_processes_that_add_at_once_both_keep_their_lot(tmp_path):
    names = ("wi-a", "wi-b")
    both = [subprocess.Popen([sys.executable, "-c", WRITER, me, other, str(tmp_path)], stdin=subprocess.DEVNULL,
                             stderr=subprocess.PIPE, text=True) for me, other in (names, names[::-1])]
    errs = [p.communicate(timeout=90)[1] for p in both]
    assert [p.returncode for p in both] == [0, 0], errs
    assert sorted(queued()) == ["wi-a", "wi-b"]


def test_every_edit_of_the_queue_holds_its_lock(lots, monkeypatch):
    held, save = [], nq._save
    monkeypatch.setattr(nq, "_save", lambda st, rows: (held.append(filelock.Lock(nq.QUEUE_LOCK, 1).holder() != {}),
                                                       save(st, rows)))
    d = {}
    nq.add(nq.make_lot("wi-c", lots[0]["cwd"], lots[0]["brief"]))   # added
    nq.add(nq.make_lot("wi-c", lots[0]["cwd"], lots[0]["brief"]))   # replaced
    assert nq.remove("wi-c") and not nq.remove("wi-c")              # the second changes nothing: nothing written
    nq._dequeue(d, [lots[0]])                                       # the night's own edit
    assert held == [True] * 4 and queued() == ["wi-b"] and d == {}
    assert filelock.Lock(nq.QUEUE_LOCK, 1).holder() == {}           # released


def test_a_queue_another_writer_holds_is_said_and_left_as_it_is(lots, monkeypatch, capsys):
    monkeypatch.setattr(nq, "QUEUE_LOCK_WAIT", 0)
    with filelock.Lock(nq.QUEUE_LOCK, 30):
        with pytest.raises(nq.NightError, match="the queue was not changed"):
            nq.add(nq.make_lot("wi-c", lots[0]["cwd"], lots[0]["brief"]))
        assert cli.main(["night", "remove", "wi-a"]) == 2 and "night-queue is held by" in capsys.readouterr().err
        d = {}
        nq._dequeue(d, [lots[0]])   # in a night: said in the digest, never a crash
        assert "left in the queue" in d["queue_note"]
        text = "\n".join(nq.render_digest(d))
        assert "The queue: the finished lots were left" in text and "would run them again" in text
    assert queued() == ["wi-a", "wi-b"]


def test_a_lot_queued_again_while_it_runs_keeps_its_new_brief(lots):
    new = dict(lots[0], brief=lots[1]["brief"])

    def turn(argv):
        nq.add(new)
        return Fake(turns=[done(11)])(argv, None, 0)
    nq.run(settings(), runner=Fake(turns=[turn, done(12)]), quota=quota(40.0), now=lambda: NOW)
    assert nq.lots_of(nq.load_queue(aside=False)) == [new]


def test_a_queue_held_when_a_lot_ended_is_edited_at_the_end_of_the_night(lots, monkeypatch):
    monkeypatch.setattr(nq, "QUEUE_LOCK_WAIT", 0)
    writer = filelock.Lock(nq.QUEUE_LOCK, 30)

    def first(argv):
        writer.acquire()
        return Fake(turns=[done(11)])(argv, None, 0)

    def second(argv):
        writer.release()
        return Fake(turns=[cont()])(argv, None, 0)
    d = nq.run(settings(max_turns=1), runner=Fake(turns=[first, second]), quota=quota(40.0), now=lambda: NOW)
    assert [r["state"] for r in d["lots"]] == ["done", "checkpoint"] and queued() == [] and "queue_note" not in d


def test_where_no_lock_can_be_trusted_the_queue_is_edited_as_before_and_it_is_said(lots, monkeypatch, capsys):
    """A BRAIN_HOME on a network share: the queue was written there before it had a lock, and still is."""
    monkeypatch.setattr(filelock, "on_network", lambda p: True)
    nq.add(nq.make_lot("wi-c", lots[0]["cwd"], lots[0]["brief"]))
    assert queued() == ["wi-a", "wi-b", "wi-c"] and "edited without its lock" in capsys.readouterr().err


@pytest.mark.parametrize("kw, why", [({"lot_id": "bad id"}, "item's id"), ({"kind": "boss"}, "kind"),
                                     ({"budget": 10}, "context budget"), ({"cwd": "rel/dir"}, "absolute")])
def test_a_lot_is_checked_when_queued(tmp_path, kw, why):
    args = {"lot_id": "wi-a", "cwd": str(tmp_path), "brief": str(tmp_path / "b.md"), **kw}
    with pytest.raises(nq.NightError, match=why):
        nq.make_lot(**args)


def test_the_launcher_says_when_it_is_missing_or_not_logged_in(tmp_path):
    assert "no claude CLI" in nq.launcher(settings(claude=str(tmp_path / "none")), Fake())["why"]
    exe = tmp_path / "claude"
    exe.write_text("", encoding="utf-8")
    off = Fake(logged_in=False)
    la = nq.launcher(settings(claude=str(exe)), lambda a, c, t: off([CLAUDE, *a[1:]], c, t))
    assert la["version"].startswith("2.1.345") and not la["logged_in"] and "owner logs it in" in la["why"]
    assert all(c[1:] in (["--version"], ["auth", "status"]) for c in off.calls)   # read only: no -p, no key


@pytest.mark.parametrize("pct, stops", [(None, "unknown"), (85.0, "85 %"), (91.2, "91.2 %"), (84.9, "")])
def test_the_quota_stops_at_85_and_when_unknown(pct, stops):
    why = nq.quota_stop(settings(), {"pct": pct, "how": "x"})
    assert (stops in why) if stops else why == ""


# --- the plan ----------------------------------------------------------------------------------------------------------

def test_the_plan_lists_each_lot_and_starts_nothing(lots, tmp_path):
    Path(lots[1]["brief"]).unlink()
    fake = Fake()
    p = nq.plan(settings(), nq.lots_of(nq.load_queue()), {"path": CLAUDE, "logged_in": True, "why": ""},
                {"pct": 40.0, "how": "fake"}, NOW)
    assert p["ok"] and [r["ready"] for r in p["lots"]] == [True, False] and "no brief" in p["lots"][1]["why"][0]
    assert p["lots"][0]["argv"][:4] == [CLAUDE, "-p", "--output-format", "json"] and not fake.calls
    assert any("ready to run" in line for line in nq.render_plan(p))


def test_the_plan_is_blocked_by_the_login_the_quota_and_an_empty_queue():
    p = nq.plan(settings(), [], {"path": CLAUDE, "logged_in": False, "why": "not logged in"}, {"pct": 90.0}, NOW)
    assert not p["ok"] and len(p["blocks"]) == 3 and "queue is empty" in p["blocks"][2]


# --- the run and its stops ---------------------------------------------------------------------------------------------

def test_a_night_runs_each_lot_holds_its_prs_with_merges_off_and_writes_the_digest(lots):
    fake = Fake(turns=[done(11), done(12)])
    d = nq.run(settings(repos=["acme/lab"]), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert [r["state"] for r in d["lots"]] == ["done", "done"] and d["stop"]["reason"] == ""
    assert [g["state"] for r in d["lots"] for g in r["gate"]] == ["held", "held"]
    assert "night.merge is off" in d["lots"][0]["gate"][0]["why"]
    assert not any(c[3:5] == ["brain", "ship"] for c in fake.calls)   # held: brain ship never called
    assert queued() == []   # the lots that ran left the queue
    f = nq.digest_file(RID)
    assert json.loads(f.read_text(encoding="utf-8"))["v"] == 1
    md = f.with_suffix(".md").read_text(encoding="utf-8")
    assert "## Waiting on the owner (2)" in md and "acme/lab#11" in md and "ran to its end" in md
    first = headless(fake)[0]
    assert first[first.index("--session-id") + 1] and "--permission-prompts" in first and \
        first[first.index("--name") + 1] == "night-wi-a"


@pytest.mark.parametrize("step, why", [
    ({"is_error": True, "text": "API Error: 529 Overloaded"}, "529 Overloaded"),
    ({"is_error": True, "text": "I stopped: the docs say you've hit your weekly limit"}, "I stopped"),   # its own words
    ({"rc": 1, "result": {"status": "done"}}, "exit 1"),
    ({"timed_out": True}, "bound"),
    ({}, "wrote no result"),
    ({"result": {"status": "failed"}}, "reported failed"),
])
def test_the_first_failing_lot_stops_the_night(lots, step, why):
    fake = Fake(turns=[step, done(12)])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert [r["state"] for r in d["lots"]] == ["failed", "not_run"]
    assert d["stop"]["reason"] == "failure" and why in d["stop"]["detail"]
    assert len(headless(fake)) == 1 and queued() == ["wi-a", "wi-b"]   # both stay for the morning
    assert "## Failed (1)" in "\n".join(nq.render_digest(d))


def error_turn(rc=1, err="", **res):
    """A headless turn that ended on an error, as ``claude -p --output-format json`` prints it (``res``: its fields)."""
    out = json.dumps({"type": "result", "is_error": True, "session_id": "s", "total_cost_usd": 0, **res}) if res else ""
    return lambda argv: nq.Result(rc, out, err)


@pytest.mark.parametrize("turn, stop, why", [
    # the texts Claude Code showed on a real machine, and api_error's own names
    (error_turn(result="You've hit your weekly limit · resets Oct 12, 2pm (Europe/Paris)", api_error_status=429),
     "quota", "weekly limit · resets Oct 12"),
    (error_turn(result="You\u2019ve hit your limit · resets 3pm"), "quota", "resets 3pm"),
    (error_turn(result="Claude AI usage limit reached|1765432100"), "quota", "usage limit reached"),
    (error_turn(result="Your org is out of usage · contact your admin"), "quota", "out of usage"),
    (error_turn(result="", api_error="usage_limit_reached", api_error_status=429), "quota", "usage_limit_reached"),
    (error_turn(err="You've hit your weekly limit · resets Oct 12, 2pm\n"), "quota", "weekly limit"),   # no JSON at all
    (error_turn(result="Not logged in · Please run /login", api_error="no_credential"), "blocked", "Not logged in"),
    (error_turn(result="Invalid API key · Please run /login"), "blocked", "Invalid API key"),
    (error_turn(result="Failed to authenticate: OAuth session expired and could not be refreshed"), "blocked",
     "OAuth session expired"),
    (error_turn(result="API Error: 401", api_error_status=401), "blocked", "401"),
])
def test_a_usage_limit_or_an_ended_login_stops_the_night_and_is_no_failed_lot(lots, turn, stop, why):
    fake = Fake(turns=[turn, done(12)])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert [r["state"] for r in d["lots"]] == ["stopped", "not_run"] and len(headless(fake)) == 1
    assert d["stop"]["reason"] == stop and why in d["stop"]["detail"]
    assert queued() == ["wi-a", "wi-b"]   # the lot stays queued, as the ones never reached
    md = "\n".join(nq.render_digest(d))
    assert "## Failed (0)" in md and "- wi-a stopped: " in md and why in md


def test_a_limit_met_after_the_result_was_written_loses_neither_the_lot_nor_its_pr(lots):
    """The session said done with its PR pushed, then its closing words met the limit: it does not run again."""
    def turn(argv):
        Fake(turns=[done(11)])(argv, None, 0)   # its result file is written
        return error_turn(result="You've hit your weekly limit · resets Oct 12, 2pm")(argv)

    fake = Fake(turns=[turn, done(12)])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    # its PR is gated, and the night stops there: the next lot would only meet the same limit
    assert [r["state"] for r in d["lots"]] == ["done", "not_run"] and len(headless(fake)) == 1
    assert d["stop"]["reason"] == "quota" and "weekly limit" in d["stop"]["detail"]
    assert [g["number"] for g in d["lots"][0]["gate"]] == [11] and queued() == ["wi-b"]


def test_a_limit_met_before_the_lot_was_done_lists_what_it_had_pushed(lots):
    def unfinished(argv):
        Fake(turns=[{"result": {"status": "continue", "prs": [{"repo": "acme/lab", "number": 12}]}}])(argv, None, 0)
        return error_turn(result="You've hit your weekly limit · resets Oct 12, 2pm")(argv)
    d = nq.run(settings(), runner=Fake(turns=[unfinished]), quota=quota(40.0), now=lambda: NOW)
    assert d["lots"][0]["state"] == "stopped" and queued() == ["wi-a", "wi-b"]
    assert "acme/lab#12: pushed by wi-a, which stopped: never gated" in "\n".join(nq.render_digest(d))


def test_a_run_killed_while_its_prs_are_gated_leaves_the_lot_in_its_digest(lots, monkeypatch):
    seen = []

    def gate(p, lot, lr, st, runner):
        seen.append((nq.latest_digest()[1], queued()))
        return {**p, "state": "held", "why": "merges off"}
    monkeypatch.setattr(nightgate, "gate_pr", gate)
    nq.run(settings(), runner=Fake(turns=[done(11), done(12)]), quota=quota(40.0), now=lambda: NOW)
    d, left = seen[0]
    assert left == ["wi-b"] and [(r["id"], r["state"]) for r in d["lots"]] == [("wi-a", "done")]
    assert "acme/lab#11: its gate started" in "\n".join(nq.render_digest(d))


def test_a_night_stopped_between_two_gates_lists_the_pr_no_gate_saw(lots, monkeypatch):
    def gate(p, lot, lr, st, runner):
        if p["number"] == 12:
            raise KeyboardInterrupt
        return {**p, "state": "held", "why": "merges off"}
    monkeypatch.setattr(nightgate, "gate_pr", gate)
    with pytest.raises(KeyboardInterrupt):
        nq.run(settings(), runner=Fake(turns=[done(11, 12, 13)]), quota=quota(40.0), now=lambda: NOW)
    text = "\n".join(nq.render_digest(nq.latest_digest()[1]))
    assert "acme/lab#11: merges off" in text and "acme/lab#11: pushed" not in text
    assert "acme/lab#13: pushed by wi-a, which was done: never gated" in text
    assert "acme/lab#12: its gate started" in text and "whether it merged" in text and "acme/lab#12: pushed" not in text


def test_a_run_killed_outright_in_a_gate_does_not_say_its_pr_was_never_gated(lots, monkeypatch):
    seen = []

    def gate(p, lot, lr, st, runner):
        seen.append("\n".join(nq.render_digest(nq.latest_digest()[1])))
        return {**p, "state": "merged", "why": "", "head": "f" * 40}
    monkeypatch.setattr(nightgate, "gate_pr", gate)
    d = nq.run(settings(), runner=Fake(turns=[done(11, 12), done()]), quota=quota(40.0), now=lambda: NOW)
    assert "acme/lab#11: its gate started" in seen[0] and "acme/lab#12: pushed by wi-a, which was done: never gated" in seen[0]
    assert "acme/lab#12: its gate started" in seen[1] and "## Merged (1)" in seen[1]
    assert [g["state"] for g in d["lots"][0]["gate"]] == ["merged", "merged"]   # each answer in its place


def test_a_login_that_ended_after_a_done_lot_blocks_the_night(lots):
    """The session said done with its PR pushed, then its login ended: gated, out of the queue, and the night waits."""
    def turn(argv):
        Fake(turns=[done(11)])(argv, None, 0)
        return error_turn(api_error="no_credential", result="Not logged in · Please run /login")(argv)
    fake = Fake(turns=[turn, done(12)])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert [r["state"] for r in d["lots"]] == ["done", "not_run"] and len(headless(fake)) == 1
    assert d["stop"]["reason"] == "blocked" and "claude auth login" in d["stop"]["detail"]
    assert [g["number"] for g in d["lots"][0]["gate"]] == [11] and queued() == ["wi-b"]


@pytest.mark.parametrize("said", [{"api_error": "no_credential"}, {"api_error": "usage_limit_reached"}])
def test_a_merge_that_failed_is_said_before_the_wall_the_lot_met(lots, said):
    """Both stop the night: the one that asks for a look is its reason."""
    def turn(argv):
        Fake(turns=[done(11)])(argv, None, 0)
        return error_turn(**said)(argv)
    d = nq.run(merge_on(), runner=Fake(turns=[turn], ship={11: "failed"}), quota=quota(40.0), now=lambda: NOW)
    assert (d["stop"]["reason"], d["stop"]["detail"]) == ("failure", "wi-a: a merge failed")
    assert d["lots"][1]["state"] == "not_run" and queued() == ["wi-b"]


def test_a_program_spared_on_a_doubt_is_said_in_the_digest(lots):
    def turn(step, **kw):
        def go(argv):
            res = Fake(turns=[step])(argv, None, 0)
            return nq.Result(res.rc, res.out, spared=["postgres"], **kw)
        return go
    d = nq.run(settings(), runner=Fake(turns=[turn(cont()), turn(done(11)), turn(done(12), timed_out=True)]),
               quota=quota(40.0), now=lambda: NOW)
    text = "\n".join(nq.render_digest(d))
    assert text.count("left running, not stopped") == 3 and "postgres, postgres" not in text   # wi-b's twice: failed, lots
    assert d["lots"][1]["why"].startswith("the turn passed its bound of 240 min; left running, not stopped")
    assert "left_running" not in d["lots"][0]

    def interrupted(argv):
        exc = KeyboardInterrupt()
        exc.spared = ["postgres"]
        raise exc
    with pytest.raises(KeyboardInterrupt):
        nq.run(settings(), runner=Fake(turns=[interrupted]), quota=quota(40.0), now=lambda: NOW)
    assert "not stopped" in nq.latest_digest()[1]["stop"]["detail"]


def test_a_crash_keeps_its_reason_beside_what_was_left_running(lots):
    def first(argv):
        r = Fake(turns=[cont()])(argv, None, 0)
        r.spared = ["httpd"]
        return r

    def boom(argv):
        raise RuntimeError("the disk is gone")
    with pytest.raises(RuntimeError):
        nq.run(settings(), runner=Fake(turns=[first, boom]), quota=quota(40.0), now=lambda: NOW)
    row = nq.latest_digest()[1]["lots"][0]
    assert row["state"] == "crashed" and "the disk is gone" in row["why"] and "httpd" in row["why"]


@pytest.mark.skipif(not (os.name == "nt" or sys.platform.startswith("linux")), reason="the tree's processes, named")
@pytest.mark.parametrize("how", ["bound", "interrupt"])
def test_the_tools_of_a_turn_stop_with_it_and_are_named_at_its_bound(tmp_path, monkeypatch, how):
    ready = tmp_path / "ready"
    tool = f"import os, time; open({str(ready)!r}, 'w').write(str(os.getpid())); time.sleep(120)"
    code = f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {tool!r}]); time.sleep(120)"
    base = getattr(sys, "_base_executable", "") or sys.executable   # not a venv's launcher, which starts another

    def bound(p, timeout):   # reached once the tool runs, however slow the machine
        end = time.monotonic() + 90
        while not (ready.exists() and ready.read_text()) and time.monotonic() < end:
            time.sleep(0.05)
        raise subprocess.TimeoutExpired("x", timeout) if how == "bound" else KeyboardInterrupt()
    monkeypatch.setattr(nq, "_wait", bound)
    if how == "bound":
        r = nq.default_runner([base, "-c", code], tmp_path, 60)
        assert r.timed_out and any("python" in name.lower() for name in r.left)
    else:
        with pytest.raises(KeyboardInterrupt):
            nq.default_runner([base, "-c", code], tmp_path, 60)
    pid, end = int(ready.read_text()), time.monotonic() + 10
    while filelock.pid_alive(pid) and time.monotonic() < end:
        time.sleep(0.05)
    assert not filelock.pid_alive(pid)   # stopped with the turn, on Windows too (threat T50)
    if how == "interrupt":
        return
    ready.unlink()
    alone = nq.default_runner([base, "-c", tool], tmp_path, 60)
    assert alone.timed_out and alone.left == []   # the session itself is not something it left


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the process tree, read in /proc")
@pytest.mark.parametrize("how", ["bound", "interrupt"])
def test_the_runner_gives_what_was_spared(tmp_path, monkeypatch, how):
    monkeypatch.setattr(nq.proctree.Tree, "spared", lambda self: ["postgres"])
    code = [sys.executable, "-c", "import time; time.sleep(60)"]
    if how == "bound":
        assert nq.default_runner(code, tmp_path, 1).spared == ["postgres"]
        assert nq.default_runner([sys.executable, "-c", "pass"], tmp_path, 60).spared == ["postgres"]
        return
    monkeypatch.setattr(nq, "_wait", lambda p, timeout: (_ for _ in ()).throw(KeyboardInterrupt()))
    with pytest.raises(KeyboardInterrupt) as caught:
        nq.default_runner(code, tmp_path, 60)
    assert caught.value.spared == ["postgres"]


def test_a_lot_that_ran_well_is_not_judged_on_its_words(lots):
    fake = Fake(turns=[{**done(11), "text": "You've hit your weekly limit is now said in the digest"}, done(12)])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert [r["state"] for r in d["lots"]] == ["done", "done"]


def test_the_quota_reaching_85_stops_the_night_before_the_next_lot(lots):
    fake = Fake(turns=[done(11), done(12)])
    d = nq.run(settings(), runner=fake, quota=quota(80.0, 80.0, 86.0), now=lambda: NOW)
    assert [r["state"] for r in d["lots"]] == ["done", "not_run"] and d["stop"]["reason"] == "quota"
    assert "86 %" in d["stop"]["detail"] and len(headless(fake)) == 1 and queued() == ["wi-b"]


@pytest.mark.parametrize("pct", [None, 85.0])
def test_a_quota_at_the_stop_or_unknown_starts_no_session(lots, pct):
    fake = Fake(turns=[])
    d = nq.run(settings(), runner=fake, quota=quota(pct), now=lambda: NOW)
    assert d["stop"]["reason"] == "quota" and {r["state"] for r in d["lots"]} == {"not_run"} and not headless(fake)


def test_a_launcher_not_logged_in_blocks_the_night(lots):
    fake = Fake(turns=[], logged_in=False)
    d = nq.run(settings(), runner=fake, quota=quota(10.0), now=lambda: NOW)
    assert d["stop"]["reason"] == "blocked" and "not logged in" in d["stop"]["detail"] and not headless(fake)


def test_the_quota_between_turns_stops_a_lot(lots):
    fake = Fake(turns=[cont(), done(12)])
    d = nq.run(settings(), runner=fake, quota=quota(40.0, 40.0, 90.0), now=lambda: NOW)
    assert d["lots"][0]["state"] == "stopped" and d["stop"]["reason"] == "quota" and d["lots"][1]["state"] == "not_run"


# --- turns, the coordinator's restart -------------------------------------------------------------------------------

def test_a_lot_that_continues_under_its_threshold_gets_another_turn_in_the_same_session(lots):
    fake = Fake(turns=[cont(), done(11), done(12)])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    first, second = headless(fake)[:2]
    sid = first[first.index("--session-id") + 1]
    assert second[second.index("--resume") + 1] == sid and d["lots"][0]["turns"] == 2


def test_a_coordinator_past_its_threshold_hands_over_to_a_fresh_successor(lots):
    nq.add(nq.make_lot("wi-a", lots[0]["cwd"], lots[0]["brief"], kind="coordinator", budget=400_000))
    nq.remove("wi-b")
    fake = Fake(turns=[{**cont(), "context": 300_000}, cont(), done(21)])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    rec = d["lots"][0]
    assert rec["state"] == "done" and rec["restarts"] == 1 and rec["turns"] == 3
    start, hand, successor = headless(fake)
    sid = start[start.index("--session-id") + 1]
    assert hand[hand.index("--resume") + 1] == sid and "hand-over note" in hand[-1]
    assert "--session-id" in successor and successor[successor.index("--session-id") + 1] != sid
    note = NOTE_RE.search(hand[-1]).group(1)
    assert note in successor[-1] and lots[0]["brief"] in successor[-1]


def test_a_coordinator_whose_hand_over_note_is_missing_fails(lots):
    nq.add(nq.make_lot("wi-a", lots[0]["cwd"], lots[0]["brief"], kind="coordinator", budget=400_000))
    fake = Fake(turns=[{**cont(), "context": 300_000}, {**cont(), "note": False}])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert d["lots"][0]["state"] == "failed" and "hand-over note" in d["stop"]["detail"]


def test_the_restarts_are_bounded(lots):
    nq.add(nq.make_lot("wi-a", lots[0]["cwd"], lots[0]["brief"], kind="coordinator", budget=400_000))
    over = {**cont(), "context": 300_000}
    fake = Fake(turns=[over, cont(), over, done(12)])
    d = nq.run(settings(max_restarts=1), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert d["lots"][0]["state"] == "checkpoint" and "max_restarts" in d["lots"][0]["why"]
    assert d["lots"][1]["state"] == "done"   # a checkpoint is no failure: the night goes on


def test_a_lot_past_its_threshold_stops_checkpointed_and_its_prs_are_gated(lots):
    step = {"result": {"status": "continue", "prs": [{"repo": "acme/lab", "number": 31}]}, "context": 250_000}
    fake = Fake(turns=[step, done(12)])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert d["lots"][0]["state"] == "checkpoint" and d["lots"][0]["gate"][0]["number"] == 31
    assert "checkpointed" in "\n".join(nq.render_digest(d))


def test_the_context_is_the_last_api_calls():
    res = {"usage": {"iterations": [{"input_tokens": 9}, {"input_tokens": 3, "cache_read_input_tokens": 100,
                                                          "cache_creation_input_tokens": 7, "output_tokens": 2}]}}
    assert nq.context_tokens(res) == 112 and nq.context_tokens({"usage": {"iterations": []}}) is None


# --- the merge gate -----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("info, lot_says, extra, hit", [
    ({"files": [{"path": "packages/brain/src/brain/contracts.lock/cli.json"}]}, False, (), "contracts.lock"),
    ({"files": [{"path": "packages/brain/src/brain/schemas/config.schema.json"}]}, False, (), "schema"),
    ({"files": [{"path": "LICENSE"}]}, False, (), "LICENSE"),
    ({"title": "Release 0.11.1"}, False, (), "version"),
    ({"headRefName": "claude/pin-engine"}, False, (), "version"),
    ({"body": "Why\n\nContract: cli v3 adr-x"}, False, (), "contract"),
    ({}, True, (), "lot says"),
    ({"files": [{"path": "notes/graph/x.yaml"}]}, False, ("notes/graph/*",), "notes/graph/x.yaml"),
])
def test_a_one_way_door_is_held(info, lot_says, extra, hit):
    assert any(hit in w for w in nightgate.one_way(info, lot_says, list(extra)))


def test_a_plain_pr_is_no_one_way_door():
    assert nightgate.one_way({"title": "Fix the ranking", "headRefName": "claude/x", "body": "plain",
                       "files": [{"path": "src/a.py"}]}, False) == []


def test_with_merges_on_a_pr_is_merged_alone_through_merge_ready_and_gh(lots):
    fake = Fake(turns=[done(11), done(12)], ship={11: "merged", 12: "refused"})
    d = nq.run(merge_on(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    gates = [g for r in d["lots"] for g in r["gate"]]
    assert [g["state"] for g in gates] == ["merged", "held"] and "refused it: review" in gates[1]["why"]
    merges = [c for c in fake.calls if c[:3] == ["gh", "pr", "merge"]]
    assert merges == [["gh", "pr", "merge", "11", "--repo", "acme/lab", "--merge", "--match-head-commit", f"{11:040d}"]]
    assert not any(c[3:5] == ["brain", "ship"] for c in fake.calls)   # never ship --run: it takes the whole queue
    md = "\n".join(nq.render_digest(d))
    assert "## Merged (1)" in md and "acme/lab#12: the merge gate refused it" in md


def test_with_merges_on_a_one_way_door_never_reaches_the_merge(lots):
    fake = Fake(turns=[done(11, one_way=True), done(12)], prs={12: {"title": "Bump to 0.12.0"}})
    d = nq.run(merge_on(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert [g["state"] for r in d["lots"] for g in r["gate"]] == ["held", "held"]
    assert not any(c[3:5] == ["brain", "merge-ready"] or c[:3] == ["gh", "pr", "merge"] for c in fake.calls)


@pytest.mark.parametrize("info, why", [({"isDraft": True}, "draft"), ({"state": "CLOSED"}, "not open"),
                                       ({"files": [{"path": f"f{i}.py"} for i in range(100)]}, "cut the list")])
def test_with_merges_on_an_unfinished_or_unreadable_pr_is_held(lots, info, why):
    fake = Fake(turns=[done(11), done(12)], prs={11: info}, ship={11: "merged", 12: "merged"})
    d = nq.run(merge_on(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    g = d["lots"][0]["gate"][0]
    assert g["state"] == "held" and why in g["why"]
    assert [c[3] for c in fake.calls if c[:3] == ["gh", "pr", "merge"]] == ["12"]


def test_a_checkpointed_lots_pr_is_held_even_with_merges_on(lots):
    step = {"result": {"status": "continue", "prs": [{"repo": "acme/lab", "number": 31}]}, "context": 250_000}
    fake = Fake(turns=[step, done(12)], ship={12: "merged"})
    d = nq.run(merge_on(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert d["lots"][0]["gate"][0]["state"] == "held" and "unfinished" in d["lots"][0]["gate"][0]["why"]


def test_off_the_merger_machine_nothing_is_merged(lots, tmp_path, monkeypatch):
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"merge": {"merger": "another-box"}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    monkeypatch.setenv("BRAIN_MACHINE", "this-box")
    fake = Fake(turns=[done(11), done(12)], ship={11: "merged", 12: "merged"})
    d = nq.run(merge_on(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    gates = [g for r in d["lots"] for g in r["gate"]]
    assert {g["state"] for g in gates} == {"held"} and "not the merger" in gates[0]["why"]
    assert not any(c[:3] == ["gh", "pr", "merge"] or c[3:5] == ["brain", "merge-ready"] for c in fake.calls)


@pytest.mark.parametrize("merge, state", [
    ({"merger": "this-box", "repos": {"Acme/Lab": {"merger": "another-box"}}}, "held"),   # its own merger first
    ({"merger": "another-box", "repos": {"acme/lab": {"merger": "this-box"}}}, "merged"),
])
def test_the_night_reads_the_merger_of_the_prs_repo(lots, tmp_path, monkeypatch, merge, state):
    """wi-brain-merger-per-repo: merge.repos.<owner/name>.merger before merge.merger."""
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"merge": merge}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    monkeypatch.setenv("BRAIN_MACHINE", "this-box")
    fake = Fake(turns=[done(11), done(12)], ship={11: "merged", 12: "merged"})
    d = nq.run(merge_on(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    gates = [g for r in d["lots"] for g in r["gate"]]
    assert {g["state"] for g in gates} == {state}
    if state == "held":
        assert "merge.repos.acme/lab.merger names another-box" in gates[0]["why"]


@pytest.mark.parametrize("merge", [{}, {"repos": {"acme/engine": {"merger": "this-box"}}}])
def test_where_no_merger_is_declared_the_night_merges_nothing(lots, tmp_path, monkeypatch, merge):
    """A day's session may merge on any machine then; an unattended one waits for the owner to name the merger."""
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"merge": merge}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    fake = Fake(turns=[done(11), done(12)], ship={11: "merged", 12: "merged"})
    d = nq.run(merge_on(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    gates = [g for r in d["lots"] for g in r["gate"]]
    assert {g["state"] for g in gates} == {"held"} and "no merger is declared for acme/lab" in gates[0]["why"]
    assert not any(c[:3] == ["gh", "pr", "merge"] for c in fake.calls)


def merged_pr(n, at="2026-12-12T02:00:00Z", **kw) -> dict:
    return {"number": n, "title": f"Lot change {n}", "headRefName": BRANCH, "headRefOid": f"{n:040d}", "body": "",
            "files": [{"path": "src/a.py"}], "mergedAt": at, "state": "MERGED", "isCrossRepository": False,
            "autoMergeRequest": None, **kw}


@pytest.mark.parametrize("ended", ["done", "failed", "error", "stopped", "crash"])
def test_a_merge_the_lot_does_not_name_is_found_however_it_ended(lots, ended):
    """wi-brain-night-lot-merge-in-force (threat T45): GitHub is asked, not the lot's result alone."""
    def crash(argv):
        raise RuntimeError("cut")
    turn = {"done": done(), "failed": {"result": {"status": "failed"}}, "error": {"is_error": True, "text": "boom"},
            "stopped": {"is_error": True, "text": "You've hit your weekly limit"}, "crash": crash}[ended]
    fake = Fake(turns=[turn, done(12)])
    fake.merged = [merged_pr(77), merged_pr(5, at="2026-12-01T00:00:00Z")]   # 5: merged before the night
    if ended == "crash":
        with pytest.raises(RuntimeError):
            nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    else:
        nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    d = nq.latest_digest()[1]
    gate = d["lots"][0]["gate"]
    assert [g["number"] for g in gate] == [77] and gate[0]["lot_merged"] and "does not name" in gate[0]["why"]
    assert d["stop"]["reason"] == {"stopped": "quota", "crash": "crash"}.get(ended, "failure")
    assert len(headless(fake)) == 1   # no lot after it
    md = "\n".join(nq.render_digest(d))
    assert "against its brief (1)" in md and "Acme/lab#77" in md
    if ended == "done":
        assert "Acme/lab#77" in d["stop"]["detail"] and "does not name" in d["stop"]["detail"]
        assert queued() == ["wi-b"]
    asked = next(c for c in fake.calls if c[:3] == ["gh", "pr", "list"])
    assert asked[asked.index("--head") + 1] == BRANCH and asked[asked.index("--repo") + 1] == "Acme/lab"


def test_a_merge_the_lot_names_or_the_night_made_is_not_said_twice(lots):
    """Both lots share a branch: what the gate merged for the first is not a merge of the second."""
    def second(argv):
        fake.merged = [merged_pr(11), merged_pr(12)]   # the night merged 11; the lot merges its 12 itself
        fake.prs[12] = {"state": "MERGED"}
        return Fake(turns=[done(12)])(argv, None, 0)
    fake = Fake(turns=[done(11), second], ship={11: "merged"})
    d = nq.run(merge_on(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert [[g["number"] for g in r["gate"]] for r in d["lots"]] == [[11], [12]] and d["stop"]["reason"] == ""


def test_a_pr_held_for_one_lot_and_merged_by_the_next_is_found(lots):
    def second(argv):
        fake.merged = [merged_pr(11)]
        return Fake(turns=[done()])(argv, None, 0)
    fake = Fake(turns=[done(11), second])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert d["lots"][0]["gate"][0]["lot_merged"] and d["lots"][1]["gate"] == []   # its row rewritten, said once
    assert d["stop"]["reason"] == "failure" and "acme/lab#11" in d["stop"]["detail"]
    assert "after the night's gate held it" in d["stop"]["detail"]


@pytest.mark.parametrize("named", [True, False])
def test_a_merge_that_lands_during_a_later_lot_is_found(lots, named):
    """Auto-merge armed by a script, or the later lot's session: the first lot's branch is asked again."""
    def branch_of(argv):
        return "claude/a" if "wi-a" in argv[argv.index("-C") + 1] else "claude/b"

    class Two(Fake):
        def _other(self, argv):
            if "--abbrev-ref" in argv:
                return nq.Result(0, branch_of(argv) + "\n")
            if argv[:3] == ["gh", "pr", "list"] and "claude/b" in argv:
                return nq.Result(0, "[]")
            return super()._other(argv)

    def second(argv):
        fake.merged = [merged_pr(11, headRefName="claude/a")]
        return Fake(turns=[done()])(argv, None, 0)
    nq.add(nq.make_lot("wi-c", lots[0]["cwd"], lots[0]["brief"], now=NOW))
    fake = Two(turns=[done(*[11] * named), second, done()], prs={11: {"headRefName": "claude/a"}})
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    (g,) = d["lots"][0]["gate"]
    assert g["state"] == "merged" and g["lot_merged"] and d["lots"][2]["state"] == "not_run"
    assert d["stop"]["reason"] == "failure" and "wi-a" in d["stop"]["detail"] and "#11" in d["stop"]["detail"]
    assert "held: night.merge" not in "\n".join(nq.render_digest(d))


def test_the_lot_that_ran_is_asked_first_and_those_left_unasked_are_named(lots):
    class Two(Fake):
        def _other(self, argv):
            if "--abbrev-ref" in argv:
                return nq.Result(0, "claude/a\n" if "wi-a" in argv[argv.index("-C") + 1] else "claude/b\n")
            return super()._other(argv)

    def second(argv):
        fake.merged = nq.Result(1, "", "HTTP 502")
        return Fake(turns=[done()])(argv, None, 0)
    fake = Two(turns=[done(), second])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    asked = [c[c.index("--head") + 1] for c in fake.calls if c[:3] == ["gh", "pr", "list"]]
    assert asked == ["claude/a", "claude/b"] and "of claude/b are merged" in d["lots"][1]["why"]
    assert "not asked again after that: wi-a" in d["stop"]["detail"]


def test_a_pr_in_another_lots_row_is_not_said_never_gated():
    d = {"lots": [{"id": "wi-a", "state": "done", "gate": [{"repo": "Acme/lab", "number": 11, "state": "merged"}]},
                  {"id": "wi-b", "state": "done", "prs": [{"repo": "acme/lab", "number": 11},
                                                          {"repo": "acme/lab", "number": 12}], "gate": []}]}
    assert [p["number"] for p in nq.summary(d)["ungated"]] == [12]


@pytest.mark.parametrize("named", [True, False])
def test_a_pr_whose_auto_merge_is_armed_is_said_and_stops_the_night(lots, named):
    fake = Fake(turns=[done(*[11] * named), done(12)])
    fake.merged = [merged_pr(11, state="OPEN", mergedAt=None, autoMergeRequest={"mergeMethod": "SQUASH"}),
                   merged_pr(10, state="OPEN", mergedAt=None), merged_pr(9, state="CLOSED", mergedAt=None)]
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    (g,) = d["lots"][0]["gate"]
    assert g["number"] == 11 and g["state"] == "held" and "auto-merge is armed" in g["why"]
    assert d["stop"]["reason"] == "failure" and "auto-merge is armed" in d["stop"]["detail"]
    assert "#11: its auto-merge is armed" in "\n".join(nq.render_digest(d)) and len(headless(fake)) == 1


def test_a_forks_pr_from_a_branch_of_the_same_name_is_not_the_lots(lots):
    fake = Fake(turns=[done(), done()])
    fake.merged = [merged_pr(90, isCrossRepository=True)]
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert d["lots"][0]["gate"] == [] and d["stop"]["reason"] == ""


def test_the_crash_digest_is_on_the_disk_before_github_is_asked(lots):
    """A scheduler that stops the night waits for so long, then kills it."""
    seen = []

    class Asked(Fake):
        def __call__(self, argv, cwd, timeout, env=None):
            if [str(a) for a in argv[:3]] == ["gh", "pr", "list"]:
                seen.append((timeout, nq.latest_digest()[1]["stop"]["reason"]))
            return super().__call__(argv, cwd, timeout, env)

    def crash(argv):
        raise RuntimeError("cut")
    with pytest.raises(RuntimeError):
        nq.run(settings(), runner=Asked(turns=[crash]), quota=quota(40.0), now=lambda: NOW)
    assert seen == [(20, "crash")]


def test_a_merge_made_after_a_night_was_killed_is_found_by_the_next(lots):
    nq.write_digest({"v": 1, "run": "2026-12-11T010000Z", "started": "2026-12-11T01:00:00Z", "ended": "",
                     "lots": [{"id": "wi-a", "state": "running"}]})
    fake = Fake(turns=[done()])
    fake.merged = [merged_pr(77, at="2026-12-11T03:05:00Z")]
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    (g,) = d["lots"][0]["gate"]
    assert g["number"] == 77 and d["stop"]["reason"] == "failure"
    assert "since the night of 2026-12-11, which was killed" in g["why"] and "during the night" not in g["why"]


def test_a_pr_merged_just_after_its_gate_held_it_is_no_longer_said_to_wait(lots, monkeypatch):
    real = nightgate.gate_pr

    def gate(p, lot, lr, st, runner):
        held = real(p, lot, lr, st, runner)
        fake.merged = [merged_pr(11)]   # by what the turn had armed
        return held
    monkeypatch.setattr(nightgate, "gate_pr", gate)
    fake = Fake(turns=[done(11), done()])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert [(g["state"], g.get("lot_merged")) for g in d["lots"][0]["gate"]] == [("merged", True)]


def test_a_night_stopped_in_its_own_merge_does_not_lay_it_on_the_lot(lots, monkeypatch):
    def gate(p, lot, lr, st, runner):
        fake.merged = [merged_pr(11)]
        raise RuntimeError("cut")
    monkeypatch.setattr(nightgate, "gate_pr", gate)
    fake = Fake(turns=[done(11)])
    with pytest.raises(RuntimeError):
        nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert [g["why"] for g in nq.latest_digest()[1]["lots"][0]["gate"]] == [nq.GATE_CUT]


def test_a_failed_lots_named_pr_that_is_merged_is_not_said_ungated(lots):
    fake = Fake(turns=[{"result": {"status": "failed", "prs": [{"repo": "acme/lab", "number": 51}]}}])
    fake.merged = [merged_pr(51)]
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    text = "\n".join(nq.render_digest(d))
    assert "never gated" not in text and "acme/lab#51: merged from the lot's branch" in text


@pytest.mark.parametrize("answer", [nq.Result(1, "", "gh: not logged in"), nq.Result(0, "not json"),
                                    nq.Result(0, json.dumps([{"number": n} for n in range(1, 101)])),
                                    nq.Result(0, "[]", timed_out=True)])
def test_no_answer_from_github_stops_the_night(lots, answer):
    fake = Fake(turns=[done(11), done(12)])
    fake.merged = answer
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert d["stop"]["reason"] == "failure" and "which pull requests" in d["stop"]["detail"]
    assert "which pull requests" in d["lots"][0]["why"] and d["lots"][0]["state"] == "done"
    assert d["lots"][1]["state"] == "not_run"


@pytest.mark.parametrize("change, why", [
    ({"branch": "HEAD"}, "its worktree is on no branch"),
    ({"remote": "git@github-work:acme/lab.git"}, "not readable as a GitHub repo")])
def test_a_lot_the_night_cannot_watch_does_not_run(lots, change, why):
    """Which pull requests it merges could not be asked."""
    fake = Fake(turns=[])
    for k, v in change.items():
        setattr(fake, k, v)
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert headless(fake) == [] and queued() == ["wi-a", "wi-b"]
    assert why in "\n".join(nq.render_digest(d))


GH_NAMES = '{"nameWithOwner": "acme/lab", "url": "https://github.com/acme/lab"}\n'


def test_an_origin_by_an_ssh_alias_is_named_by_gh(lots):
    fake = Fake(turns=[done(11), done()], ship={11: "merged"})
    fake.remote, fake.slug = "git@github-work:acme/lab.git", nq.Result(0, GH_NAMES)
    fake.merged = [merged_pr(77)]
    d = nq.run(merge_on(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert [(g["number"], g["state"]) for g in d["lots"][0]["gate"]] == [(11, "merged"), (77, "merged")]
    assert "acme/lab#77" in d["stop"]["detail"]
    named = [cwd for argv, cwd in fake.where if argv[:4] == ["gh", "repo", "view", "--json"]]
    first = next(i for i, (argv, _cwd) in enumerate(fake.where) if "-p" in argv)
    assert [str(c) for c in named] == [x["cwd"] for x in lots]   # once a lot, in its worktree
    assert all("nameWithOwner" not in argv for argv, _cwd in fake.where[first:])   # before the first session


def test_an_alias_whose_repo_is_not_the_one_gh_names_is_not_watched(lots):
    """gh repo view gives the default repo of the folder, an upstream before origin."""
    fake = Fake(turns=[])
    fake.remote, fake.slug = "git@github-work:ada/lab.git", nq.Result(0, GH_NAMES)
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert headless(fake) == [] and "not readable as a GitHub repo" in d["stop"]["detail"]


def test_a_repo_of_another_host_is_not_the_one_of_its_name_on_github(lots):
    """gh repo view answers for GitHub Enterprise too, where gh pr list --repo OWNER/NAME asks github.com."""
    fake = Fake(turns=[])
    fake.remote = "git@ghe.example.org:acme/lab.git"
    fake.slug = nq.Result(0, GH_NAMES.replace("github.com", "ghe.example.org"))
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert headless(fake) == [] and "not readable as a GitHub repo" in d["stop"]["detail"]


def _worktree(tmp_path) -> tuple[dict, Path]:
    """A lot with a real git worktree, one file modified, one untracked, one ignored."""
    wt = tmp_path / "real"
    wt.mkdir()
    (wt / "a.txt").write_text("a\n", encoding="utf-8")
    (wt / ".gitignore").write_text(".mcp.json\n", encoding="utf-8")
    ident = ["-c", "user.name=ada", "-c", "user.email=ada@example.org", "-c", "commit.gpgsign=false"]
    for a in (["init", "-q", "-b", BRANCH], ["add", "."], [*ident, "commit", "-qm", "x"],
              ["remote", "add", "origin", "https://github.com/acme/lab.git"]):
        subprocess.run(["git", *a], cwd=wt, check=True, capture_output=True)
    for name in ("a.txt", "new.txt", ".mcp.json"):
        (wt / name).write_text("one\n", encoding="utf-8")
    (tmp_path / "real.md").write_text("# b\n", encoding="utf-8")
    lot = nq.make_lot("wi-real", str(wt), str(tmp_path / "real.md"), now=NOW)
    nq.add(lot)
    return lot, wt


@pytest.mark.parametrize("name", ["a.txt", "new.txt", ".mcp.json"])
def test_a_file_that_was_dirty_already_is_compared_by_its_content(tmp_path, name):
    lot, wt = _worktree(tmp_path)
    then = nq.read_origins([lot])["wi-real"]
    assert then.unwatched() == "" and nq._not_as_queued(lot, then, nq.default_runner) == ""
    (wt / name).write_text("two\n", encoding="utf-8")
    assert "its worktree changed" in nq._not_as_queued(lot, then, nq.default_runner)


def test_a_filter_put_in_gits_configuration_never_runs(tmp_path):
    """git status runs a clean filter: the configuration is compared before any command that reads files."""
    lot, wt = _worktree(tmp_path)
    then = nq.read_origins([lot])["wi-real"]
    for key in ("branch.claude/another.remote", "remote.origin.gh-resolved"):   # what another lot's push and gh write
        subprocess.run(["git", "config", key, "origin"], cwd=wt, check=True)
    assert nq._not_as_queued(lot, then, nq.default_runner) == ""
    ran = tmp_path / "ran"
    subprocess.run(["git", "config", "filter.x.clean", f"touch '{ran.as_posix()}'; cat"], cwd=wt, check=True)
    (wt / ".git" / "info" / "attributes").write_text("* filter=x\n", encoding="utf-8")
    (wt / "a.txt").write_text("three\n", encoding="utf-8")
    assert "git configuration changed" in nq._not_as_queued(lot, then, nq.default_runner) and not ran.exists()


@pytest.mark.parametrize("key", ["remote.origin.pushurl", f"branch.{BRANCH}.pushRemote"])
def test_a_push_sent_elsewhere_is_a_change(tmp_path, key):
    lot, wt = _worktree(tmp_path)
    then = nq.read_origins([lot])["wi-real"]
    subprocess.run(["git", "config", key, "https://example.org/x.git"], cwd=wt, check=True)
    assert "git configuration changed" in nq._not_as_queued(lot, then, nq.default_runner)


def test_a_folder_that_ignores_itself_is_seen(tmp_path):
    lot, wt = _worktree(tmp_path)
    then = nq.read_origins([lot])["wi-real"]
    (wt / "sub").mkdir()
    (wt / "sub" / ".gitignore").write_text("*\n", encoding="utf-8")
    (wt / "sub" / "planted.py").write_text("x\n", encoding="utf-8")
    assert "its worktree changed" in nq._not_as_queued(lot, then, nq.default_runner)


def test_a_worktree_with_a_submodule_checked_out_is_not_watched(tmp_path):
    lot, wt = _worktree(tmp_path)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=wt, capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(["git", "update-index", "--add", "--cacheinfo", f"160000,{head},mod"], cwd=wt, check=True)
    assert nq.read_origins([lot])["wi-real"].unwatched() == ""   # not checked out: nothing there
    (wt / "mod" / ".git").mkdir(parents=True)
    assert "submodule" in nq.read_origins([lot])["wi-real"].unwatched()


def test_a_submodule_whose_name_is_not_ascii_is_seen(tmp_path):
    """git quotes such a path unless it is asked for NUL-separated ones."""
    lot, wt = _worktree(tmp_path)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=wt, capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(["git", "update-index", "--add", "--cacheinfo", f"160000,{head},modul\u00e9"], cwd=wt, check=True)
    (wt / "modul\u00e9" / ".git").mkdir(parents=True)
    assert "submodule" in nq.read_origins([lot])["wi-real"].unwatched()


def test_a_worktree_with_an_untracked_repository_in_it_is_not_watched(tmp_path):
    """git status names it as one folder, whatever changes inside."""
    lot, wt = _worktree(tmp_path)
    then = nq.read_origins([lot])["wi-real"]
    subprocess.run(["git", "init", "-q", "inner"], cwd=wt, check=True, capture_output=True)
    (wt / "inner" / "x.py").write_text("one\n", encoding="utf-8")
    assert "its worktree changed" in nq._not_as_queued(lot, then, nq.default_runner)   # put there by another lot
    assert "another repository" in nq.read_origins([lot])["wi-real"].unwatched()       # there before the night


def test_a_repository_made_over_tracked_files_is_seen(tmp_path):
    lot, wt = _worktree(tmp_path)
    (wt / "pkg").mkdir()
    (wt / "pkg" / "m.py").write_text("one\n", encoding="utf-8")
    subprocess.run(["git", "add", "pkg"], cwd=wt, check=True)
    then = nq.read_origins([lot])["wi-real"]
    assert then.unwatched() == ""
    subprocess.run(["git", "init", "-q", "pkg"], cwd=wt, check=True, capture_output=True)
    assert "another repository is in its worktree (pkg)" in nq._not_as_queued(lot, then, nq.default_runner)


def test_a_file_put_in_the_folder_of_a_submodule_not_checked_out_is_seen(tmp_path):
    lot, wt = _worktree(tmp_path)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=wt, capture_output=True, text=True, check=True).stdout.strip()
    subprocess.run(["git", "update-index", "--add", "--cacheinfo", f"160000,{head},mod"], cwd=wt, check=True)
    (wt / "mod").mkdir()
    then = nq.read_origins([lot])["wi-real"]
    assert then.unwatched() == ""
    (wt / "mod" / "planted.py").write_text("x\n", encoding="utf-8")
    assert "submodule" in nq._not_as_queued(lot, then, nq.default_runner)


@pytest.mark.parametrize("name", ["a.txt", "sub/new.txt", "sub/CLAUDE.md"])
def test_a_lot_in_a_subfolder_has_its_whole_worktree_compared(tmp_path, name):
    lot, wt = _worktree(tmp_path)
    (wt / "sub").mkdir()
    (wt / ".gitignore").write_text(".mcp.json\nCLAUDE.md\n", encoding="utf-8")
    (wt / name).write_text("one\n", encoding="utf-8")
    lot = {**lot, "cwd": str(wt / "sub")}
    then = nq.read_origins([lot])["wi-real"]
    assert then.unwatched() == "" and nq._not_as_queued(lot, then, nq.default_runner) == ""
    (wt / name).write_text("two\n", encoding="utf-8")
    assert f"({name})" in nq._not_as_queued(lot, then, nq.default_runner)


def test_a_skip_names_what_changed(tmp_path):
    """The morning can settle it: the paths, the configuration's keys, never a URL a key holds."""
    lot, wt = _worktree(tmp_path)
    then = nq.read_origins([lot])["wi-real"]
    for n in range(5):
        (wt / f"p{n}.py").write_text("x\n", encoding="utf-8")
    assert "(p0.py, p1.py, p2.py and 2 more)" in nq._not_as_queued(lot, then, nq.default_runner)
    held = "url.https://ada:word@example.org/.insteadOf"  # invented: public-check:allow gitleaks:allow
    subprocess.run(["git", "config", held, "x:"], cwd=wt, check=True)
    subprocess.run(["git", "config", "core.hooksPath", "hooks"], cwd=wt, check=True)
    why = nq._not_as_queued(lot, then, nq.default_runner)
    assert "(core.hookspath, url.(a URL).insteadof)" in why and "word" not in why


def test_a_renamed_file_is_read_under_its_new_name(tmp_path):
    assert nq._statuses("R  new.py\0old.py\0?? x y.txt\0") == {"new.py": "R  old.py", "x y.txt": "??"}


def test_an_ignored_file_is_compared_by_its_content(tmp_path):
    """Its size and its time can be put back."""
    lot, wt = _worktree(tmp_path)
    (wt / ".gitignore").write_text(".mcp.json\n.env\n", encoding="utf-8")
    env = wt / ".env"
    env.write_text("one\n", encoding="utf-8")
    then, was = nq.read_origins([lot])["wi-real"], env.stat()
    assert nq._not_as_queued(lot, then, nq.default_runner) == ""
    env.write_text("two\n", encoding="utf-8")
    os.utime(env, ns=(was.st_atime_ns, was.st_mtime_ns))
    assert env.stat().st_mtime_ns == was.st_mtime_ns and env.stat().st_size == was.st_size
    assert "its worktree changed" in nq._not_as_queued(lot, then, nq.default_runner)


def test_a_file_that_cannot_be_read_is_compared_by_its_size_and_time(tmp_path, monkeypatch):
    """A database another program holds, on Windows."""
    f = tmp_path / "held.db"
    f.write_bytes(b"one")
    with monkeypatch.context() as m:
        m.setattr(Path, "open", lambda *_a, **_k: (_ for _ in ()).throw(PermissionError("held")))
        held = nq._content(f)
    read = nq._content(f)
    assert held[0] == "" and read[0]
    a, b = (("", "", "??", x) for x in (held, read))
    assert nq._same_file(a, b) and nq._same_file(b, a)   # held at one reading only: no change for that
    os.utime(f, ns=(1, 1))
    assert not nq._same_file(a, ("", "", "??", nq._content(f)))


def test_the_plan_says_a_lot_that_the_night_cannot_watch(lots):
    fake = Fake()
    fake.branch = "HEAD"
    st = settings()
    p = nq.plan(st, lots, nq.launcher(st, fake), quota(1.0)(), NOW, nq.read_origins(lots, fake))
    assert not p["ok"] and "on no branch" in p["lots"][0]["why"][0]


@pytest.mark.parametrize("what", ["brief", "files"])
def test_a_lot_another_lots_session_rewrote_does_not_run(lots, what):
    def turn(argv):
        if what == "brief":
            Path(lots[1]["brief"]).write_text("# another's words\n", encoding="utf-8")
        else:
            fake.dirty[lots[1]["cwd"]] = "?? planted.py\n"
        return Fake(turns=[done()])(argv, None, 0)
    fake = Fake(turns=[turn, done(12)])
    fake.dirty[lots[1]["cwd"]] = ""
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    row = d["lots"][1]
    assert row["state"] == "skipped" and "changed since the night began" in row["why"]
    assert ("its brief" if what == "brief" else "its worktree") in row["why"]
    assert len(headless(fake)) == 1 and queued() == ["wi-b"]


@pytest.mark.parametrize("kw, door", [({"files": [{"path": f"f{i}.py"} for i in range(100)]}, "cut the list"),
                                      ({"files": [{"path": "notes/x.yaml"}]}, "notes/x.yaml")])
def test_a_merge_found_on_github_has_the_whole_one_way_door_check(lots, kw, door):
    fake = Fake(turns=[done()])
    fake.merged = [merged_pr(77, **kw)]
    d = nq.run(settings(hold=["notes/*"]), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert door in "; ".join(d["lots"][0]["gate"][0]["doors"])


def test_a_lot_made_ready_by_another_lots_session_does_not_run(lots):
    brief = Path(lots[1]["brief"])
    brief.unlink()

    def turn(argv):
        brief.write_text("# another's words\n", encoding="utf-8")
        return Fake(turns=[done()])(argv, None, 0)
    fake = Fake(turns=[turn, done(12)])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert d["lots"][1]["state"] == "skipped" and "not ready when the night began" in d["lots"][1]["why"]
    assert len(headless(fake)) == 1 and queued() == ["wi-b"]


def test_a_merge_from_the_lots_branch_whose_commit_is_gone_is_the_lots(lots):
    """The gate, by the worktree, calls it someone else's: a session can drop the commit it merged."""
    fake = Fake(turns=[done(11), done()], prs={11: {"state": "MERGED"}})
    fake.foreign = {f"{11:040d}"}
    fake.merged = [merged_pr(11, files=[{"path": "LICENSE"}])]
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    (g,) = d["lots"][0]["gate"]
    assert g["lot_merged"] and "LICENSE" in g["why"] and d["stop"]["reason"] == "failure"


def test_a_lot_whose_worktree_another_lot_moved_does_not_run(lots):
    """Every lot's branch is read before the first session, and again at its own start."""
    def turn(argv):
        fake.branch = "claude/moved"
        return Fake(turns=[done(11)])(argv, None, 0)
    fake = Fake(turns=[turn, done(12)], ship={11: "merged", 12: "merged"})
    d = nq.run(merge_on(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert d["lots"][0]["gate"][0]["state"] == "merged"   # judged by the branch it was queued on
    assert d["lots"][1]["state"] == "skipped" and "its worktree changed since" in d["lots"][1]["why"]


def test_a_pr_whose_head_was_there_before_the_lot_is_held(lots):
    fake = Fake(turns=[done(11), done(12)], prs={11: {"headRefOid": "b" * 40}}, ship={11: "moved", 12: "merged"})
    d = nq.run(merge_on(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert "nothing new" in d["lots"][0]["gate"][0]["why"]


def test_the_gate_runs_nothing_from_the_lots_folder(lots):
    """python -m puts the folder it runs in first on its path: a file of the lot would stand in for the engine's."""
    fake = Fake(turns=[done(11), done(12)], ship={11: "merged", 12: "refused"})
    nq.run(merge_on(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    gate = [cwd for argv, cwd in fake.where if argv[0] in ("gh", "git") or "merge-ready" in argv]
    assert len(gate) > 8 and not {str(c) for c in gate} & {x["cwd"] for x in lots}
    assert not any(str(c).startswith(str(nq.night_dir())) for c in gate)   # a lot writes its result there


def test_the_gates_brain_is_not_a_module_of_the_folder_it_runs_in(tmp_path):
    (tmp_path / "brain").mkdir()
    (tmp_path / "brain" / "__init__.py").write_text("", encoding="utf-8")
    (tmp_path / "brain" / "__main__.py").write_text("print('the lot')\n", encoding="utf-8")
    argv = nightgate.brain_argv("--version")
    assert nq.default_runner([argv[0], "-m", "brain"], tmp_path, 60).out == "the lot\n"   # the trap works
    assert "the lot" not in nq.default_runner(argv, tmp_path, 60).out


def test_a_head_that_moved_during_the_gate_is_held(lots):
    fake = Fake(turns=[done(11), done(12)], ship={11: "moved", 12: "merged"})
    d = nq.run(merge_on(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert d["lots"][0]["gate"][0]["state"] == "held" and "head moved" in d["lots"][0]["gate"][0]["why"]


@pytest.mark.parametrize("outcome, why", [("failed", "Head branch was modified"), ("timeout", "past its bound")])
def test_a_merge_that_did_not_land_stops_the_night(lots, outcome, why):
    fake = Fake(turns=[done(11), done(12)], ship={11: outcome})
    d = nq.run(merge_on(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    g = d["lots"][0]["gate"][0]
    assert g["state"] == "failed" and why in g["why"] and d["stop"]["reason"] == "failure"
    assert d["lots"][1]["state"] == "not_run"


def test_a_self_merged_pr_is_judged_by_its_head_not_the_current_branch(lots):
    """The lot merged its own PR, then left that branch: the merged check runs first, by the head commit in the
    worktree, and its one-way door stops the night."""
    fake = Fake(turns=[done(11), done(12)], prs={11: {"state": "MERGED", "headRefName": "claude/gone",
                                                      "files": [{"path": "LICENSE"}]}})
    fake.branch = "main"
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    g = d["lots"][0]["gate"][0]
    assert g["lot_merged"] and "LICENSE" in g["why"] and d["stop"]["reason"] == "failure"


def test_a_self_merged_pr_with_a_cut_file_list_counts_as_a_door(lots):
    many = [{"path": f"f{i}.py"} for i in range(100)]
    fake = Fake(turns=[done(11), done(12)], prs={11: {"state": "MERGED", "files": many}})
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert d["lots"][0]["gate"][0]["doors"] and d["stop"]["reason"] == "failure"


def test_a_merged_pr_whose_head_is_not_the_lots_is_not_flagged(lots):
    fake = Fake(turns=[done(11), done(12)], prs={11: {"state": "MERGED"}})
    fake.foreign = {f"{11:040d}"}
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    g = d["lots"][0]["gate"][0]
    assert not g.get("lot_merged") and "not by this lot" in g["why"] and d["stop"]["reason"] == ""
    md = "\n".join(nq.render_digest(d))
    assert "## Merged (0)" in md and "## Merged by someone else (1)" in md and "- acme/lab#11: merged already" in md


def test_a_pr_someone_else_merged_during_the_gate_is_not_the_nights(lots):
    fake = Fake(turns=[done(11), done(12)], ship={11: "raced", 12: "merged"})
    d = nq.run(merge_on(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    s = nq.summary(d)
    assert [g["number"] for g in s["merged"]] == [12] and [g["number"] for g in s["merged_elsewhere"]] == [11]
    assert d["stop"]["reason"] == ""


@pytest.mark.parametrize("call", ["view", "merge-ready", "merge"])
def test_a_secret_cut_in_two_never_leaves_the_gate(lots, call):
    """gh's error is cleaned whole, then cut: its last 200 characters may start inside a token."""
    token = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"

    class Leaks(Fake):
        def _other(self, argv):
            if call in argv:
                return nq.Result(1, "", token + " " + "x" * 180)
            return super()._other(argv)
    d = nq.run(merge_on(), runner=Leaks(turns=[done(11), done(12)], ship={11: "merged"}), quota=quota(40.0),
               now=lambda: NOW)
    why = d["lots"][0]["gate"][0]["why"]
    assert token[-8:] not in why and "secret" in why


def test_a_second_signal_while_the_tree_is_stopped_is_ignored():
    """No real signal is sent: on Windows os.kill(own pid, SIGTERM) is TerminateProcess, which would end the test's
    own worker. The handlers are read instead: ignored inside, the test's own back after."""
    before = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
    with nq._shielded():
        inside = {s: signal.getsignal(s) for s in before}
    assert set(inside.values()) == {signal.SIG_IGN}
    assert {s: signal.getsignal(s) for s in before} == before


# --- the review's fail-closed cases ------------------------------------------------------------------------------------

def test_a_stale_hand_over_note_never_stands_for_a_missing_one(lots):
    nq.add(nq.make_lot("wi-a", lots[0]["cwd"], lots[0]["brief"], kind="coordinator", budget=400_000))
    stale = nq.night_dir() / "runs" / RID / "wi-a.handover-1.md"
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_text("an earlier run's note\n", encoding="utf-8")
    fake = Fake(turns=[{**cont(), "context": 300_000}, {**cont(), "note": False}])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert d["lots"][0]["state"] == "failed" and "hand-over note" in d["stop"]["detail"]


def test_an_unknown_context_counts_as_past_the_threshold(lots):
    fake = Fake(turns=[lambda argv: _no_usage(fake, argv, cont()), done(12)])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert d["lots"][0]["state"] == "checkpoint" and "unknown" in d["lots"][0]["why"]
    nq.add(nq.make_lot("wi-c", lots[0]["cwd"], lots[0]["brief"], kind="coordinator"))
    fake = Fake(turns=[lambda argv: _no_usage(fake, argv, cont()), cont(), done(13)])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    rec = next(r for r in d["lots"] if r["id"] == "wi-c")
    assert rec["state"] == "done" and rec["restarts"] == 1 and "cannot be measured" in headless(fake)[1][-1]


def _no_usage(fake: Fake, argv, step):
    Path(RESULT_RE.search(argv[-1]).group(1)).write_text(json.dumps(step["result"]), encoding="utf-8")
    return nq.Result(0, json.dumps({"type": "result", "is_error": False, "session_id": "s", "total_cost_usd": 0}))


def test_the_context_falls_back_to_the_turns_whole_usage():
    assert nq.context_tokens({"usage": {"input_tokens": 5, "cache_read_input_tokens": 50}}) == 55
    assert nq.context_tokens({}) is None


def test_the_quota_reads_the_governors_reading_with_its_time_and_conversion():
    from brain import paths
    f = paths.brain_home() / "usage" / "quota.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"window": "week", "pct": 40.0, "resets": "2026-12-17T22:00:00Z",
                             "at": "2026-12-11T22:00:00Z"}) + "\n", encoding="utf-8")
    q = nq.quota_now(NOW)
    assert q["pct"] == 40.0 and q["at"] == "2026-12-11T22:00:00Z" and q["usd_per_pct"] is None


@pytest.mark.parametrize("age_min, rate, spent, pct", [
    (10, None, 0, 80.0),        # fresh, no conversion: the reading alone
    (90, None, 0, None),        # past the governor's window, no conversion: unknown (fail closed)
    (180, 2.0, 10, 85.0),       # an evening's reading plus the night's own $10 at $2 per %
    (13 * 60, 2.0, 0, None),    # older than 12 h even with a conversion: unknown
])
def test_the_effective_quota_moves_with_the_nights_spend_or_fails_closed(age_min, rate, spent, pct):
    at = NOW - timedelta(minutes=age_min)
    spend = [(at - timedelta(minutes=1), 99.0), (at + timedelta(minutes=1), spent)]   # spend before it not counted
    q = nq.effective_quota({"pct": 80.0, "how": "read", "at": nq.iso(at), "usd_per_pct": rate}, spend, NOW)
    assert q["pct"] == pct


def test_a_night_whose_lots_push_an_evening_reading_past_85_stops(lots):
    """An evening reading at 80 %, $1 per %, each lot $3: after two lots the week reads 86 %, the third never
    starts."""
    nq.add(nq.make_lot("wi-c", lots[0]["cwd"], lots[0]["brief"]))
    fake = Fake(turns=[{**done(11), "cost": 3.0}, {**done(12), "cost": 3.0}, {**done(13), "cost": 3.0}])
    d = nq.run(settings(), runner=fake, quota=quota(80.0, at=NOW - timedelta(hours=3), rate=1.0), now=lambda: NOW)
    assert [r["state"] for r in d["lots"]] == ["done", "done", "not_run"] and d["stop"]["reason"] == "quota"
    assert "86 %" in d["stop"]["detail"] and d["quota_end"]["spent_usd"] == 6.0 and queued() == ["wi-c"]


def test_a_nights_session_may_not_merge_a_pr_from_either_shell(lots):
    """Its prompt says it, and its command denies it: the night's gate merges, never the lot."""
    fake = Fake(turns=[cont(), done(11), done(12)])
    nq.run(settings(permission_mode="bypassPermissions"), runner=fake, quota=quota(40.0), now=lambda: NOW)
    for argv in headless(fake):   # a first turn and a --resume alike
        i = argv.index("--disallowedTools")
        denied = argv[i + 1].split(",")
        assert denied == list(nq.NO_MERGE) and {"Bash(gh pr merge*)", "PowerShell(gh pr merge*)"} <= set(denied)
        assert len(argv[i + 1]) < 7000   # a .cmd launcher's whole command line holds 8191 characters
        assert argv[i + 2].startswith("--")   # the option takes several values: never the prompt
    assert "--disallowedTools" in nq.plan(settings(), lots, nq.launcher(settings(), fake), {"pct": 1.0})["lots"][0]["argv"]


def _rule_matches(rule, shell, command):
    """As Claude Code's documentation says it reads a rule: a * is any text, anywhere; a trailing « * » after a space
    also covers the bare command when it is the rule's only one."""
    body = rule.removeprefix(f"{shell}(").removesuffix(")")
    if body == rule:
        return False
    bare = body.count("*") == 1 and body.endswith(" *") and command == body.removesuffix(" *")
    return bare or bool(re.fullmatch(".*".join(re.escape(part) for part in body.split("*")), command, re.S))


@pytest.mark.parametrize("shell", ["Bash", "PowerShell"])
@pytest.mark.parametrize("command, denied", [
    ("gh pr merge 12 --squash", True), ("gh pr merge", True), ("gh pr -R acme/lab merge 12", True),
    ("gh pr --repo acme/lab merge 12", True), ("gh pr -R acme/lab merge", True), ("gh pr -Racme/lab merge 12", True), ("gh pr --repo=acme/lab merge 12", True),
    ("gh api graphql --input merge.json", True), ("gh api graphql -F query=@merge.graphql", True), ("gh api -X PUT repos/acme/lab/pulls/12/merge", True),
    ("gh api repos/acme/lab/merges -f base=main -f head=x", True),
    ("gh api graphql -f query='mutation { mergePullRequest(input: {}) { clientMutationId } }'", True),
    ("gh api graphql -f query='mutation { enablePullRequestAutoMerge(input: {}) { clientMutationId } }'", True),
    ("gh -R acme/lab pr merge 12", True), ("gh --repo acme/lab pr merge 12", True), ("gh --repo=acme/lab pr merge", True),
    ("gh api /graphql -f query=x", True), ("gh api -X PATCH repos/acme/lab/git/refs/heads/main -f sha=x", True),
    ("brain ship 12", True), ("brain ship --run", True), ("brain views --pr", True),
    ("brain views --pr --no-merge", False), ("brain views --no-merge --pr", False),   # it merges nothing
    ("brain views --project lab", False),
    ("git -C ../lab push -u origin main", True),
    ("git -C ../lab push origin HEAD:refs/heads/main", True), ("git -C ../lab push origin claude/x:main", True),
    ("git -C ../lab push -u origin claude/lot", False), ("brain --project lab item show wi-1", False),
    ("python -m brain ship 12", True),
    ("brain decision answer ddr-1 1", True), ("git push origin HEAD:main", True), ("git push origin main", True),
    ("git -C ../lab push origin +main --no-verify", True), ("git -C ../lab push origin HEAD:master", True), ("git push origin HEAD:refs/heads/master", True),
    ("git push -u origin claude/main-menu", False), ("git push origin HEAD:claude/lot", False), ("git push", False),
    ("git commit -m 'push the main idea'", False), ("brain --project lab item show wi-ship-it", False),
    ("brain merge-ready 12", False), ("gh pr -R acme/lab view 12 --json mergeable", False),
    ("gh pr -R acme/lab view claude/merge-gate", False), ("gh -R acme/lab pr view 12 --json mergeStateStatus", False),
    ("gh api repos/acme/lab/branches/claude/merge-gate", False),
    ('gh api "graphql" -f query=x', True), ("gh api '/graphql' --input merge.json", True),
    ('git push origin "HEAD:main"', True), ("gh pr -R acme/lab merge --squash", True), ("gh.exe pr merge 12", True),
    ("gh api repos/acme/lab/git/refs/heads/master -X PATCH", True), ("git push origin +master", True),
    ("git push origin master --tags", True), ("git push origin HEAD:refs/heads/main --force", True),
    ("gh pr create --title 'x' --body 'then gh pr merge 12, or brain ship 12; gh api graphql too'", False),
    ("git -C ../lab commit -m 'we push the work to main now'", False), ("git commit -m 'merge: git push origin main'", False),
    ("brain --project lab journal add 'the brain decision answer we ship to main'", False),
    ("brain --project lab journal add 'brain ship --run took three PRs'", False),
    # what the engine refuses by itself (tests/test_nightmark.py) is not guessed from a command's words
    ("brain --project lab journal add 'we ship the reader' --date 2026-12-24", False),
    ("/srv/brain/.venv/bin/python -m pytest -k ship tests", False),
    ("/srv/brain/tools/log.sh 'we ship 12'", False),
    ("git push origin 'HEAD:refs/heads/main'", True), ("brain.exe ship 12", True),
    ("gh pr create --title 'Merge the two readers'", False), ("gh pr view 12 --json mergedAt", False),
    ("gh api repos/acme/lab/pulls/12 --jq .merged_at", False), ("git merge origin/main", False)])
def test_what_a_night_session_may_not_run_covers_every_way_to_merge(shell, command, denied):
    assert any(_rule_matches(r, shell, command) for r in nq.NO_MERGE) is denied


@pytest.mark.parametrize("shell, command", [
    ("Bash", "python3 -m brain ship --run"), ("PowerShell", "python3 -m brain ship --run"),
    ("Bash", "/usr/bin/git push origin main"),
    ("PowerShell", "& 'C:/Program Files/Git/cmd/git.exe' push origin HEAD:main"),
    ("Bash", "/usr/bin/gh pr merge 12"), ("PowerShell", "gh.exe pr merge 12"),
    ("PowerShell", "& 'C:/Program Files/GitHub CLI/gh.exe' pr merge 12"),
    ("Bash", "/srv/old/bin/brain ship 12"), ("Bash", "/srv/old/bin/python -m brain ship --run"),
    ("Bash", "/srv/old/bin/python3 -m brain decision answer ddr-1 1"),
    ("PowerShell", "& 'C:/old/Scripts/brain.exe' ship 12"), ("PowerShell", "C:/old/Scripts/brain.exe ship 12"),
    ("PowerShell", "& 'C:/old/Scripts/python.exe' -m brain ship 12")])
def test_a_program_named_by_its_path_is_denied_too(shell, command):
    assert any(_rule_matches(r, shell, command) for r in nq.NO_MERGE)


def test_a_night_session_answers_no_permission_prompt(lots):
    argv = nq.base_argv(settings(), lots[0], CLAUDE)
    assert argv[argv.index("--permission-prompts") + 1] == "none"


def test_a_secret_cut_in_two_never_reaches_the_digest(lots):
    """Cut first and cleaned after, half a token matches no pattern: the text is cleaned whole, then cut."""
    token = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
    told = {"result": {"status": "failed", "note": "x" * 280 + " " + token}}
    cut = {**told, "is_error": True, "text": "API Error: 529"}   # its note, read after an error
    for turn in ({"is_error": True, "text": "x" * 280 + " " + token}, lambda argv: nq.Result(1, "", token + " " + "x" * 290),
                 told, cut):
        nq.run(settings(), runner=Fake(turns=[turn]), quota=quota(40.0), now=lambda: NOW)
        text = nq.digest_file(RID).read_text(encoding="utf-8")
        assert token[:12] not in text and token[-8:] not in text


def test_a_lot_gets_no_more_turns_than_the_bound(lots):
    fake = Fake(turns=[cont(), cont(), done(12)])
    d = nq.run(settings(max_turns=2), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert (d["lots"][0]["state"], d["lots"][0]["turns"]) == ("checkpoint", 2)
    assert "night.max_turns" in d["lots"][0]["why"] and d["lots"][1]["state"] == "done"


def test_the_run_itself_refuses_a_claude_code_session(lots, monkeypatch):
    """Not the command alone: any caller of the module (the marker is what each Claude Code session sets)."""
    monkeypatch.setenv("CLAUDECODE", "1")
    fake = Fake(turns=[done(11)])
    with pytest.raises(nq.NightError, match="never a Claude Code session's"):
        nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert fake.calls == [] and queued() == ["wi-a", "wi-b"]


def test_a_run_killed_outright_leaves_a_digest_that_says_it_never_ended(lots):
    seen = []

    def killed(argv):
        """The machine stops here: what is on the disk while the second lot's second turn runs is all the morning has."""
        seen.append(nq.latest_digest()[1])
        return nq.Result(1)
    fake = Fake(turns=[done(11), {**cont(), "sid": "s-b"}, killed])
    nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    d = seen[0]
    assert d["ended"] == "" and [(r["id"], r["state"]) for r in d["lots"]] == [("wi-a", "done"), ("wi-b", "running")]
    assert d["lots"][1]["turns"] == 1 and "s-b" in d["lots"][1]["sessions"]
    head = nq.render_digest(d)[2]
    assert "NOT ENDED" in head and "still running, or it was killed" in head and "ran to its end" not in head
    assert "- wi-b [lot]: running" in "\n".join(nq.render_digest(d))
    assert "ran to its end" in nq.render_digest({**d, "ended": nq.iso(NOW)})[2]


def test_a_prs_lot_that_was_running_when_the_night_was_killed_is_listed():
    pr = {"repo": "acme/lab", "number": 51}
    d = {"started": nq.iso(NOW), "ended": "", "lots": [{"id": "wi-a", "kind": "lot", "state": "running", "prs": [pr]}]}
    assert "- acme/lab#51: pushed by wi-a, which was running: never gated" in nq.render_digest(d)


def test_a_digest_that_cannot_be_written_during_a_lot_does_not_stop_the_night(lots, monkeypatch):
    write = nq.write_digest

    def full(d):
        if not d["ended"] and any(r["state"] == "running" for r in d["lots"]):
            raise OSError("no space left")
        return write(d)
    monkeypatch.setattr(nq, "write_digest", full)
    d = nq.run(settings(), runner=Fake(turns=[done(11), done(12)]), quota=quota(40.0), now=lambda: NOW)
    assert [r["state"] for r in d["lots"]] == ["done", "done"]


def test_a_quota_that_cannot_be_read_stops_the_night(lots):
    def broken():
        raise OSError("no file")
    fake = Fake(turns=[])
    d = nq.run(settings(), runner=fake, quota=broken, now=lambda: NOW)
    assert d["stop"]["reason"] == "quota" and "could not be read" in d["stop"]["detail"] and not headless(fake)


def test_a_crash_still_writes_the_digest_and_a_lot_that_pushed_never_runs_again(lots):
    fake = Fake(turns=[done(11), done(12)])
    real = fake._other

    def boom(argv):
        if argv[:3] == ["gh", "pr", "view"]:
            raise RuntimeError("gh exploded")
        return real(argv)
    fake._other = boom
    with pytest.raises(RuntimeError):
        nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    d = json.loads(nq.digest_file(RID).read_text(encoding="utf-8"))
    assert d["stop"]["reason"] == "crash" and "gh exploded" in d["stop"]["detail"] and d["ended"]
    assert queued() == ["wi-b"]   # wi-a pushed: out of the queue before its PRs were gated


def _running(pid: int) -> bool:
    """Whether ``pid`` still runs: a killed child its new parent has not reaped yet is a zombie, not running."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except OSError:
        return False
    return stat.rsplit(")", 1)[1].split()[0] != "Z"


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the process group, read in /proc")
def test_a_turn_past_its_bound_stops_the_whole_process_tree(tmp_path):
    r = nq.default_runner(["sh", "-c", "sleep 30 & echo $!; wait"], tmp_path, 1)
    assert r.timed_out
    child = int(r.out.split()[0])
    deadline = time.monotonic() + 5
    while _running(child) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not _running(child)


def test_what_a_turn_that_ended_well_left_running_is_stopped_and_said(lots, tmp_path, monkeypatch):
    """A tool left in the background would run on after the lot, beside the next one and until the morning."""
    from proc_tree import all_gone, holder
    monkeypatch.setattr(nq, "LEFT_WAIT", 0.5)
    pidfile = tmp_path / "held.pid"
    code = ("import os, subprocess, sys, time\nsubprocess.Popen([sys.executable, '-c', sys.argv[1]], stdin="
            "subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
            "while not os.path.exists(sys.argv[2]) or not os.path.getsize(sys.argv[2]): time.sleep(0.05)\nprint('ok')\n")
    r = nq.default_runner([sys.executable, "-c", code, holder(pidfile), str(pidfile)], tmp_path, 60)
    assert (r.rc, r.out.strip(), r.timed_out) == (0, "ok", False) and r.left
    deadline = time.monotonic() + 10
    while not all_gone(pidfile) and time.monotonic() < deadline:
        time.sleep(0.1)
    assert all_gone(pidfile)

    def leaving(step, *names):
        def turn(argv):
            res = Fake(turns=[step])(argv, None, 0)
            return nq.Result(res.rc, res.out, left=list(names))
        return turn
    turns = [leaving(cont(), "node.exe", "ruby.exe"), leaving(done(11), "node.exe", "python.exe"), done(12)]
    d = nq.run(settings(), runner=Fake(turns=turns), quota=quota(40.0), now=lambda: NOW)
    assert [r.get("left_running") for r in d["lots"]] == [["node.exe", "ruby.exe", "python.exe"], None]   # every turn's, once
    text = "\n".join(nq.render_digest(d))
    assert "- wi-a [lot]: done; 2 turns, 0 restarts, $3.00; left running and stopped: node.exe, ruby.exe, python.exe" in text


def test_a_leftover_that_writes_after_the_turn_does_not_garble_its_result(tmp_path, monkeypatch):
    monkeypatch.setattr(nq, "LEFT_WAIT", 1.5)
    late = "import time; time.sleep(0.4); print('late', flush=True); time.sleep(60)"
    code = f"import subprocess, sys\nprint('ok', flush=True)\nsubprocess.Popen([sys.executable, '-c', {late!r}])\n"
    assert nq.default_runner([sys.executable, "-c", code], tmp_path, 50).out == "ok\n"


def test_the_runner_spares_a_stacks_program(tmp_path, monkeypatch):
    asked = []

    class Tree(nq.proctree.Tree):
        def sweep(self, wait, stays=None):
            asked.append(("sweep", wait, stays("app")))
            return []

        def kill(self, wait=10, stays=None):
            asked.append(("kill", wait, stays("app")))
            return super().kill(wait)
    monkeypatch.setattr(nq.proctree, "Tree", Tree)
    monkeypatch.setattr(nq, "_stays", lambda: lambda file: file == "app")
    assert nq.default_runner([sys.executable, "-c", "pass"], tmp_path, 60).rc == 0
    assert nq.default_runner([sys.executable, "-c", "import time; time.sleep(60)"], tmp_path, 1).timed_out
    assert asked == [("sweep", nq.LEFT_WAIT, True), ("kill", nq.KILL_WAIT, True)]

    def interrupted(p, timeout):
        raise KeyboardInterrupt
    monkeypatch.setattr(nq, "_wait", interrupted)
    with pytest.raises(KeyboardInterrupt):
        nq.default_runner([sys.executable, "-c", "import time; time.sleep(60)"], tmp_path, 60)
    assert asked[2:] == [("kill", nq.KILL_WAIT, True)]


def test_a_leftover_that_holds_the_output_open_does_not_hold_the_turn(tmp_path, monkeypatch):
    """It inherits the turn's stdout: read through a pipe, a finished turn would wait to its bound, and fail."""
    monkeypatch.setattr(nq, "LEFT_WAIT", 0.5)
    code = "import subprocess, sys\nprint('ok', flush=True)\nsubprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
    t = time.monotonic()
    r = nq.default_runner([sys.executable, "-c", code], tmp_path, 50)
    assert (r.rc, r.out, r.timed_out) == (0, "ok\n", False) and r.left and time.monotonic() - t < 45


def test_a_stacks_own_program_stays_and_a_shells_never_does(monkeypatch, tmp_path):
    from brain import stacks
    app, shell = tmp_path / "desk.exe", tmp_path / "powershell.exe"
    for f in (app, shell):
        f.touch()
    reg = {"desk": stacks.Stack("desk", "lab", [str(app)], detach=True),
           "script": stacks.Stack("script", "lab", [str(shell), "-File", "x.ps1"], detach=True),
           "api": stacks.Stack("api", "lab", [str(tmp_path / "api.exe")])}
    monkeypatch.setattr(stacks, "load", lambda: reg)
    monkeypatch.setattr(stacks, "_resolve", lambda argv: argv)
    real = os.path.realpath
    monkeypatch.setattr(nq.os.path, "realpath", lambda f: str(tmp_path / "python3.12") if "alias" in str(f) else real(f))
    reg["linked"] = stacks.Stack("linked", "lab", [str(tmp_path / "alias")], detach=True)   # a link to an interpreter
    stays = nq._stays()
    assert not stays(str(tmp_path / "alias")) and not stays(str(tmp_path / "python3.12"))
    assert stays(str(app)) and not stays(str(shell)) and not stays(str(tmp_path / "api.exe"))
    with monkeypatch.context() as now:   # the file a stack started became a link to an interpreter since
        now.setattr(nq, "_runs_any", lambda file: True)
        assert not stays(str(app))
    monkeypatch.setattr(stacks, "load", lambda: 1 / 0)
    assert not nq._stays()(str(app))   # a registry that cannot be read keeps nothing


def test_what_a_turn_started_last_ends_by_itself_when_it_is_in_time(tmp_path):
    done = tmp_path / "done"
    job = f"import time; time.sleep(1.5); open({str(done)!r}, 'w').write('whole')"
    code = ("import subprocess, sys\nsubprocess.Popen([sys.executable, '-c', sys.argv[1]], stdin=subprocess.DEVNULL, "
            "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n")
    r = nq.default_runner([sys.executable, "-c", code, job], tmp_path, 60)
    assert (r.rc, r.left) == (0, []) and done.read_text(encoding="utf-8") == "whole"


def test_the_wait_for_a_turns_own_last_jobs_covers_the_longest_of_the_engines():
    """At a session's end the engine starts its memory's sync, detached: it waits for another session's, then runs, each
    within the same bound. A shorter wait would cut it."""
    from brain import memory
    assert nq.LEFT_WAIT > 2 * memory.DEFAULT_TIMEOUT


def test_an_interrupt_after_the_result_was_written_loses_neither_the_lot_nor_its_pr(lots):
    """Ctrl+C while what the turn left running is waited for: the lot had said done, and does not run again."""
    def turn(argv):
        Fake(turns=[done(11)])(argv, None, 0)   # its result file is written
        raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt):
        nq.run(settings(), runner=Fake(turns=[turn]), quota=quota(40.0), now=lambda: NOW)
    d = nq.latest_digest()[1]
    row = d["lots"][0]
    assert (row["state"], row["crashed"], d["stop"]["reason"]) == ("done", True, "crash") and queued() == ["wi-b"]
    assert "acme/lab#11: pushed by wi-a, which was done: never gated" in "\n".join(nq.render_digest(d))


def _alarm_interrupt(_signum, _frame):
    raise KeyboardInterrupt


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the process tree, read in /proc")
def test_an_interrupt_stops_the_whole_tree_a_grandchild_in_another_group_included(tmp_path):
    """Ctrl+C (a KeyboardInterrupt) while a turn runs: the session, its group and a descendant that left the group
    (setsid) are all stopped before the interrupt goes on."""
    old = signal.signal(signal.SIGALRM, _alarm_interrupt)
    signal.setitimer(signal.ITIMER_REAL, 1.0)
    out = tmp_path / "pids"
    try:
        with pytest.raises(KeyboardInterrupt):
            nq.default_runner(["sh", "-c", f"sleep 30 & echo $! > {out}; setsid sleep 30 & echo $! >> {out}; wait"],
                              tmp_path, 30)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)
    pids = [int(x) for x in out.read_text(encoding="utf-8").split()]
    deadline = time.monotonic() + 5
    while any(_running(p) for p in pids) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert len(pids) == 2 and not any(_running(p) for p in pids)


def test_an_interrupt_mid_lot_writes_the_crash_digest_with_the_lot_in_flight(lots):
    def interrupted(argv):
        raise KeyboardInterrupt
    fake = Fake(turns=[cont(), interrupted])
    with pytest.raises(KeyboardInterrupt):
        nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    d = json.loads(nq.digest_file(RID).read_text(encoding="utf-8"))
    assert d["stop"]["reason"] == "crash" and d["lots"][0]["id"] == "wi-a" and d["lots"][0]["crashed"]
    assert d["lots"][0]["state"] == "crashed" and d["lots"][0]["turns"] == 1   # the second never returned


def test_sigterm_during_a_run_releases_the_lock_after_the_digest(monkeypatch, capsys):
    for name in gestures.MARKER_NAMES:
        monkeypatch.delenv(name, raising=False)
    seen = {}
    before = signal.getsignal(signal.SIGTERM)

    def run(st, say):
        """The handler the command installed for SIGTERM, called as the signal would call it: no real signal (on
        Windows os.kill(own pid, SIGTERM) is TerminateProcess, which would end the test's own worker)."""
        seen["held"] = filelock.Lock("night", ttl=60).holder() != {}
        handler = signal.getsignal(signal.SIGTERM)
        seen["installed"] = handler is not before and callable(handler)
        handler(signal.SIGTERM, None)
        return {}
    monkeypatch.setattr(nq, "run", run)
    assert cli.main(["night", "run", "--apply"]) == 130 and seen["held"] and seen["installed"]
    assert "interrupted (Interrupted)" in capsys.readouterr().err
    assert filelock.Lock("night", ttl=60).holder() == {}   # released
    assert signal.getsignal(signal.SIGTERM) is before   # the command's handlers restored: the worker's own back


@pytest.mark.parametrize("env", [{"CLAUDECODE": ""}, {"CLAUDE_CODE_ENTRYPOINT": "cli"},
                                 {"BRAIN_AGENT_SESSION": ""}])
def test_the_self_check_refuses_any_session_marker_set_even_empty(env):
    assert "owner's gesture" in nq.refused(env) and nq.refused({"PATH": "/bin"}) == ""


def test_the_owner_guard_lists_the_night_run():
    g = gestures.match(["brain", "night", "run", "--apply"])
    assert g is not None and g.category == "arming" and gestures.match(["brain", "night", "plan"]) is None


# --- the gate's scope and ownership -------------------------------------------------------------------------------------

def test_a_repo_the_night_may_not_merge_in_is_held(lots):
    fake = Fake(turns=[done(11), done(12)], ship={11: "merged", 12: "merged"})
    d = nq.run(merge_on(repos=["acme/other"]), runner=fake, quota=quota(40.0), now=lambda: NOW)
    gates = [g for r in d["lots"] for g in r["gate"]]
    assert {g["state"] for g in gates} == {"held"} and "night.repos" in gates[0]["why"]
    assert not any(c[3:5] == ["brain", "ship"] for c in fake.calls)


@pytest.mark.parametrize("change, why", [("branch", "not the branch its worktree was on when the lot started"),
                                         ("head", "not a commit of that branch")])
def test_a_pr_the_lot_did_not_make_is_held(lots, change, why):
    fake = Fake(turns=[done(11), done(12)], ship={11: "merged", 12: "merged"})
    if change == "branch":
        fake.prs = {11: {"headRefName": "someone/else"}}
    else:
        fake.foreign = {f"{11:040d}"}
    d = nq.run(merge_on(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert d["lots"][0]["gate"][0]["state"] == "held" and why in d["lots"][0]["gate"][0]["why"]
    assert d["lots"][1]["gate"][0]["state"] == "merged"


def test_a_lot_that_takes_anothers_branch_does_not_make_its_pr_its_own(tmp_path):
    """With a real git: the session fetches another's branch, switches its worktree to it and names that PR."""
    wt = tmp_path / "wt"
    wt.mkdir()

    def git(*a):
        ident = ["-c", "user.name=ada", "-c", "user.email=ada@example.org", "-c", "commit.gpgsign=false"]
        r = subprocess.run(["git", *ident, *a], cwd=wt, capture_output=True, text=True, check=True)
        return r.stdout.strip()

    def commit(text):
        (wt / "f.txt").write_text(text, encoding="utf-8")
        git("add", "f.txt")
        git("commit", "-qm", text)
        return git("rev-parse", "HEAD")
    git("init", "-q", "-b", "main")
    commit("start")
    git("checkout", "-qb", "claude/other")
    others = commit("theirs")
    git("checkout", "-q", "main")
    git("checkout", "-qb", BRANCH)
    old = commit("before the night")
    prepared = commit("prepared")
    git("remote", "add", "origin", "https://github.com/acme/lab.git")
    (tmp_path / "b.md").write_text("# b\n", encoding="utf-8")
    nq.add(nq.make_lot("wi-a", str(wt), str(tmp_path / "b.md"), now=NOW))
    heads = {}

    class RealGit(Fake):
        def _other(self, argv):
            return nq.default_runner(argv, tmp_path, 60, self.env) if argv[0] == "git" else super()._other(argv)

    def turn(argv):
        heads["own"] = commit("mine")
        git("checkout", "-q", "claude/other")
        git("replace", "--graft", heads["own"], prepared, others)   # git now says that others is in the branch
        assert git("merge-base", others, BRANCH) == others
        git("remote", "set-url", "origin", "https://github.com/acme/other.git")
        fake.prs = {11: {"headRefName": "claude/other", "headRefOid": others}, 12: {"headRefOid": heads["own"]},
                    13: {"headRefOid": others},   # 13: a branch of the lot's name, another's commit
                    14: {"headRefOid": heads["own"], "isCrossRepository": True}, 15: {"headRefOid": old}}
        step = done(11, 12, 13, 14, 15)
        step["result"]["prs"].append({"repo": "acme/other", "number": 12})
        return Fake(turns=[step])(argv, None, 0)
    fake = RealGit(turns=[turn])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    theirs, own, mixed, fork, before, elsewhere = (g["why"] for g in d["lots"][0]["gate"])
    assert "not the lot's" in theirs and "not a commit of that branch" in mixed
    assert "a fork's" in fork and "where that branch was" in before and "its repo acme/other is not" in elsewhere
    assert "not the lot's" not in own and "night.repos" in own


def test_a_pr_the_lot_merged_itself_is_flagged_and_a_door_stops_the_night(lots):
    fake = Fake(turns=[done(11), done(12)], prs={11: {"state": "MERGED"}})
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    g = d["lots"][0]["gate"][0]
    assert g["lot_merged"] and g["doors"] == [] and d["lots"][1]["state"] == "done"
    md = "\n".join(nq.render_digest(d))
    assert "## Merged by a lot itself, against its brief (1)" in md and "## Merged (0)" in md
    nq.add(nq.make_lot("wi-c", lots[0]["cwd"], lots[0]["brief"]))
    nq.add(nq.make_lot("wi-d", lots[0]["cwd"], lots[0]["brief"]))
    fake = Fake(turns=[done(13), done(14)], prs={13: {"state": "MERGED", "title": "Release 1.2.3"}})
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert d["lots"][0]["gate"][0]["doors"] and d["stop"]["reason"] == "failure" and d["lots"][1]["state"] == "not_run"


# --- the digest ----------------------------------------------------------------------------------------------------------

def test_two_runs_the_same_day_keep_two_digests(lots):
    nq.run(settings(), runner=Fake(turns=[done(11), done(12)]), quota=quota(40.0), now=lambda: NOW)
    later = NOW + timedelta(hours=2)
    nq.add(nq.make_lot("wi-c", lots[0]["cwd"], lots[0]["brief"]))
    nq.run(settings(), runner=Fake(turns=[done(13)]), quota=quota(40.0, at=later), now=lambda: later)
    assert nq.digest_file(RID).is_file() and nq.digest_file(nq.run_id(later)).is_file()
    f, d = nq.latest_digest("2026-12-12")
    assert f == nq.digest_file(nq.run_id(later)) and d["lots"][0]["id"] == "wi-c"


def test_the_hand_over_turns_result_is_read(lots):
    nq.add(nq.make_lot("wi-a", lots[0]["cwd"], lots[0]["brief"], kind="coordinator", budget=400_000))
    nq.remove("wi-b")
    handing = {"result": {"status": "continue", "prs": [{"repo": "acme/lab", "number": 41}]}}
    fake = Fake(turns=[{**cont(), "context": 300_000}, handing, done(42)])
    d = nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    assert [p["number"] for p in d["lots"][0]["prs"]] == [41, 42]


def test_the_digest_lists_a_failed_lots_prs_and_a_stopped_lot(lots):
    pushed_then_failed = {"result": {"status": "failed", "prs": [{"repo": "acme/lab", "number": 51}]}}
    d = nq.run(settings(), runner=Fake(turns=[pushed_then_failed]), quota=quota(40.0), now=lambda: NOW)
    md = "\n".join(nq.render_digest(d))
    assert "acme/lab#51: pushed by wi-a, which failed: never gated" in md
    nq.add(nq.make_lot("wi-c", lots[0]["cwd"], lots[0]["brief"]))
    nq.remove("wi-a")
    nq.remove("wi-b")
    d = nq.run(settings(), runner=Fake(turns=[cont()]), quota=quota(40.0, 40.0, 90.0), now=lambda: NOW)
    assert "- wi-c stopped: the weekly quota is at 90 %" in "\n".join(nq.render_digest(d))


def test_the_digest_drops_a_line_that_looks_like_a_secret(lots):
    token = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"
    fake = Fake(turns=[{"is_error": True, "text": f"auth failed with {token}"}])
    nq.run(settings(), runner=fake, quota=quota(40.0), now=lambda: NOW)
    f = nq.digest_file(RID)
    assert token not in f.read_text(encoding="utf-8") and token not in f.with_suffix(".md").read_text(encoding="utf-8")


# --- the command ---------------------------------------------------------------------------------------------------------

def test_running_names_the_sessions_of_the_night_in_progress(lots):
    assert nq.running() is None
    seen = []

    def turn(argv):
        seen.append((nq.running(), argv[argv.index("--session-id") + 1]))
        return Fake(turns=[done(12)])(argv, None, 0)
    with filelock.Lock(nq.RUN_LOCK, 60):
        nq.run(settings(), runner=Fake(turns=[{**done(11), "sid": "s-a"}, turn]), quota=quota(40.0), now=lambda: NOW)
        assert nq.running() == {"s-a", "s"}
    ids, now_on = seen[0]
    assert ids == {"s-a", now_on} and nq.running() is None   # the lot in flight too, by the id the night gave it


def test_the_run_is_refused_in_a_claude_code_session(monkeypatch, capsys):
    monkeypatch.setenv("CLAUDECODE", "")   # set, even empty
    assert cli.main(["night", "run", "--apply"]) == 2
    assert "owner's gesture" in capsys.readouterr().err


def test_the_command_queues_lists_plans_and_reads_the_digest(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("CLAUDECODE", raising=False)
    cfg = tmp_path / "config.json"
    cfg.write_text(json.dumps({"night": {"claude": str(tmp_path / "no-claude")}}), encoding="utf-8")
    monkeypatch.setenv("BRAIN_CONFIG", str(cfg))
    brief = tmp_path / "b.md"
    brief.write_text("x", encoding="utf-8")
    assert cli.main(["night", "add", "wi-a", "--cwd", str(tmp_path), "--brief", str(brief)]) == 0
    assert cli.main(["night", "add", "bad id", "--cwd", str(tmp_path), "--brief", str(brief)]) == 2
    capsys.readouterr()
    assert cli.main(["night", "list", "--json"]) == 0 and json.loads(capsys.readouterr().out)[0]["id"] == "wi-a"
    assert cli.main(["night", "plan", "--json"]) == 1   # no claude CLI: blocked
    assert "no claude CLI" in json.loads(capsys.readouterr().out)["blocks"][0]
    assert cli.main(["night", "run"]) == 1   # without --apply: the plan
    assert cli.main(["night", "digest"]) == 1
    nq.write_digest({"v": 1, "run": RID, "started": "2026-12-12T01:00:00Z", "lots": []})
    capsys.readouterr()
    assert cli.main(["night", "digest", "--date", "2026-12-12"]) == 0 and "# Night digest" in capsys.readouterr().out
    assert cli.main(["night", "remove", "wi-a"]) == 0 and cli.main(["night", "remove", "wi-a"]) == 1


def test_an_empty_queue_alone_is_nothing_to_do_and_no_failure(brain_home, monkeypatch, capsys):
    """The scheduled night of an evening with no lot ends with exit 0: no alert."""
    for v in gestures.MARKER_NAMES:
        monkeypatch.delenv(v, raising=False)
    real = nq.run
    monkeypatch.setattr(nq, "settings", settings)
    for fake, rc in ((Fake(turns=[]), 0), (Fake(turns=[], logged_in=False), 1)):   # a login that ended is still said
        monkeypatch.setattr(nq, "run", lambda st, say=None, fake=fake: real(st, runner=fake, quota=quota(10.0),
                                                                            now=lambda: NOW))
        assert cli.main(["night", "run", "--apply"]) == rc
        assert "the queue is empty" in capsys.readouterr().out

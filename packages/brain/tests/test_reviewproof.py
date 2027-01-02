"""The signed review (brain.reviewproof, wi-brain-review-stamp-proof): config.json merge.review_proof "signed", the
line brain review stamp --pr writes on the seat stream and the merge gate of another machine reads. Two or three
invented machines of Ada's (alpha, beta, gamma), each its own BRAIN_HOME and keystore, over one local bare remote."""

import contextlib
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from brain import cli, config, keystore, mergeready, msg, msgseal, review, reviewproof, stream, vault

FAKE = Path(__file__).parent / "fixtures" / "fake_age.py"
SLUG, NOTE = "acme/eng", "- high correctness fixed: a private aside\n- low docs fixed: another\n"
POSTED = {"state": "success", "description": "reviewed: 2 finding(s), 2 fixed, 0 contested, 0 open",
          "created_at": "2026-12-22T10:00:00Z", "creator": "acme"}


def run_git(repo, *args):
    return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True, timeout=60).stdout


class Fleet:
    def __init__(self, tmp_path, monkeypatch, repo, head):
        self.tmp, self.mp, self.keystores, self.repo, self.head = tmp_path, monkeypatch, {}, repo, head
        self.remote, self.root = tmp_path / "remote.git", tmp_path / "brain"
        subprocess.run(["git", "init", "--bare", "--quiet", str(self.remote)], check=True)
        self.root.mkdir()
        self.note = tmp_path / "review.md"
        self.note.write_text(NOTE, encoding="utf-8")
        self.config = {"v": 1, "identity": {"owner": "Ada"}, "merge": {"review_proof": "signed"},
                       "coordination": {"stream": {"remote": str(self.remote), "keys": {}}}}
        self.save()
        monkeypatch.setenv("BRAIN_CONFIG", str(self.root / "config.json"))
        monkeypatch.setenv("BRAIN_ROOT", str(self.root))
        monkeypatch.setenv("BRAIN_KEYSTORE", "memory")
        fake = vault.Age([sys.executable, str(FAKE)], [sys.executable, str(FAKE), "keygen"])
        monkeypatch.setattr(msgseal, "_age", lambda: fake)
        monkeypatch.setattr(review, "pr_head", lambda r, n: head)
        self.posted, self.read, self.statuses = [], [], [POSTED]
        monkeypatch.setattr(review, "post_status", lambda *a: self.posted.append(a[:2]))
        monkeypatch.setattr(review, "review_statuses", lambda *a: self.read.append(a[:2]) or self.statuses)

    def save(self):
        (self.root / "config.json").write_text(json.dumps(self.config), encoding="utf-8")

    def cfg(self):
        return config.load()

    @contextlib.contextmanager
    def on(self, name):
        home = self.tmp / f"home-{name}"
        home.mkdir(exist_ok=True)
        self.mp.setenv("BRAIN_HOME", str(home))
        self.mp.setenv("BRAIN_MACHINE", name)
        keystore.Memory.data = self.keystores.setdefault(name, {})
        try:
            yield home
        finally:
            keystore.Memory.data = {}

    def key(self, *names):
        for name in names:
            with self.on(name):
                facts = msg.key_init(name)
            self.config["coordination"]["stream"]["keys"][name] = {"age": facts["public"], "sign": facts["sign"]}
        self.save()

    def stamp(self, name, *args):
        with self.on(name):
            return cli.main(["review", "stamp", "HEAD", "--pr", "7", "--repo", str(self.repo),
                             *(args or ("--note", str(self.note)))])

    def lines(self, name):
        with self.on(name):
            return [r for _, _, r in stream.records(stream.open_store(self.root, self.config), "review").lines]

    def write(self, name, rec, signer="", namespace=reviewproof.NAMESPACE, kind="review"):
        """A line put on ``name``'s branch by hand, signed with ``signer``'s key ('': not signed), and pushed."""
        if signer:
            with self.on(signer):
                rec = {**rec, "sig": msg.sign(rec, name, namespace)}
        with self.on(name):
            st = stream.open_store(self.root, self.config)
            stream.append(st, kind, "stamp", rec)
            assert stream.push(st).pushed

    def gate(self, name, head="", **kw):
        """(the review check's answer, its text) of the merge gate on ``name``."""
        with self.on(name):
            g = mergeready.Gate(pr="7", slug=SLUG, head=head or self.head)
            mergeready._review(g, kw.get("repo"), kw.get("base", ""), kw.get("exempt", ""), self.cfg())
        (c,) = g.checks
        return c["ok"], c["detail"]


@pytest.fixture
def fleet(tmp_path, monkeypatch, brain_home, make_repo):
    repo = make_repo("eng", {"a.txt": "a\n"})
    head = make_repo.commit(repo, {"a.txt": "a, changed\n"})
    run_git(repo, "remote", "add", "origin", "https://github.com/acme/eng.git")
    f = Fleet(tmp_path, monkeypatch, repo, head)
    f.key("alpha", "beta")
    return f


def line(fleet, machine="alpha", at=None, **more):
    at = at or datetime.now(timezone.utc)
    when = at if isinstance(at, str) else at.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    return {"v": 1, "kind": "review", "at": when, "machine": machine,
            "repo": SLUG, "head": fleet.head, "pr": "7", "findings": 2, "fixed": 2, "contested": 0,
            "note": reviewproof.note_digest(NOTE), **more}


# --- what the command writes ---

def test_a_review_stamped_on_one_machine_is_signed_and_read_by_the_gate_of_another(fleet, capsys):
    assert fleet.stamp("alpha") == 0
    (rec,) = fleet.lines("alpha")
    assert tuple(rec) == reviewproof.FIELDS and reviewproof.well_formed(rec)
    assert (rec["machine"], rec["repo"], rec["head"], rec["pr"]) == ("alpha", SLUG, fleet.head, "7")
    assert (rec["findings"], rec["fixed"], rec["contested"], rec["note"]) == (2, 2, 0, reviewproof.note_digest(NOTE))
    assert "private aside" not in json.dumps(rec)   # the digest, never the note
    assert fleet.posted == [(SLUG, fleet.head)]     # the status stays, for a person to read
    assert "signed by alpha and sent" in capsys.readouterr().out
    ok, why = fleet.gate("beta")
    assert ok and why == f"reviewed: 2 finding(s), 2 fixed (signed by alpha, note {rec['note'][:12]})"
    assert fleet.read == []


def test_a_signed_review_needs_its_note_and_nothing_is_written_without_it(fleet, capsys):
    assert fleet.stamp("alpha", "--findings", "0", "--fixed", "0") != 0
    assert "--note FILE" in capsys.readouterr().err
    empty = fleet.tmp / "empty.md"
    empty.write_text(" \n", encoding="utf-8")
    assert fleet.stamp("alpha", "--findings", "0", "--fixed", "0", "--note", str(empty)) != 0
    with fleet.on("alpha"):
        assert review.check(fleet.head) is None
    assert fleet.posted == [] and fleet.lines("alpha") == []


def test_a_machine_with_no_declared_key_or_no_stream_says_its_review_did_not_leave(fleet, capsys):
    assert fleet.stamp("gamma") == 1
    assert "declares no key for gamma" in capsys.readouterr().err
    with fleet.on("gamma"):
        assert review.check(fleet.head)["open"] == 0   # the local stamp stays
    assert fleet.gate("gamma")[0] and not fleet.gate("beta")[0]
    fleet.config["coordination"]["stream"]["sync"] = "off"
    fleet.save()
    assert fleet.stamp("alpha") == 1 and "does not sync" in capsys.readouterr().err


def test_a_key_that_is_not_the_declared_one_signs_nothing_that_leaves(fleet, capsys):
    keys = fleet.config["coordination"]["stream"]["keys"]
    keys["alpha"] = {**keys["alpha"], "sign": keys["beta"]["sign"]}
    fleet.save()
    assert fleet.stamp("alpha") == 1
    assert "is not this machine's" in capsys.readouterr().err and fleet.lines("alpha") == []


def test_login_the_default_reads_the_status_and_writes_no_line(fleet):
    for merge in ({}, {"review_proof": "login"}):
        fleet.config["merge"] = merge
        fleet.save()
        assert fleet.stamp("alpha", "--findings", "0", "--fixed", "0") == 0 and fleet.lines("alpha") == []
        ok, why = fleet.gate("beta")
        assert ok and "brain/review status by acme" in why


# --- what the gate believes ---

def test_the_status_alone_is_no_review_when_the_proof_is_signed(fleet):
    ok, why = fleet.gate("beta")
    assert not ok and "no signed review names this head" in why and fleet.read == []


@pytest.mark.parametrize("value", ["sealed", "", None, True, 1])
def test_a_value_this_engine_does_not_know_is_never_the_weaker_one(fleet, value):
    fleet.config["merge"] = {"review_proof": value}
    fleet.save()
    assert not fleet.gate("beta")[0] and fleet.read == []


def test_a_config_that_cannot_be_read_is_not_the_weaker_one(fleet):
    (fleet.root / "config.json").write_text("{", encoding="utf-8")
    assert reviewproof.signed(fleet.cfg()) and not reviewproof.signed(None)


def test_a_line_counts_only_with_the_signature_of_its_branchs_machine(fleet):
    fleet.write("alpha", line(fleet))   # unsigned
    ok, why = fleet.gate("beta")
    assert not ok and "alpha's line counts for nothing: it carries no signature" in why
    fleet.write("alpha", line(fleet), signer="beta")   # another machine's key
    assert not fleet.gate("beta")[0]
    fleet.write("alpha", line(fleet), signer="alpha", namespace=msg.SIG_NAMESPACE)   # a message's signature
    ok, why = fleet.gate("beta")
    assert not ok and "does not verify" in why
    with fleet.on("alpha"):
        sig = msg.sign(line(fleet, findings=2, fixed=0), "alpha", reviewproof.NAMESPACE)
    fleet.write("alpha", {**line(fleet), "sig": sig})   # a count changed after it was signed
    assert not fleet.gate("beta")[0]
    fleet.write("alpha", line(fleet), signer="alpha")
    assert fleet.gate("beta")[0]


def test_a_machine_no_key_is_declared_for_signs_no_review(fleet):
    fleet.key("gamma")
    fleet.write("gamma", line(fleet, "gamma"), signer="gamma")
    assert fleet.gate("beta")[0]
    del fleet.config["coordination"]["stream"]["keys"]["gamma"]   # a machine that left
    fleet.save()
    ok, why = fleet.gate("beta")
    assert not ok and "no signing key declared for gamma" in why


def test_a_line_that_names_another_machine_than_its_branch_is_not_read(fleet):
    fleet.write("beta", line(fleet, "alpha"), signer="beta")   # its own key, in alpha's name
    fleet.key("gamma")
    assert not fleet.gate("gamma")[0]


@pytest.mark.parametrize("more", [{"head": "0" * 40}, {"repo": "acme/other"}])
def test_a_review_of_another_head_or_repo_says_nothing_of_this_one(fleet, more):
    fleet.write("alpha", line(fleet, **more), signer="alpha")
    assert not fleet.gate("beta")[0]


@pytest.mark.parametrize("more", [{"findings": True}, {"findings": "2"}, {"fixed": 3}, {"contested": -1}, {"note": ""},
                                  {"note": "x" * 64}, {"at": "yesterday"}, {"pr": 7}, {"kind": "allow"},
                                  {"fixed": None}])
def test_a_malformed_line_counts_for_nothing_and_stops_no_other(fleet, more):
    fleet.write("alpha", line(fleet, **more), signer="alpha")
    ok, why = fleet.gate("beta")
    assert not ok and "malformed" in why
    fleet.write("alpha", line(fleet), signer="alpha")
    assert fleet.gate("beta")[0]


def test_a_line_of_a_later_version_counts_for_nothing_and_an_unknown_key_changes_nothing(fleet):
    fleet.write("alpha", line(fleet, v=2), signer="alpha")
    assert not fleet.gate("beta")[0]
    fleet.write("alpha", line(fleet, lens="security"), signer="alpha")
    assert fleet.gate("beta")[0]


def test_the_newest_review_decides_and_a_finding_left_open_blocks(fleet):
    now = datetime.now(timezone.utc)
    fleet.write("alpha", line(fleet, at=now - timedelta(minutes=2)), signer="alpha")
    fleet.write("beta", line(fleet, "beta", at=now - timedelta(minutes=1), fixed=1), signer="beta")
    fleet.key("gamma")
    assert fleet.gate("gamma") == (False, "1 finding(s) left open")
    fleet.write("alpha", line(fleet, at=now - timedelta(minutes=1)), signer="alpha")   # the same instant
    assert fleet.gate("gamma") == (False, "1 finding(s) left open")
    fleet.write("alpha", line(fleet, at=now), signer="alpha")
    assert fleet.gate("gamma")[0]


def test_a_line_dated_ahead_of_the_clock_hides_no_other(fleet):
    now = datetime.now(timezone.utc)
    fleet.write("alpha", line(fleet, at=now + timedelta(hours=2)), signer="alpha")
    ok, why = fleet.gate("beta")
    assert not ok and "ahead of this machine's clock" in why
    fleet.write("alpha", line(fleet, at=now, fixed=0), signer="alpha")
    assert fleet.gate("beta") == (False, "2 finding(s) left open")


def test_a_stream_that_cannot_be_read_blocks_even_after_an_earlier_reading(fleet, monkeypatch):
    fleet.write("alpha", line(fleet), signer="alpha")
    assert fleet.gate("beta")[0]
    fleet.remote.rename(fleet.tmp / "away.git")
    ok, why = fleet.gate("beta")
    assert not ok and "the signed reviews could not be read" in why
    fleet.config["coordination"]["stream"]["sync"] = "off"
    fleet.save()
    assert "does not sync" in fleet.gate("beta")[1]


def test_this_machines_own_stamp_and_an_exempt_pr_read_no_stream(fleet, monkeypatch):
    monkeypatch.setattr(stream, "fetch", lambda *a, **k: pytest.fail("the stream was fetched"))
    assert fleet.gate("beta", exempt="n/a: records only") == (True, "n/a: records only")
    with fleet.on("beta"):
        review.stamp(fleet.head, 1, 0)
    assert fleet.gate("beta") == (False, "1 finding(s) left open")


def test_a_catch_up_merge_carries_the_signed_review_of_its_first_parent(fleet, make_repo, monkeypatch):
    base = run_git(fleet.repo, "rev-parse", "HEAD~1").strip()
    branch = run_git(fleet.repo, "branch", "--show-current").strip()
    run_git(fleet.repo, "switch", "-q", "-c", "other", base)
    tip = make_repo.commit(fleet.repo, {"b.txt": "b\n"})
    run_git(fleet.repo, "switch", "-q", branch)
    run_git(fleet.repo, "merge", "-q", "--no-edit", "other")
    merged = run_git(fleet.repo, "rev-parse", "HEAD").strip()
    assert not fleet.gate("beta", merged, repo=fleet.repo, base=tip)[0]
    fleet.write("alpha", line(fleet), signer="alpha")
    seen, real = [], stream.fetch
    monkeypatch.setattr(stream, "fetch", lambda *a, **k: seen.append(1) or real(*a, **k))
    ok, why = fleet.gate("beta", merged, repo=fleet.repo, base=tip)
    assert ok and f"carried from {fleet.head[:8]}" in why and seen == [1]   # one fetch for the two heads
    with fleet.on("beta"):
        review.stamp(fleet.head, 0, 0)
    fleet.remote.rename(fleet.tmp / "away.git")   # the head's own review cannot be read: nothing is carried past it
    assert not fleet.gate("beta", merged, repo=fleet.repo, base=tip)[0]


def test_review_proof_is_a_key_of_the_schema(fleet, capsys):
    for value, code in (("signed", 0), ("login", 0), ("none", 1)):
        fleet.config["merge"] = {"review_proof": value}
        fleet.save()
        assert cli.main(["config", "--check"]) == code, capsys.readouterr()

"""The state files of ``$BRAIN_HOME`` as a released engine left them (wi-brain-state-formats-fixtures):
tests/fixtures/state/<format>/v<N>/<tag>.json, frozen by installer/freeze_state.py with that tag's own writers, never
edited. Every file brain.migrations registers has one for each version it had; this checkout reads each through its
owner's reader without moving or changing it, then writes over it and loses nothing. Two kinds have no tag: the
hand-written ``usage/v1/older.json`` (no released engine wrote that version, which the reader still takes), and
``unreleased.json``, what the checkout that adds a format writes, until the first release that has it freezes its own
in its place."""

import json
import re
import shutil
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from brain import (
    alerts,
    blob,
    claims,
    cockpit,
    handoverclaim,
    machine,
    memory,
    migrations,
    net,
    nightqueue,
    outbox,
    paths,
    pushback,
    schedule,
    sessionarchive,
    ship,
    spool,
    stateio,
    usage,
    vault,
)

STATE = Path(__file__).parent / "fixtures" / "state"
FROZEN = sorted(STATE.glob("*/v*/*.json"))
REGISTERED = [f for f in migrations.FORMATS if not f.repo]
SHA, KEY_A, KEY_B = "0123456789abcdef" * 4, "aaaa1111bbbb2222", "cccc3333dddd4444"   # invented, gitleaks:allow
SEALED = "sessions/sessions-20260105T090000Z.tar.gz.age"


def ids(p: Path) -> str:
    return "/".join(p.relative_to(STATE).parts)


def _drills() -> tuple:
    st = vault.load_state()
    return (vault.drilled_at(st, "recovery", KEY_B), vault.proven_canary(st, "host-a", KEY_A)["opened_by"],
            st["seals"]["memory"]["recipients"])


# format: (what its owner's reader says of the frozen file, the fact it must find)
READ = {
    "schedules": (lambda: schedule.installed()["brain-alerts"]["system"], "cron"),
    "alerts": (lambda: alerts.state_load()["demo"]["open"]["task:demo:backup"]["message"], "backup failed (exit 1)"),
    "vault": (_drills, ("2026-01-05T09:00:00Z", "device", ["host-a", "recovery"])),
    "vault-device": (lambda: (vault.device()["name"], vault.device()["keystore"]), ("host-a", "file")),
    "usage": (lambda: usage.load()["ada-brain/one.jsonl"]["cost"], 1.25),
    "cockpit": (lambda: (cockpit.load_state()["scope"], cockpit.load_state()["settings"]["tz"]), ("demo", "utc")),
    "memory-sync": (lambda: memory.load_state()["base"], {"user_ada.md": SHA}),
    "machine": (lambda: (machine.identity({})["state"], machine.identity({})["since"]), ("ok", "2026-01-05T09:00:00Z")),
    "spool": (lambda: spool.load_index()[1]["files"][SEALED]["recipients"], [KEY_A, KEY_B]),
    "blob": (lambda: blob.load_index()[1]["objects"][f"videos/{SHA}"]["sent"], "2026-01-05T10:00:00Z"),
    "session-archive": (lambda: sessionarchive.load_index()[1]["sessions"]["sr-2026-01-05-one"]["files"]["one.jsonl"]
                        ["sealed"], SEALED),
    "net": (lambda: "ntfy unavailable" in net.blocked("ntfy"), True),
    "outbox": (lambda: outbox.pending()["demo-1"]["payload"]["message"], "the first page is written"),
    "ship": (lambda: (ship.entries("ada/brain")[0]["pr"], ship.red()["ada/brain@main"]["culprit"]), (7, 6)),
    "claims": (lambda: next(iter(claims.held().values()))["item"], "wi-first"),
    "night": (lambda: nightqueue.lots_of(nightqueue.load_queue(aside=False))[0]["id"], "wi-first"),
    "successions": (lambda: handoverclaim.rows()["2026-01-05-first.md"]["claim"]["machine"], "host-a"),
    "pushback": (lambda: pushback.current({}, date(2026, 1, 6)).state, "snoozed"),
}


def _spool_again() -> None:
    st, data = spool.load_index(write=True)
    spool._save(st, data)


def _archive_again() -> None:
    st, data = sessionarchive.load_index(write=True)
    stateio.save(st, data, indent=1)


def _claim() -> None:
    remote = SimpleNamespace(key=lambda: SHA[:16], repo=Path("/srv/ada/brain"), remote="origin")
    claims._note_held(remote, [claims.Claim("demo", "wi-second", "host-a/claude/ada")])


def _successions_again() -> None:
    with handoverclaim._locked() as st:
        stateio.save(st)


def _pushback_again() -> None:   # the record alone: the switch itself is the owner's
    st = stateio.load(pushback.state_file(), known=pushback.V, check=pushback._shape)
    stateio.save(st)


# format: its owner's writer, run over the frozen file (machine.json is written once, at first sight)
WRITE = {
    "schedules": lambda: schedule._record(schedule.installed()),
    "alerts": lambda: alerts._state_save(alerts.state_load()),
    "vault": lambda: vault.save_state(vault.load_state(write=True)),
    "vault-device": lambda: vault.save_device(vault.device()),
    "usage": lambda: usage.save(usage.load()),
    "cockpit": lambda: cockpit.save_state(cockpit.load_state()),
    "memory-sync": lambda: memory.save_state(memory.load_state(write=True)),
    "spool": _spool_again, "blob": lambda: blob._record(lambda data: None), "session-archive": _archive_again,
    "net": lambda: net.failed("telegram", "timed out"),
    "outbox": lambda: outbox.put("notify", "demo-2", {"project": "demo", "level": "info", "message": "a second one"}),
    "ship": lambda: ship.enqueue("ada/brain", 8, "/srv/ada/brain"),
    "claims": _claim,
    "night": lambda: nightqueue.add({"id": "wi-second", "kind": "lot"}),
    "successions": _successions_again, "pushback": _pushback_again,
}


@pytest.fixture
def placed(monkeypatch):
    """``placed(path)``: the frozen file copied where its owner keeps it, on the invented machine that wrote it."""
    monkeypatch.setenv("BRAIN_MACHINE", "host-a")
    monkeypatch.setattr(machine, "anchor", lambda: (SHA, "an invented install id"))
    monkeypatch.setattr(net, "_clock", lambda: 1767603601.0)   # a second after the failure on record

    def place(path: Path) -> Path:
        dst = paths.brain_home() / migrations.BY_ID[path.parent.parent.name].path
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dst)
        return dst
    return place


def _kept(old, new) -> bool:
    """Whether everything ``old`` holds is in ``new``: a key added, or a row added to a list, loses nothing."""
    if isinstance(old, dict):
        return isinstance(new, dict) and all(k in new and _kept(v, new[k]) for k, v in old.items())
    if isinstance(old, list):
        return isinstance(new, list) and len(new) >= len(old) and all(_kept(a, b) for a, b in zip(old, new, strict=False))
    return old == new


def test_every_registered_state_file_has_a_fixture_of_each_version():
    have = {(p.parent.parent.name, int(p.parent.name[1:])) for p in FROZEN}
    assert have == {(f.id, v) for f in REGISTERED for v in range(1, f.known() + 1)}
    assert set(READ) == {f.id for f in REGISTERED} == set(WRITE) | {"machine"}
    unreleased = [p for p in FROZEN if p.stem == "unreleased"]
    assert [ids(p) for p in unreleased if len(list(p.parent.iterdir())) > 1] == []   # a release froze its own: drop it
    by_hand = [ids(p) for p in FROZEN if p not in unreleased and not re.fullmatch(r"v\d+\.\d+\.\d+", p.stem)]
    assert by_hand == ["usage/v1/older.json"]


@pytest.mark.parametrize("path", FROZEN, ids=ids)
def test_this_engine_reads_it_and_leaves_it_as_it_was(path, placed):
    f = placed(path)
    read, fact = READ[path.parent.parent.name]
    assert read() == fact
    assert f.read_bytes() == path.read_bytes()
    assert [p.name for p in f.parent.iterdir() if p.is_file()] == [f.name]   # nothing set aside, no backup


@pytest.mark.parametrize("path", [p for p in FROZEN if p.parent.parent.name in WRITE], ids=ids)
def test_a_write_over_it_loses_nothing(path, placed):
    fid, f = path.parent.parent.name, placed(path)
    WRITE[fid]()
    old, new = json.loads(path.read_text(encoding="utf-8")), json.loads(f.read_text(encoding="utf-8"))
    assert f.with_name(f.name + stateio.BACKUP).read_bytes() == path.read_bytes()   # it did write
    assert new.pop("v", 1) == migrations.BY_ID[fid].known()
    old.pop("v", None)
    assert _kept(old, new)


@pytest.mark.parametrize("fid", sorted(WRITE))
def test_a_version_above_this_engines_is_never_overwritten(fid, placed):
    path = max((p for p in FROZEN if p.parent.parent.name == fid), key=lambda p: p.stem == "v0.13.0")   # else its first
    f = placed(path)
    newer = json.dumps({**json.loads(f.read_text(encoding="utf-8")), "v": migrations.BY_ID[fid].known() + 1})
    f.write_text(newer, encoding="utf-8")
    try:
        WRITE[fid]()
    except Exception as exc:   # each owner's own refusal
        assert "newer" in str(exc)
    assert f.read_text(encoding="utf-8") == newer

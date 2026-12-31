"""The state files' fixtures (wi-brain-state-formats-fixtures): each file of ``$BRAIN_HOME`` that brain.migrations
registers, as a released engine's own writer leaves it, frozen in the engine's tests.

    <the tag's venv>/python packages/brain/installer/freeze_state.py TAG [--out DIR] [--force]

Run by the Python the released engine is installed in (a ``freeze_store.py TAG --work DIR --keep`` leaves one in
``DIR/venv``), never by this checkout's: an engine that is not TAG's is refused. In an empty ``$BRAIN_HOME`` of its own,
as an invented owner (Ada) on an invented machine (``host-a``), each writer of :data:`WRITERS` calls the function that
writes the file in that engine, with rows of the shape its commands make; no command runs, no task is installed,
no key is made and nothing leaves the machine. A writer the engine does not have is skipped, and said.

The file goes to ``tests/fixtures/state/<format>/v<N>/<TAG>.json``, N the ``v`` it states (1 without one), byte for byte;
one already there is kept unless ``--force``. ``tests/test_state_frozen.py`` reads each one with this checkout. A file
that names this machine, its user or the work folder is refused, and nothing is frozen: the engine is public.

Exit code 0 when frozen, 1 when a file is refused, 2 when the engine is not TAG's.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import socket
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "state"
AT, LATER = "2026-01-05T09:00:00Z", "2026-01-05T10:00:00Z"
HOST, REPO = "host-a", "/srv/ada/brain"
SESSION = "11111111-2222-4333-8444-555555555555"
APP_ID = "local_11111111-2222-4333-8444-666666666666"
SHA, KEY_A, KEY_B = "0123456789abcdef" * 4, "aaaa1111bbbb2222", "cccc3333dddd4444"   # invented, gitleaks:allow
SEALED = "sessions/sessions-20260105T090000Z.tar.gz.age"


def schedules() -> None:
    from brain import schedule
    schedule._record({"brain-alerts": {"system": "cron", "installed": AT, "hash": SHA[:16]}})


def alerts() -> None:
    from brain import alerts as m
    m._state_save({"demo": {"open": {"task:demo:backup": {
        "level": "error", "since": AT, "message": "backup failed (exit 1)", "source": "tasks", "subject": "backup",
        "sent": "sent"}}, "last_pass": LATER}, "_pass": {"at": LATER, "host": HOST, "unset": []}})


def vault() -> None:
    from brain import vault as m
    m.save_state({"canary": {"host-a": {"fingerprint": KEY_A, "sealed_at": AT, "opened_at": AT,
                                        "opened_by": "device", "digest": SHA}},
                  "drill": {"recovery": {"at": AT, "fingerprint": KEY_B}},
                  "seals": {"memory": {"at": AT, "file": "memory.age", "recipients": ["host-a", "recovery"]}}})


def vault_device() -> None:
    from brain import vault as m
    m.save_device({"name": HOST, "adapter": "age", "keystore": "file", "created": AT, "public": "age1example"})


def usage() -> None:
    from brain import usage as m
    m.save({"ada-brain/one.jsonl": {
        "v": m.SCAN_V, "sig": [10, 1], "session_id": SESSION, "transcript": "ada-brain/one.jsonl",
        "title": "wi-first: the first page", "folder": REPO, "branch": "main", "start": AT, "end": LATER,
        "active_s": 1200, "model": "model-a", "items": ["wi-first"], "kind": "lot", "cost": 1.25, "main_cost": 1.0,
        "tokens": {"input": 100, "output": 50, "cache_read": 1000, "cache_write": 200},
        "days": {"2026-01-05": 1.25}, "by_model": {"model-a": 1.25}, "tools": {"Read": [3, 0.5]}}})


def cockpit() -> None:
    from brain import cockpit as m
    if not m.save_state({"scope": "demo", "tab": "overview", "settings": {"theme": "textual-dark", "tz": "utc"}}):
        raise RuntimeError("tui.json not written")


def memory_sync() -> None:
    from brain import memory as m
    m.save_state({"base": {"user_ada.md": SHA}, "branch": "memory/host-a/2026-01-05", "fetched_at": AT,
                  "remote": "https://example.org/ada/brain.git"})


def machine() -> None:
    from brain import machine as m
    m.anchor = lambda: (SHA, "an invented install id")   # never this machine's
    m.identity({}, write=True)


def spool() -> None:
    from brain import spool as m
    st, data = m.load_index(write=True)
    data["files"][SEALED] = {"store": "sessions", "kind": "snapshot", "seq": 1, "sha256": SHA, "bytes": 2048,
                             "files": 3, "recipients": [KEY_A, KEY_B], "at": AT, "sent": ""}
    data["stores"]["sessions"] = {"at": AT, "fingerprint": SHA, "recipients": [KEY_A, KEY_B], "file": SEALED}
    m._save(st, data)


def blob() -> None:
    from brain import blob as m
    m._record(lambda data: (
        data["objects"].update({f"videos/{SHA}": {
            "name": "first-film.mp4", "size": 4096, "remote": "nas", "at": AT, "sealed_sha256": SHA[::-1],
            "bytes": 4352, "scan": {"verdict": "unscanned", "why": "a binary file"}, "sent": LATER}}),
        data["remotes"].update({"nas": {"path": "/srv/ada/blobs", "at": LATER}})))


def session_archive() -> None:
    from brain import sessionarchive as m
    from brain import stateio
    st, data = m.load_index(write=True)
    data["sessions"]["sr-2026-01-05-one"] = {
        "session": SESSION, "project": "demo", "machine": HOST,
        "files": {"one.jsonl": {"source": "ada-brain/one.jsonl", "agent": "", "fingerprint": SHA, "sealed": SEALED,
                                "at": AT, "lines": 12, "residency": {}, "cleaned": 0, "secret": 0}}}
    data["last"] = {"at": AT, "sealed": SEALED, "files": 1}
    stateio.save(st, data, indent=1)


def net() -> None:
    from brain import net as m
    m.failed("ntfy", "timed out")


def outbox() -> None:
    from brain import outbox as m
    why = m.put("notify", "demo-1", {"project": "demo", "level": "info", "message": "the first page is written"},
                "timed out")
    if why:
        raise RuntimeError(why)


def ship() -> None:
    from brain import ship as m
    m.enqueue("ada/brain", 7, REPO, title="The first page", branch="feat/first-page", by=SESSION)
    m.set_red("ada/brain", "main", {"sha": SHA[:40], "detail": "1 failed", "culprit": 6})


def claims() -> None:
    from brain import claims as m
    remote = SimpleNamespace(key=lambda: SHA[:16], repo=Path(REPO), remote="origin")
    m._note_held(remote, [m.Claim("demo", "wi-first", f"{HOST}/claude/ada", session=SESSION, at=AT, lease_until=LATER,
                                  sha=SHA[:40])])


def night() -> None:
    from brain import nightqueue as m
    m.add({"id": "wi-first", "kind": "lot", "cwd": REPO, "brief": f"{REPO}/brief.md", "budget": 400_000, "added": AT})


def successions() -> None:
    from brain import handoverclaim as m
    from brain import stateio
    with m._locked() as st:
        st.data["notes"] = {
            "2026-01-05-first.md": {"from": APP_ID, "task": "first-successor", "successor": "", "offered_at": AT,
                                    "claim": {"host_id": APP_ID[:-1] + "7", "session": SESSION, "machine": HOST,
                                              "at": LATER}}}
        stateio.save(st)


def pushback() -> None:
    """The record alone, not ``switch``: the switch is the owner's, refused in an agent's session."""
    from brain import pushback as m
    from brain import stateio
    st = stateio.load(m.state_file(), known=m.V, check=m._shape)
    stateio.save(st, {"state": m.SNOOZED, "until": "2026-01-07", "at": AT})


WRITERS = {   # brain.migrations.FORMATS' id: (the file under $BRAIN_HOME, its writer)
    "schedules": ("schedules/installed.json", schedules), "alerts": ("alerts/state.json", alerts),
    "vault": ("vault/state.json", vault), "vault-device": ("vault/device.json", vault_device),
    "usage": ("usage/sessions.json", usage), "cockpit": ("tui.json", cockpit),
    "memory-sync": ("memory-sync/state.json", memory_sync), "machine": ("machine.json", machine),
    "spool": ("spool/spool.json", spool), "blob": ("blob/blob.json", blob),
    "session-archive": ("session-archive/index.json", session_archive),
    "net": ("net/breakers.json", net), "outbox": ("outbox/queue.json", outbox), "ship": ("ship/queue.json", ship),
    "claims": ("claims/held.json", claims), "night": ("night/queue.json", night),
    "successions": ("handover/successions.json", successions), "pushback": ("owner/pushback.json", pushback)}


def names_of(home: Path) -> list[str]:
    """What a frozen file must not name: the work folder, this machine and its user (3 characters at least)."""
    try:
        user = getpass.getuser()
    except Exception:   # no user name in this environment
        user = ""
    host = socket.gethostname()
    return [x.lower() for x in {str(home), home.as_posix(), host, host.split(".")[0], user} if len(x) >= 3]


def write(home: Path) -> dict[str, bytes]:
    """{format: its file's bytes}, each written by the engine that runs; the ones it lacks said."""
    out = {}
    for fid, (rel, writer) in WRITERS.items():
        f = home / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        try:
            writer()
        except (ImportError, AttributeError) as exc:   # before the format, or before its writer
            print(f"  skip {fid:<16} {exc}")
            continue
        out[fid] = f.read_bytes()
        print(f"  ok   {fid}")
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("tag", help="the released engine that runs this script, e.g. v0.13.0")
    ap.add_argument("--out", type=Path, default=OUT, help=f"the fixtures' folder (default: {OUT})")
    ap.add_argument("--force", action="store_true", help="replace the files already frozen under TAG")
    args = ap.parse_args(argv)
    with tempfile.TemporaryDirectory(prefix="freeze-state-") as tmp:
        home = Path(tmp).resolve() / "home"
        home.mkdir()
        os.environ.update(BRAIN_HOME=str(home), BRAIN_MACHINE=HOST, BRAIN_NOTIFY="off", BRAIN_NOW=AT,
                          CLAUDE_CONFIG_DIR=str(home / ".claude"), BRAIN_CONFIG=str(home / "none.json"))
        import brain
        if f"v{brain.__version__}" != args.tag:
            print(f"freeze: this Python runs brain {brain.__version__}, not {args.tag}", file=sys.stderr)
            return 2
        found = write(home)
        needles = names_of(home)
        named = sorted(fid for fid, blob in found.items() if any(n in blob.decode("utf-8").lower() for n in needles))
        if named:
            print(f"freeze: nothing frozen, these name this machine or the work folder: {', '.join(named)}",
                  file=sys.stderr)
            return 1
        for fid, blob in found.items():
            v = json.loads(blob).get("v", 1)
            f = args.out / fid / f"v{v}" / f"{args.tag}.json"
            if f.exists() and not args.force:
                continue
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(blob)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

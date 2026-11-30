"""The owner's focus ledger: ``brain focus record`` (wi-brain-focus-record).

A focus timer (an app that times the owner's work sessions) hands the engine each session's outcome as one JSON
object, and the engine appends it **once** to an append-only ledger it owns: ``$BRAIN_HOME/ledger/focus/<yyyy-mm>.jsonl``,
one line per outcome, in the month it was recorded. The timer is the source of truth for the minutes it timed; the
engine never closes a queue entry or an item from it: what reads the ledger later (active time per item, the queue's
minutes calibrated, a cockpit line) is a reader of its own.

**The line, v 1** (``schemas/focus.schema.json``): ``v``, ``event_id`` (the outcome's unique id, as the timer gives
it), ``recorded_at`` (when the engine appended it, UTC; the engine's stamp replaces a payload's own), then every other
key of the payload, as given and in its order: a key the engine does not know is kept, never dropped, and a reader
ignores it. A payload whose ``v`` is above 1 is a newer contract's: refused.

**Once, by ``event_id``.** A replay of an outcome already recorded (the timer's outbox flushed twice, a retry after a
timeout) appends nothing and says so: ``duplicate``, exit 0, so the timer marks it delivered. The ids already recorded
are kept in ``index.json`` beside the months, a derived file: ``{"v": 1, "files": {<month file>: <bytes read>},
"ids": {<event_id>: <month>}}``. The ledger is the truth: under the folder's lock, each call first reads what the
months hold past the bytes the index covers (all of them when the index is missing, unreadable or of another ``v``),
so an outcome appended by a call that died before writing the index (a crash, a kill) is found there and never
appended twice. A line that is not a JSON object (a writer killed mid-line) is skipped; a line of a newer ``v`` still
counts its ``event_id`` as recorded.

**Atomic.** The line is written by one ``os.write`` on a descriptor opened with ``O_APPEND``, under the folder's lock
(brain.timing.locked), then synced; a last line left without its newline is closed first. The index is written
through brain.stateio.write_atomic (a temporary file, synced, then moved). A call that cannot get the lock within the
timeout appends nothing and fails (exit 1): the timer retries.

Standard library only.
"""

from __future__ import annotations

import json
import os
from datetime import timezone
from pathlib import Path

from . import faults, paths, schema, shutdown, stateio, timing

V = 1                     # the line's v (schemas/focus.schema.json)
INDEX_V = 1               # index.json's v
FOLDER = "focus"          # under $BRAIN_HOME/ledger
INDEX = "index.json"
KIND = "focus"            # brain.schema's kind of a line
RECORDED, DUPLICATE = "recorded", "duplicate"
_BINARY = getattr(os, "O_BINARY", 0)


class FocusError(Exception):
    pass


def folder(ledger: Path | None = None) -> Path:
    """``$BRAIN_HOME/ledger/focus`` (``ledger``: another ledger folder)."""
    return (Path(ledger) if ledger else paths.ledger_dir()) / FOLDER


def _stamp() -> str:
    """Now, UTC with milliseconds (brain.faults' clock: $BRAIN_NOW in a scratch home)."""
    return timing.iso(faults.now().astimezone(timezone.utc))


def line_of(payload, at: str = "") -> dict:
    """The ledger line of ``payload`` (a dict): ``v``, ``event_id``, ``recorded_at`` (``at``, default now) first, then
    the payload's other keys in their order. Raises :class:`FocusError` when the payload is not an object, carries no
    ``event_id`` or breaks the line's schema."""
    if not isinstance(payload, dict):
        raise FocusError(f"an outcome is a JSON object, got {type(payload).__name__}")
    rest = {k: v for k, v in payload.items() if k not in ("v", "event_id", "recorded_at")}
    line = {"v": payload.get("v", V), "event_id": payload.get("event_id"), "recorded_at": at or _stamp(), **rest}
    if "event_id" not in payload:
        raise FocusError("the outcome has no event_id")
    errors, _ = schema.validate(KIND, line, schema.STRICT)
    if errors:
        raise FocusError("; ".join(errors[:3]))
    return line


def _no_constant(name: str):
    raise ValueError(f"{name} is not a JSON number")


def parse(text: str) -> dict:
    """One outcome from its JSON text (a leading byte order mark dropped); :class:`FocusError` when it is not JSON,
    NaN and Infinity included (the ledger's readers parse strict JSON)."""
    try:
        return json.loads(text.lstrip("﻿"), parse_constant=_no_constant)
    except ValueError as exc:
        raise FocusError(f"the outcome is not JSON: {exc}") from None


# --- the index ---

def _empty() -> dict:
    return {"v": INDEX_V, "files": {}, "ids": {}}


def load_index(d: Path) -> dict:
    """The index of folder ``d``; an empty one when it is missing, unreadable or not this engine's ``v`` (it is
    derived: rebuilt from the months)."""
    try:
        data = json.loads((d / INDEX).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _empty()
    if (not isinstance(data, dict) or data.get("v") != INDEX_V or not isinstance(data.get("files"), dict)
            or not isinstance(data.get("ids"), dict)):
        return _empty()
    return data


def months(d: Path) -> list[Path]:
    """The ledger's month files, oldest first."""
    return sorted(f for f in d.glob("*.jsonl") if f.is_file()) if d.is_dir() else []


def lines(f: Path) -> list[dict]:
    """The JSON objects of month file ``f``, in order; a line that is not one is skipped."""
    out = []
    try:
        text = f.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for raw in text.splitlines():
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def catch_up(d: Path, index: dict) -> dict:
    """``index`` with what each month file holds past the bytes it covers: the ``event_id`` of each whole line read
    (a line still being written, without its newline, is left for the next call). A file shorter than its covered
    bytes is read again from its start."""
    files, ids = index["files"], index["ids"]
    for f in months(d):
        start = files.get(f.name, 0)
        try:
            with open(f, "rb") as fh:
                size = os.fstat(fh.fileno()).st_size
                if not isinstance(start, int) or start < 0 or start > size:
                    start = 0
                fh.seek(start)
                blob = fh.read(size - start)
        except OSError:
            continue
        end = blob.rfind(b"\n") + 1
        for raw in blob[:end].splitlines():
            try:
                rec = json.loads(raw.decode("utf-8"))
            except ValueError:
                continue
            if isinstance(rec, dict) and isinstance(rec.get("event_id"), str):
                ids.setdefault(rec["event_id"], f.stem)
        files[f.name] = start + end
    return index


def _append(f: Path, data: bytes) -> int:
    """``data`` appended to ``f`` in one write (a last line left without its newline closed first), synced; the
    file's size after it. The caller holds the folder's lock."""
    fd = os.open(f, os.O_RDWR | os.O_APPEND | os.O_CREAT | _BINARY, 0o644)
    try:
        with shutdown.critical():
            size = os.fstat(fd).st_size
            if size:
                os.lseek(fd, size - 1, os.SEEK_SET)
                if os.read(fd, 1) != b"\n":
                    data = b"\n" + data
            n = os.write(fd, data)
            while n < len(data):
                n += os.write(fd, data[n:])
            os.fsync(fd)
            return os.fstat(fd).st_size
    finally:
        os.close(fd)


def record(payload, *, at: str = "", ledger: Path | None = None, timeout: float | None = None) -> dict:
    """Append ``payload`` (a session outcome) once to the focus ledger: ``{"v", "event_id", "status": "recorded" or
    "duplicate", "file"}``. Raises :class:`FocusError` on an invalid outcome or a lock not had."""
    line = line_of(payload, at)
    eid = line["event_id"]
    d = folder(ledger)
    d.mkdir(parents=True, exist_ok=True)
    with timing.locked(d, timeout) as got:
        if not got:
            raise FocusError(f"{d / timing.LOCK_NAME} not had: nothing recorded, try again")
        index = load_index(d)
        before = _dump(index)
        index = catch_up(d, index)
        month = index["ids"].get(eid)
        if month is not None:
            if _dump(index) != before:   # what a call that died before its index left: written now
                stateio.write_atomic(d / INDEX, _dump(index))
            return {"v": V, "event_id": eid, "status": DUPLICATE, "file": str(d / f"{month}.jsonl")}
        month = line["recorded_at"][:7]
        f = d / f"{month}.jsonl"
        size = _append(f, timing.line(line).encode("utf-8"))
        index["ids"][eid] = month
        index["files"][f.name] = size
        stateio.write_atomic(d / INDEX, _dump(index))
    return {"v": V, "event_id": eid, "status": RECORDED, "file": str(f)}


def _dump(index: dict) -> str:
    return json.dumps(index, ensure_ascii=False, separators=(",", ":")) + "\n"

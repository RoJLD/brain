"""Cross-session acks, token-free (wi-brain-msg-ack-watch, the first slice of wi-brain-message-ledger): the messages
sessions send each other through the app (SendMessage) are confirmed delivered at best, never read; a message that
needs to be read carries an id and asks for an ack, and the Brain watches the ids that got none.

**The convention.** A message that needs an ack carries ``id: m-<sender>-<n>`` (``m-coord-2215``: a token that starts
``m-``, holds a digit, at most 48 characters; ``id``, ``id:``, ``msg`` and ``msg:`` before it mark the request) and
asks to « reply ack m-coord-2215 ». Its reader opens its next message to the sender with ``ack m-coord-2215`` (``ack``,
``acks``, ``acked``, ``ack:``; several ids after one ``ack``, separated by commas or « and »), before the work it asks
for. An ack opens a line or a clause (after ``.``, ``;``, ``:``, ``!`` or ``?``): « reply ack m-x », « please ack
m-x », « no ack m-x yet » are no acks. An id named without its keyword is neither a request nor an ack; an id a message
both acks and names after ``id`` is acked, not asked. An ``ack-in`` line clears an id only when it comes from the
session the id was sent to, where both are the app's ``local_`` ids (a reminder relayed by a third session clears
nothing); a bridge's or a name's recipient cannot be matched, so any ack counts for it.

**The ledger**, ``<BRAIN_HOME>/ledger/acks-<yyyy-mm>.jsonl`` (``schemas/ack.schema.json``, ``v`` 1), metadata only,
never a message's text:

- ``sent``: the PostToolUse hook on SendMessage (``capture.sh post-tool-use``) writes one line per message sent: the
  ids it asks acks for (``ids``, maybe none), the acks it sends (``acks``), its recipient (``to``), the app's delivery
  (``delivered``, ``queued``, ``undelivered``, ``accepted``: taken by a Remote Control bridge, delivery not confirmed;
  ``failed``: refused with no delivery state; ``unknown``: no result), the app's message id (``app_msg``), the
  message's length, the sender's transcript id, app id and folder;
- ``ack-in``: the Stop hook reads the turn's transcript records (brain.transcript) and writes one line per message
  from another session (``origin.kind`` ``peer``, else a ``<cross-session-message>`` in the text) that acks ids: the
  ids, the sender's id (``from``), its time.

**Unacked** (:func:`unacked`): an id whose last ``sent`` line is older than ``coordination.ack_minutes`` (config.json,
default 30) and that no ``ack-in`` line names since, or whose last send was not delivered (``undelivered``,
``failed``: at once), within the last ``days``. ``brain queue`` lists them under the project of the sender's folder
(``ack-<id>``), and each session's end-of-turn report names its own (``unacked``). ``brain queue done ack-<id>`` clears
one read another way (a reply without the ack); a send of the same id later brings it back.

Both writers run in hooks: they never fail a session (brain.capture logs what they catch). The ledger is this
machine's: an ack reaches the sender's session, on the sender's machine, so both lines of an id are written there.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

V = 1
LEDGER = "acks"                # <BRAIN_HOME>/ledger/acks-<yyyy-mm>.jsonl
TOOLS = ("SendMessage",)       # the tools whose PostToolUse writes a sent line
MINUTES = 30                   # config.json coordination.ack_minutes when unset
MINUTES_MAX = 10080            # a week
DAYS = 7                       # the window brain queue reads (its --days)
MAX_IDS = 20                   # ids kept per line
ID_MAX = 48
DELIVERY = ("delivered", "queued", "undelivered", "accepted", "failed", "unknown")
NOT_DELIVERED = ("undelivered", "failed")
DONE_PREFIX = "ack-"           # brain queue done ack-<id> (brain.queue)

_ID = r"m-[a-z0-9]+(?:[-.][a-z0-9]+){0,5}"
_EDGE_L, _EDGE_R = r"(?<![\w-])", r"(?![\w-])"
ID_RE = re.compile(_EDGE_L + "(" + _ID + ")" + _EDGE_R, re.I)
_REQUEST_RE = re.compile(_EDGE_L + r"(?:id|msg)\s*[:=#]?\s*(" + _ID + ")" + _EDGE_R, re.I)
# an ack opens a line or a clause (after . ; : ! ?), a list marker allowed: never « reply ack », « no ack », « for ack »
_ACK_RE = re.compile(r"(?:^|(?<=[.;:!?]))[ \t]*(?:[-*>][ \t]+)?ack(?:s|ed)?[ \t]*:?[ \t]*(" + _ID
                     + r"(?:[ \t]*(?:,|&|\band\b)[ \t]*" + _ID + r")*)" + _EDGE_R, re.I | re.M)
_DELIVERY_RE = re.compile(r"\(delivery:\s*([a-z_]+)\s*;\s*message_id:\s*([0-9A-Za-z-]{1,64})\)")
PEER_HEAD = "Another Claude session sent a message"   # how the app opens a message from a session (Claude Code 2.1)
_PEER_RE = re.compile(r'<cross-session-message\b[^>]*?\bfrom="([^"]{1,200})"[^>]*>(.*?)</cross-session-message>', re.S)


# --- the convention ---

def _valid(token: str) -> str:
    t = token.lower()
    return t if len(t) <= ID_MAX and any(c.isdigit() for c in t) else ""


def _uniq(ids) -> list[str]:
    return list(dict.fromkeys(i for i in ids if i))[:MAX_IDS]


def acks_in(text: str) -> list[str]:
    """The ids ``text`` acks: ``ack m-..., m-...`` where the keyword opens a line or a clause (after ``.``, ``;``,
    ``:``, ``!`` or ``?``; a list marker allowed), never in the middle of one: « reply ack m-x », « please ack m-x »,
    « no ack m-x yet » or « waiting for ack m-x » relay or deny an ack, they are none."""
    out = []
    for m in _ACK_RE.finditer(text or ""):
        out += [_valid(t) for t in ID_RE.findall(m.group(1))]
    return _uniq(out)


def requests(text: str) -> list[str]:
    """The ids ``text`` asks acks for (``id: m-...``), in order, once each, minus those it acks: a reply that quotes
    « your id: m-x » next to its ack acks m-x and asks nothing."""
    acked = set(acks_in(text))
    return [i for i in _uniq(_valid(m.group(1)) for m in _REQUEST_RE.finditer(text or "")) if i not in acked]


# --- the hooks' side ---

def delivery(response) -> tuple[str, str]:
    """(delivery, the app's message id) from a SendMessage result: the ``(delivery: X; message_id: Y)`` the app's
    message names, else ``accepted`` (a bridge's « accepted by the server », its ``msg_id``) or ``failed`` from
    ``success``; ``unknown`` when the result is not one."""
    if not isinstance(response, dict):
        return "unknown", ""
    text = " ".join(str(response.get(k) or "") for k in ("message", "display"))
    m = _DELIVERY_RE.search(text)
    if m and m.group(1) in DELIVERY:
        return m.group(1), m.group(2)
    app = str(response.get("msg_id") or "")[:64]
    if response.get("success") is True:
        return "accepted", app
    if response.get("success") is False:
        return "failed", app
    return "unknown", app


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sent_line(payload: dict, at: str = "") -> dict | None:
    """The ``sent`` line of a PostToolUse payload on SendMessage (None for another tool or no recipient)."""
    if payload.get("tool_name") not in TOOLS:
        return None
    inp = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    to = str(inp.get("to") or "")[:200]
    text = inp.get("message")
    if not to:
        return None
    text = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False) if text is not None else ""
    state, app = delivery(payload.get("tool_response"))
    asked = requests(text)
    line = {"v": V, "kind": "sent", "at": at or _now(), "session": str(payload.get("session_id") or "")[:100],
            "to": to, "ids": asked, "acks": [i for i in acks_in(text) if i not in asked], "delivery": state,
            "length": len(text)}
    host = os.environ.get("CLAUDE_CODE_HOST_SESSION_ID", "")[:100]
    for k, v in (("host_id", host), ("app_msg", app), ("cwd", str(payload.get("cwd") or "")[:500])):
        if v:
            line[k] = v
    return line


def peer_messages(rec: dict) -> list[tuple[str, str]]:
    """(sender, text) of each message from another session a transcript record carries: the app's ``origin``
    (``kind`` peer: its ``body``, or each of its ``members``), else the ``<cross-session-message>`` elements of a
    user record's text, when the app injected it (``isMeta``) or it opens as the app opens one (:data:`PEER_HEAD`)."""
    if rec.get("type") != "user":
        return []
    origin = rec.get("origin") if isinstance(rec.get("origin"), dict) else {}
    if origin.get("kind") == "peer":
        frm = str(origin.get("from") or "")
        members = origin.get("members") if isinstance(origin.get("members"), list) else None
        bodies = [m.get("body") for m in members if isinstance(m, dict)] if members else [origin.get("body")]
        found = [(frm, b) for b in bodies if isinstance(b, str)]
        if found:
            return found
    message = rec.get("message") if isinstance(rec.get("message"), dict) else {}
    content = message.get("content")
    if isinstance(content, list):
        content = "\n".join(b["text"] for b in content
                            if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str))
    if not isinstance(content, str) or "<cross-session-message" not in content:
        return []
    if not rec.get("isMeta") and not content.lstrip().startswith(PEER_HEAD):
        return []   # the owner's own prompt that quotes such an element is no message from a session
    return [(m.group(1), m.group(2)) for m in _PEER_RE.finditer(content)]


def ack_lines(rec: dict, session: str = "") -> list[dict]:
    """The ``ack-in`` lines of one transcript record: one per message from another session that acks ids."""
    out = []
    for frm, text in peer_messages(rec):
        ids = acks_in(text)
        if ids:
            line = {"v": V, "kind": "ack-in", "at": str(rec.get("timestamp") or "")[:19] + "Z"
                    if rec.get("timestamp") else _now(), "session": session[:100], "from": frm[:200], "ids": ids}
            out.append(line)
    return out


# --- the ledger ---

def ledger_dir() -> Path:
    from . import paths
    return paths.ledger_dir()


def write(lines: list[dict]) -> None:
    """Append the lines to their month's file; an ``ack-in`` line already there (same ids, sender and time: a
    transcript read again from its start) is not written twice."""
    from . import timing
    if not lines:
        return
    have = ({_key(r) for r in read(months=2) if r.get("kind") == "ack-in"}
            if any(r.get("kind") == "ack-in" for r in lines) else set())   # a send alone reads nothing
    by_month: dict[str, list[dict]] = {}
    for r in lines:
        if r.get("kind") == "ack-in" and _key(r) in have:
            continue
        have.add(_key(r))
        by_month.setdefault(str(r.get("at") or _now())[:7], []).append(r)
    for month, recs in by_month.items():
        timing.append_lines(ledger_dir() / f"{LEDGER}-{month}.jsonl", recs)


def _log(event: str, exc: BaseException) -> None:
    from .capture import _log_error   # ledger/errors.log; imported late (capture imports this module)
    _log_error(event, exc)


def _key(r: dict) -> tuple:
    return r.get("kind"), r.get("from"), r.get("at"), tuple(r.get("ids") or ())


def read(months: int = 2, folder: Path | None = None) -> list[dict]:
    """The ledger's lines of the last ``months`` files, oldest first; a line of a higher ``v`` or not an object is
    skipped."""
    folder = folder or ledger_dir()
    out = []
    for f in sorted(folder.glob(f"{LEDGER}-*.jsonl"))[-months:]:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:   # its ids are not seen: said in the errors log, never silent
            _log("acks read", exc)
            continue
        for raw in text.splitlines():
            try:
                r = json.loads(raw)
            except ValueError:
                continue
            if isinstance(r, dict) and r.get("v") == V and isinstance(r.get("ids"), list):
                out.append(r)
    return sorted(out, key=lambda r: str(r.get("at") or ""))


# --- unacked ---

def minutes(cfg_data: dict | None = None) -> int:
    """config.json ``coordination.ack_minutes`` (1 to 10080), else :data:`MINUTES`."""
    if cfg_data is None:
        try:
            from . import config
            cfg_data = config.load().data
        except Exception:  # noqa: BLE001 - a config that cannot be read keeps the default
            cfg_data = {}
    coord = cfg_data.get("coordination") if isinstance(cfg_data, dict) else None
    v = coord.get("ack_minutes") if isinstance(coord, dict) else None
    return v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= MINUTES_MAX else MINUTES


def _ts(text: str) -> datetime | None:
    try:
        return datetime.strptime(str(text)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def done_stamps(folder: Path | None = None) -> dict[str, str]:
    """``ack-<id>`` -> the time of its last ``brain queue done`` (the queue ledger's ``queue-done`` lines of the last
    two months, read here without brain.queue: the Stop hook stays light)."""
    out: dict[str, str] = {}
    for f in sorted((folder or ledger_dir()).glob("queue-*.jsonl"))[-2:]:
        try:
            raw_text = f.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            _log("acks done stamps", exc)
            continue
        for raw in raw_text.splitlines():
            if DONE_PREFIX not in raw:
                continue
            try:
                r = json.loads(raw)
            except ValueError:
                continue
            ref = r.get("id") if isinstance(r, dict) and r.get("event") == "queue-done" else None
            if isinstance(ref, str) and ref.startswith(DONE_PREFIX):
                out[ref] = max(out.get(ref, ""), str(r.get("at") or ""))
    return out


def from_recipient(to: str, frm: str) -> bool:
    """Whether an ack from ``frm`` answers a message sent to ``to``: the same app id when both are the app's
    (``local_...``); any sender when either is not (a bridge's id, a name: nothing to match them by)."""
    if to.startswith("local_") and frm.startswith("local_"):
        return to == frm
    return True


def unacked(lines: list[dict] | None = None, *, now: datetime | None = None, delay: int | None = None,
            days: int = DAYS, done: dict[str, str] | None = None, session: str = "") -> list[dict]:
    """The ids sent and not acked: [{id, to, at, delivery, why (unacked or not delivered), minutes, session, host_id,
    cwd}], the oldest first. An id counts from its last ``sent`` line within ``days``: acked by an ``ack-in`` line
    at or after it from its recipient (:func:`from_recipient`); cleared by a ``brain queue done ack-<id>`` stamp at or after it (``done``: ref -> time, default
    :func:`done_stamps`); ``session``: only the ids that transcript id sent."""
    now = now or datetime.now(timezone.utc)
    delay = minutes() if delay is None else delay
    lines = read() if lines is None else lines
    done = done_stamps() if done is None else done
    since = now - timedelta(days=days)
    last: dict[str, dict] = {}
    acked: dict[str, list[tuple[str, str]]] = {}
    for r in lines:
        for i in r.get("ids") or []:
            if not isinstance(i, str):
                continue
            if r.get("kind") == "sent":
                last[i] = r
            elif r.get("kind") == "ack-in":
                acked.setdefault(i, []).append((str(r.get("at") or ""), str(r.get("from") or "")))
    out = []
    for i, r in last.items():
        at = _ts(r.get("at") or "")
        if at is None or at < since or (session and r.get("session") != session):
            continue
        sent_at = str(r.get("at"))
        if any(at_ >= sent_at and from_recipient(r.get("to") or "", frm) for at_, frm in acked.get(i, ())) \
                or done.get(DONE_PREFIX + i, "") >= sent_at:
            continue
        age = int((now - at).total_seconds() // 60)
        state = r.get("delivery") or "unknown"
        if state in NOT_DELIVERED:
            why = "not delivered"
        elif age >= delay:
            why = "unacked"
        else:
            continue
        out.append({"id": i, "to": r.get("to") or "", "at": sent_at, "delivery": state, "why": why, "minutes": age,
                    **{k: r.get(k) or "" for k in ("session", "host_id", "cwd")}})
    return sorted(out, key=lambda e: e["at"])


def text(row: dict) -> str:
    """'m-coord-2215 to local_x... (queued, 45 min): unacked'."""
    return f"{row['id']} to {row['to']} ({row['delivery']}, {row['minutes']} min): {row['why']}"

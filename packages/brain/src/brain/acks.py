"""Cross-session acks, token-free (wi-brain-msg-ack-watch, the first slice of wi-brain-message-ledger): the messages
sessions send each other through the app (SendMessage) are confirmed delivered at best, never read; a message that
needs to be read carries an id and asks for an ack, and the Brain watches the ids that got none.

**The convention.** A message that needs an ack carries ``id: m-<sender>-<n>`` (``m-coord-2215``: a token that starts
``m-``, holds a digit, at most 48 characters; ``id``, ``id:``, ``msg`` and ``msg:`` before it mark the request) and
asks to « reply ack m-coord-2215 ». Its reader opens its next message to the sender with ``ack m-coord-2215`` (``ack``,
``acks``, ``acked``, ``ack:``; several ids after one ``ack``, separated by commas or « and »), before the work it asks
for. An ack opens the writer's own text or stands alone on one of its first :data:`HEAD_LINES` lines (a list marker,
markdown around it), never quoted, fenced or inside another message's element: « Reminder: ack m-x », « reply ack
m-x », « no ack m-x yet » are no acks. An id named without its keyword is neither a request nor an ack; an id a message
both asks and acks is what its first occurrence makes it. An ``ack-in`` line clears an id only when it comes from the
session the id was sent to, where both are the app's ``local_`` ids (a reminder relayed by a third session clears
nothing), and never from the sender itself; a bridge's or a name's recipient cannot be matched, so any other ack counts
for it. Each send of an id to each recipient is watched on its own (an id sent to two sessions waits for both acks; an
id reused by another session is never hidden); a reply that quotes « id: m-x » of a message sent to it asks nothing.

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
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import lazyre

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
SKEW_S = 120                   # an ack this long before its send's hook time still answers it (the async hook's lag)
HEAD_LINES = 10                # an ack counts in the first lines of a reply's own text only
MAX_TEXT = 200_000             # characters of a message read for its ids
MAX_ELEMENTS = 50              # <cross-session-message> elements read in one record
BUDGET_S = 2.0                 # seconds of parsing a process spends on peer messages before it stops (logged once)
KINDS = ("sent", "ack-in")

_ID = r"m-[a-z0-9]+(?:[-.][a-z0-9]+)*"   # its length bounded after the match (ID_MAX)
_EDGE_L, _EDGE_R = r"(?<![\w-])", r"(?![\w-])"
ID_RE = lazyre.compile(_EDGE_L + "(" + _ID + ")" + _EDGE_R, re.I)
_SP = r"[ \t]{0,8}"   # bounded: a long run of spaces never backtracks for long in a hook
_REQUEST_RE = lazyre.compile(_EDGE_L + r"(?:id|msg)" + _SP + r"[:=#]?" + _SP + "(" + _ID + ")" + _EDGE_R, re.I)
_WRAP = r"[`*_]{0,3}"   # markdown around an ack: `ack m-x`, **ack m-x**, **Ack:** m-x
# an ack at a line's start (a list marker allowed); :func:`_parse` keeps it when it opens the reply's own text or stands
# alone on one of its first lines: never « Reminder: ack m-x », « reply ack m-x », « no ack m-x yet », never quoted
_ACK_RE = lazyre.compile(r"^" + _SP + r"(?:(?:[-*+]|\d{1,3}[.)])[ \t]{1,8})?" + _WRAP + r"ack(?:s|ed)?" + _WRAP + _SP
                         + r"(?::|\u2014|\u2013|--?)?" + _WRAP + _SP + _WRAP + "(" + _ID + r"(?:" + _SP
                         + r"(?:,|&|\band\b)" + _SP + _ID + r")*)" + _WRAP + _EDGE_R + r"([^\n]*)$", re.I | re.M)
_ALONE = " \t.!;,`*_)"   # what may follow an ack alone on its line
_DELIVERY_RE = lazyre.compile(r"\(delivery:\s*([a-z_]+)\s*;\s*message_id:\s*([0-9A-Za-z-]{1,64})\)")
PEER_HEAD = "Another Claude session sent a message"   # how the app opens a message from a session (Claude Code 2.1)
_OPEN, _CLOSE = "<cross-session-message", "</cross-session-message>"
_FROM_RE = lazyre.compile(r'\bfrom="([^"]{1,200})"')
_FENCE_RE = lazyre.compile(r"^[ \t]{0,3}(?:```|~~~)")
_QUOTE_RE = lazyre.compile(r"^[ \t]{0,3}>")


# --- the convention ---

def _valid(token: str) -> str:
    t = token.lower()
    return t if len(t) <= ID_MAX and any(c.isdigit() for c in t) else ""


def _uniq(ids) -> list[str]:
    return list(dict.fromkeys(i for i in ids if i))[:MAX_IDS]


def _spans(text: str) -> list[tuple[int, int, int, int, str]]:
    """The outermost ``<cross-session-message>`` elements of ``text``: (start, end, body start, body end, sender),
    found with ``str.find`` (linear: many unclosed elements never cost a backtracking scan), at most
    :data:`MAX_ELEMENTS`; an element left unclosed ends the scan."""
    out: list[tuple[int, int, int, int, str]] = []
    pos = 0
    while len(out) < MAX_ELEMENTS:
        i = text.find(_OPEN, pos)
        gt = text.find(">", i) if i >= 0 else -1
        if gt < 0:
            break
        depth, j = 1, gt + 1
        while depth:
            nxt_open, nxt_close = text.find(_OPEN, j), text.find(_CLOSE, j)
            if nxt_close < 0:
                return out
            if 0 <= nxt_open < nxt_close:
                depth, j = depth + 1, nxt_open + len(_OPEN)
            else:
                depth, j = depth - 1, nxt_close + len(_CLOSE)
        m = _FROM_RE.search(text, i, min(gt + 1, i + 1000))
        out.append((i, j, gt + 1, j - len(_CLOSE), m.group(1) if m else ""))
        pos = j
    return out


def _blank(text: str, a: int, b: int) -> str:
    return text[:a] + re.sub(r"[^\n]", " ", text[a:b]) + text[b:]


def _own(text: str) -> str:
    """``text`` with what is not the writer's own blanked, its length kept: the elements of other messages it carries,
    its fenced code blocks and its quoted lines (``>``)."""
    for a, b, *_ in reversed(_spans(text)):
        text = _blank(text, a, b)
    lines, fenced = text.split("\n"), False
    for n, line in enumerate(lines):
        fence = bool(_FENCE_RE.match(line))
        if fenced or fence or _QUOTE_RE.match(line):
            lines[n] = " " * len(line)
        fenced = fenced != fence
    return "\n".join(lines)


def _head(own: str) -> int:
    """Where the first :data:`HEAD_LINES` lines of the writer's own text that hold anything end."""
    seen, pos = 0, 0
    for line in own.split("\n"):
        pos += len(line) + 1
        seen += bool(line.strip())
        if seen >= HEAD_LINES:
            break
    return min(pos, len(own))


def _parse(text: str) -> tuple[list[str], list[str]]:
    """(the ids ``text`` asks, the ids it acks). An ack is ``ack m-..., m-...`` that opens the writer's own text or
    stands alone on one of its first :data:`HEAD_LINES` lines (a list marker and markdown around it allowed), never in
    a quoted line, a fenced block or another message's element it carries (:func:`_own`); a request is an id after
    ``id`` or ``msg``. An id that is both is what its first occurrence makes it: « id: m-x ... reply: ack m-x » asks
    m-x, « ack m-x (your id: m-x) » acks it."""
    text = (text or "")[:MAX_TEXT]
    own = _own(text)
    first: dict[str, tuple[int, str]] = {}
    head = len(own) - len(own.lstrip())
    for m in _ACK_RE.finditer(own, 0, _head(own)):
        if m.start() > head and m.group(2).strip(_ALONE):
            continue   # inside a line that says more: a relay, a reminder, a denial
        for t in ID_RE.finditer(m.group(1)):
            first.setdefault(_valid(t.group(1)), (m.start(1) + t.start(1), "ack"))
    for m in _REQUEST_RE.finditer(text):
        i = _valid(m.group(1))
        if i and (i not in first or m.start(1) < first[i][0]):
            first[i] = (m.start(1), "ask")
    order = sorted((pos, i, kind) for i, (pos, kind) in first.items() if i)
    return (_uniq(i for _, i, k in order if k == "ask"), _uniq(i for _, i, k in order if k == "ack"))


def acks_in(text: str) -> list[str]:
    """The ids ``text`` acks (:func:`_parse`): « Reminder: ack m-x », « reply ack m-x », « no ack m-x yet » ack
    nothing."""
    return _parse(text)[1]


def requests(text: str) -> list[str]:
    """The ids ``text`` asks acks for (``id: m-...``, :func:`_parse`), in order, once each."""
    return _parse(text)[0]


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


def sent_line(payload: dict, at: str = "", host: str | None = None) -> dict | None:
    """The ``sent`` line of a PostToolUse payload on SendMessage (None for another tool or no recipient); ``host``:
    the sender's app id, by default brain.sessions.host_for's (an id a nested ``claude`` inherited is none)."""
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
    if host is None:
        from . import sessions
        host = sessions.host_for(line["session"])
    for k, v in (("host_id", str(host or "")[:100]), ("app_msg", app), ("cwd", str(payload.get("cwd") or "")[:500])):
        if v:
            line[k] = v
    return line


def _from_origin(rec: dict) -> list[tuple[str, str]]:
    """(sender, text) of the app's ``origin`` when its ``kind`` is peer: its ``body``, or each of its ``members``."""
    origin = rec.get("origin") if isinstance(rec.get("origin"), dict) else {}
    if origin.get("kind") != "peer":
        return []
    members = origin.get("members") if isinstance(origin.get("members"), list) else None
    bodies = [m.get("body") for m in members if isinstance(m, dict)] if members else [origin.get("body")]
    return [(str(origin.get("from") or ""), b) for b in bodies if isinstance(b, str)]


def _text_of(rec: dict) -> str:
    message = rec.get("message") if isinstance(rec.get("message"), dict) else {}
    content = message.get("content")
    if isinstance(content, list):
        return "\n".join(b["text"] for b in content
                         if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str))
    return content if isinstance(content, str) else ""


def peer_messages(rec: dict) -> list[tuple[str, str]]:
    """(sender, text) of each message from another session a transcript record carries: the app's ``origin``
    (``kind`` peer: its ``body``, or each of its ``members``), else the ``<cross-session-message>`` elements of a
    user record's text, when the app injected it (``isMeta``) or it opens as the app opens one (:data:`PEER_HEAD`)."""
    if rec.get("type") != "user":
        return []
    found = _from_origin(rec)
    if found:
        return found
    content = _text_of(rec)[:MAX_TEXT]
    if _OPEN not in content:
        return []
    if not rec.get("isMeta") and not content.lstrip().startswith(PEER_HEAD):
        return []   # the owner's own prompt that quotes such an element is no message from a session
    return [(frm, content[a:b]) for _, _, a, b, frm in _spans(content)]


_spent = [0.0, False]   # this process's seconds of peer parsing, and whether the stop was logged


def ack_lines(rec: dict, session: str = "") -> list[dict]:
    """The ``ack-in`` lines of one transcript record: one per message from another session that acks ids. A process
    stops parsing past :data:`BUDGET_S` seconds of it (a Stop hook reading a huge transcript at once), said once in
    the errors log."""
    if rec.get("type") != "user" or _spent[0] > BUDGET_S:
        if _spent[0] > BUDGET_S and not _spent[1]:
            _spent[1] = True
            _log("acks budget", TimeoutError(f"peer messages past {BUDGET_S} s not read for acks in this process"))
        return []
    t0 = time.perf_counter()
    try:
        return _ack_lines(rec, session)
    finally:
        _spent[0] += time.perf_counter() - t0


def _ack_lines(rec: dict, session: str) -> list[dict]:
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
    out, bad = [], 0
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
            if isinstance(r, dict) and r.get("v") == V:   # a higher v: a newer engine's, skipped silently
                if _well_formed(r):
                    out.append(r)
                else:
                    bad += 1
    if bad:   # skipped, counted, said in the errors log: one bad line never blocks a write or a read
        _log("acks read", ValueError(f"{bad} malformed line(s) of the acks ledger skipped"))
    return sorted(out, key=lambda r: r["at"])


def _well_formed(r: dict) -> bool:
    """A v1 line whose fields this module reads have their types: kind known, at a string, ids a list of strings,
    from, to, session, host_id, cwd and delivery strings when present."""
    return (r.get("kind") in KINDS and isinstance(r.get("at"), str) and isinstance(r.get("ids"), list)
            and all(isinstance(i, str) for i in r["ids"])
            and all(isinstance(r.get(k, ""), str) for k in ("from", "to", "session", "host_id", "cwd", "delivery")))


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


def _sender(r: dict) -> str:
    """Who sent a line: its transcript id, else its app id ('' when it names neither)."""
    return str(r.get("session") or r.get("host_id") or "")


def _quotes(r: dict, earlier: list[dict]) -> bool:
    """Whether the sent line ``r`` only quotes an id another session sent to it: a reply's « your id: m-x » is no
    request of its own."""
    host = str(r.get("host_id") or "")
    return bool(host) and any(e.get("to") == host and _sender(e) != _sender(r) for e in earlier)


def from_recipient(to: str, frm: str) -> bool:
    """Whether an ack from ``frm`` answers a message sent to ``to``: the same app id when both are the app's
    (``local_...``); any sender when either is not (a bridge's id, a name: nothing to match them by)."""
    if to.startswith("local_") and frm.startswith("local_"):
        return to == frm
    return True


def _index(lines: list[dict]) -> tuple[dict[tuple[str, str, str], dict], dict[str, list[tuple[str, str]]]]:
    """({(id, sender, recipient): that send's last line}, {id: [(time, from) of each ack-in line]}): each send of an
    id to each recipient is watched on its own (one sent to two sessions waits for both acks; an id reused elsewhere
    is never hidden), except a send that quotes an id sent to its sender (:func:`_quotes`)."""
    last: dict[tuple[str, str, str], dict] = {}
    sends: dict[str, list[dict]] = {}
    acked: dict[str, list[tuple[str, str]]] = {}
    for r in lines:
        kind = r.get("kind")
        for i in (x for x in r.get("ids") or [] if isinstance(x, str)):
            if kind == "sent" and not _quotes(r, sends.get(i, [])):
                last[(i, _sender(r), str(r.get("to") or ""))] = r
                sends.setdefault(i, []).append(r)
            elif kind == "ack-in":
                acked.setdefault(i, []).append((str(r.get("at") or ""), str(r.get("from") or "")))
    return last, acked


def _cleared(i: str, r: dict, acked: list[tuple[str, str]], done: dict) -> bool:
    """Whether the id ``i`` of the sent line ``r`` got an ack since, from its recipient and not its sender, or a
    ``brain queue done`` stamp since. « Since » allows :data:`SKEW_S` seconds before the send's time: the hook that
    writes the send runs async, after the tool, and a quick ack's record may bear an earlier time."""
    sent_at, host, to = str(r.get("at")), str(r.get("host_id") or ""), str(r.get("to") or "")
    if str(done.get(DONE_PREFIX + i) or "") >= sent_at:
        return True
    sent = _ts(sent_at)
    since = (sent - timedelta(seconds=SKEW_S)).strftime("%Y-%m-%dT%H:%M:%SZ") if sent else sent_at
    return any(at >= since and frm != host and from_recipient(to, frm) for at, frm in acked)


def _why(r: dict, age: int, delay: int) -> str:
    """'not delivered' at once, 'unacked' past the delay, '' before it."""
    if (r.get("delivery") or "unknown") in NOT_DELIVERED:
        return "not delivered"
    return "unacked" if age >= delay else ""


def unacked(lines: list[dict] | None = None, *, now: datetime | None = None, delay: int | None = None,
            days: int = DAYS, done: dict[str, str] | None = None, session: str = "") -> list[dict]:
    """The ids sent and not acked: [{id, to, at, delivery, why (unacked or not delivered), minutes, session, host_id,
    cwd}], the oldest first. An id counts from its last ``sent`` line within ``days``: acked by an ``ack-in`` line
    at or after it from its recipient (:func:`from_recipient`), never from its sender; each sender's own (an id
    reused by another session is watched for it too; a reply quoting an id sent to it is none: :func:`_index`);
    cleared by a ``brain queue done ack-<id>`` stamp at or after it (``done``: ref
    -> time, default :func:`done_stamps`); ``session``: only the ids that transcript id sent."""
    now = now or datetime.now(timezone.utc)
    delay = minutes() if delay is None else delay
    done = done_stamps() if done is None else done
    last, acked = _index(read() if lines is None else lines)
    since = now - timedelta(days=days)
    out = []
    for (i, _, _), r in last.items():
        at = _ts(r.get("at") or "")
        if at is None or at < since or (session and r.get("session") != session) or _cleared(i, r, acked.get(i, []),
                                                                                              done):
            continue
        age = int((now - at).total_seconds() // 60)
        why = _why(r, age, delay)
        if why:
            out.append({"id": i, "to": str(r.get("to") or ""), "at": str(r.get("at")), "minutes": age, "why": why,
                        "delivery": r.get("delivery") or "unknown",
                        **{k: str(r.get(k) or "") for k in ("session", "host_id", "cwd")}})
    return sorted(out, key=lambda e: e["at"])


def report_lines(unacked: list[str] | None, indent: str = "    ") -> list[str]:
    """A session report's line (brain.sessions.report_lines): 'unacked: <the first three>; and N more', [] without
    one."""
    if not unacked:
        return []
    more = len(unacked) - 3
    return [f"{indent}unacked: " + "; ".join(unacked[:3]) + (f"; and {more} more" if more > 0 else "")]


def text(row: dict) -> str:
    """'m-coord-2215 to local_x... (queued, 45 min): unacked'."""
    return f"{row['id']} to {row['to']} ({row['delivery']}, {row['minutes']} min): {row['why']}"

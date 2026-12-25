"""What a finished session still has standing (wi-brain-archive-auto-never-seen), read from its Claude Code transcript
at zero token, read only: what it put to the owner as a card, or set itself to do later, and that its archive would lose.

- **a proposal card** (the desktop app's ``start_session`` with ``initiation`` own_initiative or offer, whose result
  names a ``task_id``): it stands until the owner starts it (the app's reminder says so, or the session starts it for
  them with ``proposal_id``), the session withdraws it (``dismiss_task``), or :data:`CARD_S` has passed. A card the
  owner closed without an answer leaves no trace in the transcript: it stands until then;
- **a wakeup** (``ScheduleWakeup``): the last one set, until it fires or a later call stops the loop;
- **a cron** (``CronCreate``): until ``CronDelete``, its one run, or its age. One that « dies when Claude exits » is
  held to its age all the same: no transcript says for sure that its process ended for good.

For a reader to whom « nothing » lets something through (the archive's chain, brain.guards): an undated call stands, a
time or an id it cannot read is the longest or an unnamed one, and a file that cannot be read raises. Only the session's
own calls and their results count, never a copy of what was sent to the model, nor a text that names a tool. The whole
file is read, since a card a week old may stand. Every field is read with a default (brain.transcript).
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from . import asks, transcript

CARD_S = 7 * 86400     # a proposal card expires then, the app says
CRON_S = 30 * 86400    # a recurring cron's age when its result gives none (Claude Code's own limit)
WAKE_S = (60, 3600)    # the delays ScheduleWakeup keeps to
LATE_S = 300           # a wakeup or a cron may fire this late
NO_CARD = "Nothing was proposed"   # what the app answers when it drew no card (the owner over Remote Control)
START, DISMISS = "__start_session", "__dismiss_task"   # the app's tools, whatever their server's prefix
WAKE, CRON, UNCRON = "ScheduleWakeup", "CronCreate", "CronDelete"
_MARKS = tuple(m.encode() for m in (f'{START}"', f'{DISMISS}"', f'"{WAKE}"', f'"{CRON}"', f'"{UNCRON}"',
                                    "started your proposal"))
_CARD_RE = re.compile(r"task_id:\s*(task_[\w-]+)")
_STARTED_RE = re.compile(r"<system-reminder>\s*The user started your proposal (task_[\w-]+)")
_JOB_RE = re.compile(r"\b(?:job|task) ([0-9a-f]{6,})\b")


def _epoch(rec: dict) -> float:
    """When a record was written, in seconds; infinite when it does not say: what it set then stands."""
    at = transcript.parse_ts(str(rec.get("timestamp") or ""))
    return at.timestamp() if at else float("inf")


def _ms(value) -> float | None:
    """A time in milliseconds, in seconds; None when it is no positive number."""
    return value / 1000 if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0 else None


def _said(content) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(str(b.get("text") or "") for b in content if isinstance(b, dict)) \
        if isinstance(content, list) else ""


class _Standing:
    """What stands along the records, oldest first (the module docstring)."""

    def __init__(self) -> None:
        self.calls: dict[str, tuple[str, dict, float]] = {}   # a followed call waiting for its result
        self.cards: dict[str, tuple[str, float]] = {}         # a card's id -> (its title, when it ends)
        self.wake: float | None = None                        # when the last wakeup fires
        self.crons: dict[str, float] = {}                     # a cron's id -> when it ends

    def follows(self, raw: bytes) -> bool:
        return any(m in raw for m in _MARKS) or any(t.encode("utf-8", "surrogatepass") in raw for t in self.calls)

    def feed(self, rec: dict) -> None:
        kind = rec.get("type")
        if kind == "assistant":
            for b in asks._blocks(rec):
                name = str(b.get("name") or "")
                if b.get("type") == "tool_use" and (name in (WAKE, CRON, UNCRON) or name.endswith((START, DISMISS))):
                    self.calls[str(b.get("id") or "")] = (
                        name, b["input"] if isinstance(b.get("input"), dict) else {}, _epoch(rec))
        elif kind == "attachment" and isinstance(rec.get("attachment"), dict):
            att = rec["attachment"]
            if att.get("type") == "queued_command":
                origin = att["origin"].get("kind") if isinstance(att.get("origin"), dict) else ""
                self._started(_said(att.get("prompt")), str(origin or ""))
        elif kind == "user" and asks.is_prompt(rec):
            self._started(asks._text(rec), asks._origin(rec))
        elif kind == "user":
            for b in asks._blocks(rec):
                call = self.calls.pop(str(b.get("tool_use_id") or ""), None) if b.get("type") == "tool_result" else None
                if call and not b.get("is_error"):   # an error set nothing, and ended nothing
                    res = rec.get("toolUseResult")
                    self._answered(*call, _said(b.get("content")), res if isinstance(res, dict) else {})

    def _started(self, text: str, origin: str) -> None:
        """The app's reminder that the owner started a card, never another session's words."""
        for task in _STARTED_RE.findall(text) if origin not in asks.PEER_ORIGINS else ():
            self.cards.pop(task, None)

    def _answered(self, name: str, inp: dict, at: float, text: str, res: dict) -> None:
        """A followed call and its result, which is no error."""
        if name.endswith(START):
            task = _CARD_RE.search(text)
            if inp.get("proposal_id"):
                self.cards.pop(str(inp["proposal_id"]), None)
            elif task or inp.get("initiation") == "own_initiative" and not text.startswith(NO_CARD):
                self.cards[task.group(1) if task else ""] = (str(inp.get("title") or ""), at + CARD_S)
        elif name.endswith(DISMISS):
            if "withdrawn" in text and not text.lstrip().lower().startswith("not "):
                self.cards.pop(str(inp.get("task_id") or ""), None)
        elif name == WAKE:
            delay = inp.get("delaySeconds")
            delay = min(max(delay, WAKE_S[0]), WAKE_S[1]) if isinstance(delay, (int, float)) else WAKE_S[1]
            self.wake = None if inp.get("stop") else _ms(res.get("scheduledFor")) or at + delay
        elif name == CRON:
            job = str(res.get("id") or "") or next(iter(_JOB_RE.findall(text)), "")
            once = (res if "recurring" in res else inp).get("recurring") is False
            age = _ms(res.get("maxAgeMs")) or CRON_S
            self.crons[job] = once and _ms(res.get("nextFireAt")) or at + age
        else:
            self.crons.pop(str(inp.get("id") or ""), None)

    def left(self, now: float) -> list[str]:
        out = [f"the proposal card « {asks.cut(title, 100)} »{f' ({task})' if task else ''}, unanswered"
               for task, (title, end) in self.cards.items() if now < end]
        if self.wake is not None and now < self.wake + LATE_S:
            out.append(f"a wakeup it set for {_day(self.wake)}")
        return out + [f"its cron{f' {job}' if job else ''}, until {_day(end)}" for job, end in self.crons.items()
                      if now < end + LATE_S]


def _day(at: float) -> str:
    try:
        return datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except (OverflowError, OSError, ValueError):
        return "a time it does not say"


def of(path: Path, now: float | None = None) -> list[str]:
    """What the session of the transcript ``path`` still has standing, one line each, [] when nothing. An OSError when
    it cannot be read."""
    s = _Standing()
    with open(path, "rb") as fh:
        for raw in fh:
            kind = asks._KIND_RE.match(raw)
            if kind and kind.group(1) not in (b"user", b"assistant", b"attachment") or not s.follows(raw):
                continue
            try:
                rec = json.loads(raw)
                if isinstance(rec, dict):
                    s.feed(rec)
            except (AttributeError, KeyError, TypeError, ValueError):   # a line still being written, another shape
                continue
    return s.left(time.time() if now is None else now)

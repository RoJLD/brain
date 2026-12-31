"""The push-back's switch (wi-brain-owner-commands; docs/owner.md, « The push-back »): whether a session proposes the
priority's smallest action before it takes on a detour.

Two layers, the machine's first:

- the card's ``pushback`` field, the tracked default: ``on``, ``off``, or ``snoozed`` with its last day. A card
  without the field, or no card, reads ``on``;
- this machine's state, ``$BRAIN_HOME/owner/pushback.json`` (``{"v": 1, "state", "until", "at"}``, truth-local,
  brain.stateio), written by ``brain owner pushback`` alone: a snooze needs no commit and holds on the machine where it
  was set. Without a ``state``, or once its snooze is over, the card's default holds.

``until`` is the last day of a snooze, that day included, in the machine's own time zone. A state this engine cannot
read is no state: the card's default holds, and :attr:`Switch.note` says why.

The switch is the owner's gesture (brain.gestures): :func:`switch` refuses an agent's session, as the command does, and
the guards refuse a session's write into the file, and a move or a removal of its folder (brain.guards).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date, timedelta
from pathlib import Path

from . import faults, gestures, owner, paths, stateio, transcript

V = 1
ON, SNOOZED, OFF = "on", "snoozed", "off"
STATES = (ON, SNOOZED, OFF)
KEYS = ("state", "until", "at")   # what this engine writes; any other key is a newer one's, kept
MAX_DAYS = 365                    # a longer snooze is an off
_SPAN = re.compile(r"(\d{1,4})\s*(d|days?|w|weeks?)", re.I)


class PushbackError(ValueError):
    """A duration that is none, or a state this engine must not write."""


@dataclass(frozen=True)
class Switch:
    """The push-back's state: one of :data:`STATES`, the last day of a snooze ('' otherwise), where it comes from
    (``machine``, ``card``, or ``default`` when neither says), and why the machine's file or, for :func:`switch`, the
    card's default was not read ('' else)."""
    state: str
    until: str = ""
    source: str = "default"
    note: str = ""


def state_file() -> Path:
    return paths.pushback_file()


def _shape(data: dict) -> str:
    """What makes ``data`` no state of this format, '' when it is one (without a ``state``: none was set)."""
    if "state" not in data:
        return ""
    if data["state"] not in STATES:
        return "its state is none of on, snoozed, off"
    return "a snooze without its last day" if data["state"] == SNOOZED and not owner.is_day(data.get("until")) else ""


def _held(data: dict, today: date) -> tuple[str, str] | None:
    """(state, until) of a layer that says one today; None when it says none or its snooze is over."""
    if _shape(data) or "state" not in data:
        return None
    if data["state"] != SNOOZED:
        return data["state"], ""
    return (SNOOZED, data["until"]) if data["until"] >= today.isoformat() else None   # two ISO days compare as text


def legible(field) -> bool:
    """Whether ``field``, a card's ``pushback`` without what its schema refuses, says a state."""
    return isinstance(field, dict) and "state" in field and not _shape(field)


def card_default(card: dict, today: date) -> Switch:
    """The tracked default: what ``card`` (its data as read) says, ``on`` when it says nothing today."""
    field = card.get("pushback")
    held = _held(field, today) if isinstance(field, dict) else None
    return Switch(*held, source="card") if held else Switch(ON, source="card" if isinstance(field, dict) else "default")


def current(card: dict, today: date) -> Switch:
    """The state that holds on this machine today: its own, else the card's default. It moves nothing."""
    st = stateio.load(state_file(), known=V, check=_shape, aside=False)
    held = _held(st.data, today)
    if held:
        return Switch(*held, source="machine")
    base = card_default(card, today)
    unread = st.status not in ("ok", "missing") and (st.why or _shape(st.data))
    return Switch(base.state, base.until, base.source, f"{st.path} is not read: {unread}" if unread else "")


def days_of(words: list[str]) -> int:
    """The days of a duration: ``3d``, ``3 days``, ``2w``, ``2 weeks``; one day without words."""
    text = " ".join(words).strip()
    m = _SPAN.fullmatch(text) if text else None
    if text and not m:
        raise PushbackError(f"{text!r} is no duration: 1d, 3 days, 2w, 2 weeks (a day without one)")
    n = int(m[1]) * (7 if m[2].lower().startswith("w") else 1) if m else 1
    if not 1 <= n <= MAX_DAYS:
        raise PushbackError(f"a snooze lasts 1 to {MAX_DAYS} days; brain owner pushback off holds until on")
    return n


def after(card: dict, now: Switch) -> Switch | None:
    """The card's default on the day that follows the snooze ``now``; None when ``now`` is no snooze."""
    return card_default(card, date.fromisoformat(now.until) + timedelta(days=1)) if now.until else None


def switch(word: str, days: int, card: dict | None, today: date) -> Switch:
    """Write this machine's state and return the one that holds: ``off``; ``snooze`` for ``days`` days, today the
    first; ``on``, which only clears the machine's state when the card's default is ``on`` already. ``card`` None: a
    card whose default cannot be read (it may say off), so ``on`` is held here and the state's note says why. Refused in
    an agent's session, whatever calls it (inline Python, a script)."""
    marker = gestures.agent_session()
    if marker:
        raise PushbackError(f"the push-back's switch is the owner's: refused in an agent's session ({marker} is set)")
    if word == "snooze":
        new = {"state": SNOOZED, "until": (today + timedelta(days=days - 1)).isoformat()}
    elif word == ON and card is not None and card_default(card, today).state == ON:
        new = {}
    else:
        new = {"state": word}
    st = stateio.load(state_file(), known=V, check=_shape)
    kept = {k: v for k, v in st.data.items() if k not in KEYS}
    try:
        stateio.save(st, {**kept, **new, "at": transcript.iso(faults.now())})
    except stateio.StateError as exc:   # it ends with « nothing written », which the command says itself
        raise PushbackError(re.sub(r"[;:] nothing written$", "", str(exc))) from exc
    except OSError as exc:   # no permission, a full disk: the state is as it was
        raise PushbackError(f"{st.path} cannot be written ({exc.strerror or type(exc).__name__})") from exc
    if card is None:
        return replace(current({}, today), note=f"{owner.CARD} says no default that can be read (brain owner check)")
    return current(card, today)

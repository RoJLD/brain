"""An open alert whose message brain.notify's throttle held back (wi-brain-alerts-reopened-throttled).

The throttle holds a message back when the same key left at the same level less than ``throttle`` minutes ago. Two
alerts meet it: one that closed and is open again, whose last message says « resolved » or nothing of it, and one that
never closed, whose level fell and rose again. The pass sends the first once the throttle is over (``sent`` stays
``throttled`` until then, tried again by each pass as a failed send is); the second only when the last message about it
said a lower level.
"""

from __future__ import annotations

from datetime import datetime
from typing import Mapping

from . import notify

SOURCE = "alerts"   # the pass's own messages in the notify audit
TOLD = ("delivered", "held")   # the owner has it, or will at the end of the quiet: its « resolved » is due
RANK = {level: i for i, level in enumerate(notify.LEVELS)}


def last_level(project: str, key: str, now: datetime) -> str:
    """The level of the last message the pass sent about the alert ``key``, '' when none is in the audit's two months."""
    return next((str(line.get("level")) for line in reversed(notify.history(now)) if isinstance(line, dict)
                 and (line.get("project"), line.get("key"), line.get("source"), line.get("outcome"))
                 == (project, key, SOURCE, "sent")), "")


def held_back(project: str, alert: Mapping, was: Mapping, now: datetime) -> dict:
    """What the state keeps of ``alert``, a message of which was just throttled; ``was``: what the last pass left of it
    ({}: it was closed). An alert whose opening was told did not close since: its « resolved » is still due, so ``sent``
    stays as it is. Its rise was told already, or it keeps the level it was told at, and the next pass finds it risen
    again. (One told by a quiet's sum-up has no message of its own in the audit: the last one there is older.)"""
    if was.get("sent") not in TOLD or was.get("level") not in RANK:   # the second: another tool's state
        return {"sent": "throttled"}
    if was["sent"] == "delivered" and RANK.get(last_level(project, alert["key"], now), -1) >= RANK[alert["level"]]:
        return {"sent": "delivered"}
    return {"sent": was["sent"], "level": was["level"]}

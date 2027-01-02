"""A session's workflow runs, read from what Claude Code leaves beside its transcript (wi-brain-tui-workflows; zero
token): ``<transcript>/subagents/workflows/<run>/`` holds the run's ``journal.jsonl`` (a ``started`` record per agent,
with its label and phase, then its ``result``) and one transcript per agent.

:class:`Reader` keeps what it read between two calls: a transcript that grew is read from where it stopped, so a cockpit
may ask at each of its ticks. What is not in those files is not said: an agent without a ``result`` is running while its
transcript moves, and ``stale`` once nothing was written for ``STALE_S``; the format is Claude Code's own, so a record
this reader does not know is passed over.

What a run wrote is counted from the commands its agents ran (``gh pr create``, ``gh pr comment``, ``git push``...): what
they asked for, not what GitHub accepted.
"""

from __future__ import annotations

import json
import re
import time
from collections import Counter
from pathlib import Path

from . import transcript

STALE_S = 15 * 60
WROTE = {"PR": re.compile(r"\bgh\s+pr\s+create\b"), "comment": re.compile(r"\bgh\s+(?:pr|issue)\s+(?:comment|review)\b"),
         "merge": re.compile(r"\bgh\s+pr\s+merge\b"), "push": re.compile(r"\bgit\s+(?:-C\s+\S+\s+)?push\b")}


def _records(path: Path, start: int = 0) -> tuple[list[dict], int]:
    """(the whole JSON lines of ``path`` after the byte ``start``, the byte after the last one)."""
    try:
        with open(path, "rb") as f:
            f.seek(start)
            data = f.read()
    except OSError:
        return [], start
    end = data.rfind(b"\n") + 1
    out = []
    for raw in data[:end].splitlines():
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out, start + end


class Reader:
    """The runs of any session, each file read once per change."""

    def __init__(self) -> None:
        self.files: dict[str, dict] = {}    # an agent's transcript -> {at, tokens by message, wrote, info}

    def _agent(self, f: Path, journal: dict) -> dict:
        try:
            st = f.stat()
        except OSError:
            return {}
        kept = self.files.get(str(f))
        if kept is None or st.st_size < kept["at"]:   # new, or written again from its start
            kept = self.files[str(f)] = {"at": 0, "tokens": {}, "wrote": Counter(),
                                         "info": transcript.agent_info(f, journal)}
        if st.st_size > kept["at"]:
            records, kept["at"] = _records(f, kept["at"])
            for r in records:
                _count(r, kept)
        return {**kept["info"], "tokens": sum(kept["tokens"].values()), "wrote": dict(kept["wrote"]),
                "written": st.st_mtime}

    def runs(self, main: Path, now: float | None = None) -> list[dict]:
        """The runs launched by the session whose transcript is ``main``, the last written first: ``{run, state, agents,
        done, tokens, wrote, written, phases: [{phase, agents, done}], members: [{id, label, phase, state, tokens}]}``."""
        now = time.time() if now is None else now
        folder = main.with_suffix("") / "subagents" / "workflows"
        try:
            found = [d for d in folder.iterdir() if d.is_dir()] if folder.is_dir() else []
        except OSError:
            return []
        out = [r for d in found if (r := self._run(d, now))]
        return sorted(out, key=lambda r: (-r["written"], r["run"]))

    def _run(self, folder: Path, now: float) -> dict | None:
        records, _ = _records(folder / "journal.jsonl")
        started = [str(r["agentId"]) for r in records if r.get("type") == "started" and r.get("agentId")]
        done = {str(r["agentId"]) for r in records if r.get("type") == "result" and r.get("agentId")}
        names = {str(r["agentId"]): r for r in records if r.get("type") == "started" and r.get("agentId")}
        cache: dict = {}
        members, seen = [], set()
        for f in sorted(folder.glob("agent-*.jsonl")):
            a = self._agent(f, cache)
            if a:
                seen.add(a["id"])
                members.append({**a, "state": "done" if a["id"] in done else _moving(a["written"], now)})
        members += [{"id": x, "label": str(names[x].get("label") or ""), "phase": str(names[x].get("phase") or ""),
                     "state": "done" if x in done else "running", "tokens": 0, "wrote": {}, "written": 0.0}
                    for x in dict.fromkeys(started) if x not in seen]
        if not members:
            return None
        written = max(m["written"] for m in members)
        left = [m for m in members if m["state"] != "done"]
        wrote: Counter = Counter()
        for m in members:
            wrote.update(m["wrote"])
        return {"run": folder.name, "state": "done" if not left else _moving(written, now) if written else "running",
                "agents": len(members), "done": len(members) - len(left), "tokens": sum(m["tokens"] for m in members),
                "wrote": dict(sorted(wrote.items())), "written": written, "phases": _phases(members),
                "members": [{k: m[k] for k in ("id", "label", "phase", "state", "tokens")} for m in members]}


def _moving(written: float, now: float) -> str:
    return "stale" if now - written > STALE_S else "running"


def _count(rec: dict, kept: dict) -> None:
    """One record's tokens (a message written several times counts once, as last written) and what it asked to write."""
    msg = rec.get("message")
    if rec.get("type") != "assistant" or not isinstance(msg, dict):
        return
    if isinstance(msg.get("usage"), dict):
        part = transcript._usage_tokens(msg["usage"])
        kept["tokens"][str(msg.get("id") or rec.get("uuid") or len(kept["tokens"]))] = sum(
            part.get(k, 0) for k in ("input", "output", "cache_read", "cache_write"))
    for b in msg.get("content") if isinstance(msg.get("content"), list) else []:
        command = (b.get("input") or {}).get("command") if isinstance(b, dict) and b.get("type") == "tool_use" else None
        if isinstance(command, str):
            kept["wrote"].update({what: n for what, rx in WROTE.items() if (n := len(rx.findall(command)))})


def _phases(members: list[dict]) -> list[dict]:
    out: dict[str, dict] = {}
    for m in members:
        p = out.setdefault(m["phase"] or "-", {"phase": m["phase"] or "-", "agents": 0, "done": 0})
        p["agents"] += 1
        p["done"] += m["state"] == "done"
    return list(out.values())


def wrote_text(run: dict) -> str:
    """``2 PRs, 1 push``: '' when its agents asked for nothing."""
    return ", ".join(f"{n} {what}{'s' if n > 1 and what != 'push' else 'es' if n > 1 else ''}"
                     for what, n in run["wrote"].items())

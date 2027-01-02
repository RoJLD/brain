"""The last audit of each project, kept so that ``brain status`` prints in seconds (wi-brain-tui-first-paint): what
``brain.status.audit_of`` measured, in ``<BRAIN_HOME>/cache/audit/<project>.json``, with its time and the commit of each repo
it read. Written by ``brain status``,
``brain audit`` of a whole project and the cockpit's probe; ``brain status`` reads it, and says its time, while every repo is
at the same commit, the graph's files and the engine are the same and it is less than a day old; else, or with ``--fresh``,
it measures. A cache: deleting it loses nothing."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from . import paths, projects, stateio

V = 1
MAX_S = 86400
SAFE = re.compile(r"[^a-z0-9._-]+")


def file_of(project: str) -> Path:
    return paths.brain_home() / "cache" / "audit" / f"{SAFE.sub('-', project.lower()) or '_'}.json"


def heads(p: projects.Project) -> dict[str, str]:
    """{repo: the commit its audit reads}; a repo that is not read has none, and its audit is measured."""
    from . import inventory
    out = {}
    for c in projects.repos_of(p, audit=True):
        try:
            out[c.name] = inventory.git(c.path, "rev-parse", inventory.reading_ref(c.path)[0]).strip()
        except Exception:  # noqa: BLE001 - no commit to compare: not served from the cache
            out[c.name] = ""
    return out


def _made_of(p: projects.Project) -> list:
    """What else an audit depends on: the engine, whose rules change, and the graph's files."""
    from . import __version__, cockpit
    files = [f for s in p.stores for sub in ("nodes", "edges") for f in cockpit._files(s / sub)]
    return [__version__, json.loads(json.dumps(cockpit.signature(files), default=str))]


def write(p: projects.Project, measured: dict, now: datetime | None = None) -> None:
    """Keep what was measured; an error is not kept, and a write that fails changes nothing."""
    if "counts" not in measured:
        return
    at = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        stateio.write_atomic(file_of(p.name), json.dumps({"v": V, "at": at, "root": str(p.root), "heads": heads(p),
                                                          "made_of": _made_of(p),
                                                          "audit": measured}, ensure_ascii=False, sort_keys=True) + "\n")
    except (OSError, ValueError, projects.RepoError):
        pass


def read(p: projects.Project, now: datetime | None = None) -> dict | None:
    """The kept audit with ``at``, its time; None when it must be measured."""
    got = stateio.load(file_of(p.name), known=V, aside=False)
    if got.status != "ok" or got.data.get("root") != str(p.root) or "counts" not in (got.data.get("audit") or {}):
        return None
    try:
        at = datetime.strptime(str(got.data.get("at")), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        same = heads(p) == got.data.get("heads") and _made_of(p) == got.data.get("made_of")
    except (ValueError, projects.RepoError):
        return None
    age = ((now or datetime.now(timezone.utc)) - at).total_seconds()
    if not same or not all(got.data["heads"].values()) or not 0 <= age <= MAX_S:
        return None
    return {**got.data["audit"], "at": got.data["at"]}

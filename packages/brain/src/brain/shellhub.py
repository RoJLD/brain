"""shell-hub's sessions and coding agents in the cockpit: a plugin (brain.plugins, brain.plugin_panels) for the project
that says so in projects.yaml, and nothing for the others::

    shell-hub: {root: ../shell-hub, title: One hub for every shell, plugin: "brain.shellhub:main"}

shell-hub (https://github.com/RoJLD/shell-hub) is a tool of its own, with its own versions: nothing of it is imported
here. Its ``hub`` command, found on the PATH, is asked for ``hub sessions --json`` and ``hub agents --json``, which
only read. It lives in this package, not in shell-hub's, because ``brain update`` makes a new venv for each version: a
plugin installed by hand in the old one would be gone.

``brain shell-hub <words>`` runs ``hub <words>`` in the same terminal.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

TIMEOUT = 30.0   # seconds: hub asks Claude Code, which takes a second or two to start
STATES = {"waiting": "detached"}   # hub's word for a session no window shows; « waiting » is an agent's, for its owner

COCKPIT = {
    "v": 1,
    "panels": {
        "agents": {
            "title": {"en": "Coding agents", "fr": "Agents"},
            "read": "brain.shellhub:agents",
            "columns": [{"key": "asks", "title": "Asks for"}, {"key": "state", "title": "State"},
                        {"key": "name", "title": "Name"}, {"key": "where", "title": "Where"},
                        {"key": "since", "title": "Since"}, {"key": "reach", "title": "Reach it with"}],
            "sorts": ["asks", "state", "since", "where", "name"],   # an empty value is last: who asks comes first
            "filters": {"state": ["waiting", "failed", "working", "done", "idle", "stopped"]},
            "id": "key",
            "help": "The Claude Code agents of this machine, those that wait for an answer first.",
        },
        "sessions": {
            "title": {"en": "Shell sessions", "fr": "Sessions de shell"},
            "read": "brain.shellhub:sessions",
            "columns": [{"key": "name", "title": "Name"}, {"key": "state", "title": "State"},
                        {"key": "item", "title": "Item"}, {"key": "waits", "title": "Waits on you"},
                        {"key": "where", "title": "Where"}, {"key": "shell", "title": "Shell"},
                        {"key": "since", "title": "Since"}, {"key": "reach", "title": "Reach it with"}],
            "sorts": ["name", "state", "item", "waits", "since", "where"],
            "filters": {"state": ["open", "detached", "stopped", "error"]},
            "id": "name",
            "help": "The shells hub keeps on this Windows machine, and those it opened on a server: open (a window "
                    "shows it), detached (it runs without one), stopped (a restart or a cut connection ended it). Each with "
                    "the item it is for and what waits for its owner on it (hub sessions lot NAME says it whole).",
        },
    },
    "tabs": [{"id": "shells", "label": {"en": "Shells", "fr": "Shells"}, "panels": ["agents", "sessions"],
              "question": {"en": "What runs in my shells, and which agent waits for me?",
                           "fr": "Qu'est-ce qui tourne dans mes shells, et quel agent m'attend ?"}}],
}


class HubError(Exception):
    """hub is not there, is too old, or could not answer."""


def _hub() -> str:
    found = shutil.which("hub")
    if not found:
        raise HubError("the hub command is not on the PATH: install shell-hub, https://github.com/RoJLD/shell-hub")
    return found


def _ask(*words: str) -> list[dict]:
    """What ``hub <words> --json`` lists."""
    from .engineclone import bounded
    said = f"hub {' '.join(words)} --json"
    try:
        done = bounded([_hub(), *words, "--json"], timeout=TIMEOUT, stdin=subprocess.DEVNULL, encoding="utf-8",
                       errors="replace", cwd=Path.home())   # the same list from everywhere: no project has a say in it
    except subprocess.TimeoutExpired:
        raise HubError(f"{said} did not answer in {TIMEOUT:g} s") from None
    if done.returncode:
        why = done.stderr.strip()
        if why.startswith("hub: "):   # its own errors; anything else is the usage of a hub without this command
            raise HubError(f"{said}: {why.splitlines()[0][5:]}")
        raise HubError(f"{said} failed (exit {done.returncode}): a version up to 0.8.0 does not have it (hub update)")
    try:
        found = json.loads(done.stdout)
    except ValueError:
        found = None
    if not isinstance(found, list):
        raise HubError(f"{said} did not answer with a list: is this hub shell-hub's?")
    return [r for r in found if isinstance(r, dict)]


def _since(started) -> str:
    """In local time, written so that the text sorts as the time does."""
    try:
        return datetime.fromtimestamp(started).strftime("%Y-%m-%d %H:%M") if started else ""
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def _item(lot) -> dict:
    """The item a session is for and what waits on it, in flat values; a hub before this key gives none."""
    lot = lot if isinstance(lot, dict) else {}
    pending = lot.get("pending")
    titles = [str(p.get("title") or p.get("id") or "") for p in pending if isinstance(p, dict)
              ] if isinstance(pending, list) else []
    more = f" (+{len(titles) - 1})" if len(titles) > 1 else ""
    return {"lot": lot.get("ref") or "", "item": lot.get("id") or "", "waits": titles[0] + more if titles else ""}


def sessions(root: Path) -> list[dict]:
    out = []
    for r in _ask("sessions"):
        name, state = r.get("name"), r.get("state")
        out.append({**r, **_item(r.get("lot")), "state": STATES.get(state, state), "where": r.get("host") or r.get("folder"),
                    "since": _since(r.get("started")), "reach": f"hub sessions open {name}" if name else ""})
    return out


def agents(root: Path) -> list[dict]:
    out = []
    for r in _ask("agents"):
        reach = (f"hub sessions open {r['session']}" if r.get("session")
                 else f"claude attach {r['id']}" if r.get("id") else "")   # neither: it is in its own terminal
        asks = (r.get("waiting_for") or "an answer") if r.get("state") == "waiting" else ""
        out.append({**r, "asks": asks, "where": r.get("project") or r.get("folder"),
                    "since": _since(r.get("started")), "reach": reach})
    return out


def main(argv: list[str]) -> int:
    try:
        return subprocess.call([_hub(), *argv])
    except HubError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 2

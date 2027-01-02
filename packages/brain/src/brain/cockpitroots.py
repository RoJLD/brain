"""The cockpit of a member of several brains (wi-brain-cockpit-multi-root; docs/cockpit.md): the other brains a person
belongs to, beside their own in the scope selector, one shown at a time.

They are named on this machine only: ``settings.brains`` in tui.json, ``[{path, person}]``, or ``brain tui --brain
PATH[=PERSON]`` for one launch. ``person`` is the member's id in that brain's members.yaml, whose grants say what they may do there
(brain.access, read only): without it, or without a grant, the brain is shown to read. A mount of one's own brain stays
what it was, counted and never read into (brain.scopes): only a path given here is opened.

Each is a cockpit of its own process, whose environment names that brain alone, so that nothing of one is read for the
other; picking one's own again leaves it. What is chosen there is not remembered.

Nothing of it runs either: its declared dependency probes and its projects' plugins are left out, and nothing measured there
is kept on this machine.

An action acts for its own brain, from a terminal of that brain: the cockpit shows the exact command and never runs it for
another brain, whatever the grade.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from . import access, boards, config, graph, identity, paths, projects

NEXT = paths.SHOWN   # BRAIN_TUI_NEXT, set in the cockpit of another brain: the file that takes what its selector picked
NAMES = ("CLAUDE_BRAIN_DIR", "BRAIN_CONFIG", "BRAIN_PROJECTS", "BRAIN_SCOPES", "BRAIN_PERMISSIONS", "BRAIN_ROOT", "BRAIN_PERSONAL")


@dataclass(frozen=True)
class Root:
    path: str
    person: str = ""


def saved(given) -> list[dict]:
    """tui.json's list, what it can read of it."""
    out = []
    for x in given if isinstance(given, list) else []:
        x = {"path": x} if isinstance(x, str) else x
        if isinstance(x, dict) and isinstance(x.get("path"), str) and x["path"].strip():
            out.append({"path": x["path"], **({"person": str(x["person"])} if x.get("person") else {})})
    return out


def of_flags(given: list[str]) -> list[dict]:
    """``--brain PATH[=PERSON]``, its path from this folder made whole: it is remembered, and read from others."""
    out = []
    for text in given:
        path, _, person = text.partition("=")
        out.append({"path": _full(path), **({"person": person} if person else {})})
    return out


def roots(given: list[dict], home: Path | None) -> list[Root]:
    """The other brains, each once, this one left out."""
    at, out = _full(home) if home else "", []
    for x in saved(given):
        r = Root(_full(x["path"]), x.get("person", ""))
        if r.path != at and r.path not in [o.path for o in out]:
            out.append(r)
    return out


def _full(path: str | Path) -> str:
    return Path(path).expanduser().resolve().as_posix()


def rights(r: Root) -> tuple[str, str]:
    """(the member's highest grade in that brain, on any node of it; what to say of it)."""
    f = Path(r.path) / identity.FILE
    if not f.is_file():
        return "", "read only: it has no members.yaml"
    if not r.person:
        return "", "read only: no member named for you (--brain PATH=PERSON)"
    try:
        data = identity.plain(graph.load_yaml_file(f))
        today = date.today().isoformat()
        mine = [g.grade for g in access._of(data, r.person, access.memberships_of(r.person, data)) if g.active(today)]
    except Exception as exc:  # noqa: BLE001 - said on the brain's line
        return "", f"read only: its members.yaml cannot be read ({type(exc).__name__})"
    best = access._highest([g for g in mine if g in access.GRADES])
    return best, f"{best} as {r.person}" if best else f"read only: {r.person} has no grant there"


def brief(r: Root) -> dict:
    """{path, name, projects, grade, said, error}: a brain's line in the selector, from its own files; one that cannot be
    read says why."""
    out = {"path": r.path, "name": Path(r.path).name, "projects": 0, "grade": "", "said": "", "error": ""}
    if not (Path(r.path) / config.FILE).is_file():
        return {**out, "error": "no config.json of a brain there"}
    reg = Path(r.path) / projects.REGISTRY
    if not reg.is_file():
        return {**out, "error": f"no {projects.REGISTRY} there: nothing to show"}
    try:
        out["projects"] = len(graph.load_yaml_file(reg) or {})
    except Exception as exc:  # noqa: BLE001 - its own line says it, the other brains stay
        return {**out, "error": f"{projects.REGISTRY}: {type(exc).__name__}"}
    out["grade"], out["said"] = rights(r)
    return out


def nodes(briefs: list[dict], home: str) -> list[dict]:
    """The selector's top nodes for the other brains; ``home``: the path of one's own, when another is shown."""
    out = [boards.node("brain:", "brain", "Your brain", id="", chosen=True, style="head")] if home else []
    for b in briefs:
        n = b["projects"]
        words = [f"Brain {b['name']}", b["error"] or f"{n} project{'s' if n != 1 else ''}", b["said"]]
        out.append(boards.node(f"brain:{b['path']}", "brain", "  ".join(w for w in words if w), id=b["path"],
                               chosen=not b["error"], style="dim" if b["error"] else "head"))
    return out


# --- one shown at a time: a cockpit of its own process, whose environment names that brain alone ---

def away() -> str:
    """The brain this cockpit shows instead of the owner's own, '' when it is the owner's."""
    return paths.other_brain()


def environment(path: str, answer: Path) -> dict[str, str]:
    """A child's environment: every variable that names a brain's file left out, and ``path`` its personal brain."""
    env = {k: v for k, v in os.environ.items() if k not in NAMES}
    return {**env, "BRAIN_PERSONAL": path, NEXT: str(answer)}


def show(path: str, flags: list[str]) -> tuple[int, str | None]:
    """The cockpit of the brain at ``path`` until it is left: (its exit code, the brain picked in it: a path, '' one's own,
    None when it was quit)."""
    with tempfile.TemporaryDirectory(prefix="brain-tui-") as d:
        answer = Path(d) / "next"
        code = subprocess.call([sys.executable, "-m", "brain", "--root", path, "tui", "--all", *flags],
                               env=environment(path, answer))
        return code, answer.read_text(encoding="utf-8") if answer.is_file() else None


def leave(path: str) -> None:
    """In the cockpit of another brain: what was picked, told to the one that started it."""
    Path(os.environ[NEXT]).write_text(path, encoding="utf-8")


def refused(path: str) -> str:
    """Why an action is not run from a cockpit that shows another brain."""
    return f"this is the brain at {path}: run the command shown from a terminal of that brain"

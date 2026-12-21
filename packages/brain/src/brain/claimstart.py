"""The claim taken by the work's start (wi-brain-no-double-work, its second layer; spec-brain-multi-seat § 3.2): a
session's first prompt claims the item its task names, with claims on (brain.claims.mode), so that a lot started from
a hand-written brief, which never runs ``brain claim``, holds its item too. Run by the UserPromptSubmit hook
(brain.midsession, judged once per session); zero token, git only.

**Why the first prompt.** It is the one start every lot passes, with no model in the loop: ``brain brief`` runs in
the coordinator (another session) and not at all for a hand-written brief; SessionStart comes before the task; the
worktree's folder and branch are the app's, and name no item (#490's branch built two).

**What it claims.** The item of a lot's task (:func:`task_of`), and only a lot's: a session another session
started (the app's side-session prompt, « Background (from the session that started this one) » then « Task: », or
its ``CLAUDE_CODE_CHILD_SESSION``), or a prompt that is a brief ``brain brief`` wrote (« # Brief — wi-x »). The item is
the first ``wi-`` id of the task's first paragraph that names an id (a greeting before it skipped; a spec named
before it skipped; never an id followed by ``*``, a glob); none when that paragraph gives the session a coordinator's
role (« you are the coordinator », « tu es le coordinateur »: it hands items out) or asks for a review (« review »,
« audit », « verify » first: a reviewer builds nothing). A session the owner starts by hand claims nothing here: the
third layer (brain.sameitem) is its net. The item must be open (not done nor dropped) in the graph of the project of
the session's folder, as ``brain claim`` reads it there, and the session's transcript must hold no turn yet
(brain.succession.first_prompt; no transcript: nothing, fail closed): a session forked or handed over from another
claims nothing (its predecessor's claim, of the same seat, is released by name, ``brain claim ITEM --release``, then
taken again), and one cleared (``/clear``, a new session id) is told its item is held by its former self, which the
same two commands settle. Claimed as ``brain claim``
claims (brain.claims.take): this seat, this session (the payload's ``session_id``), its folder's branch, the note
:data:`NOTE`; its git calls bounded by :data:`BUDGET` seconds in all, since the prompt waits (midsession.sh's
timeout is 10 s). The Stop hook renews it; ``brain claim --release`` or the merge that closes the item releases it.

**What the session is told**, one line: claimed; held by another worker (named: do not build it); or not taken (why,
and the ``brain claim`` line to run). Nothing when claims are off or nothing was to claim.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from pathlib import Path

from . import claims

BUDGET = 6.5   # seconds, all the git calls of the claim: it holds the prompt (midsession.sh's 10 s)
NOTE = "taken at the session's first prompt"
ITEM = re.compile(r"wi-[a-z0-9]+(?:-[a-z0-9]+)*")
SID = re.compile(r"[A-Za-z0-9._-]{1,128}")
BRIEF = re.compile(r"\s*# Brief\s+\S\s+(wi-[a-z0-9]+(?:-[a-z0-9]+)*)\s*\n")   # brain brief's first line
ROLE = re.compile(r"(?i)\b(?:you are|you're|you will be|tu es|tu seras|vous êtes|act as)\b[^.\n]{0,60}?\bcoordinat")
REVIEW = re.compile(r"(?i)^\W*(?:review|re-review|audit|verify|relis|relire|vérifie|verifie)\b")


def task_of(prompt: str, env=None) -> str:
    """The work item a lot's first prompt gives it, '' for none (see the module's « What it claims »): a brief's own
    item; else, in a session another session started, the first ``wi-`` id of the first paragraph of its task that
    names an id, unless that paragraph makes it a coordinator or a reviewer."""
    text = str(prompt or "")
    m = BRIEF.match(text)
    if m:
        return m.group(1)
    task = _lot_task(text, env)
    return "" if task is None else _first_item(task)


def _lot_task(text: str, env=None) -> str | None:
    """The task of a session another session started (after the side-session prompt's « Task: », else the whole
    prompt of one the app marks a child), None for a session the owner started by hand: not a lot."""
    import os

    from . import sessions, usage
    if usage._SIDE in text and "\nTask:" in text:
        return text.split("\nTask:", 1)[1]
    child = str((os.environ if env is None else env).get(sessions.CHILD_ENV) or "").strip()
    return text if child not in ("", "0") else None


def _first_item(task: str) -> str:
    """The first ``wi-`` id of the first paragraph of ``task`` that names an id (no glob), '' when that paragraph
    makes the session a coordinator or a reviewer."""
    from . import usage
    for para in re.split(r"\n[ \t]*\n", task):
        ids = [x.group(0) for x in usage._ID_RE.finditer(para) if not para[x.end():].startswith(("*", "-*"))]
        if ids:
            return "" if ROLE.search(para) or REVIEW.match(para) else next((i for i in ids if ITEM.fullmatch(i)), "")
    return ""


def node_of(store: Path, item: str) -> dict | None:
    """The node ``item`` of the graph store ``store``: its own file (``nodes/<item>.yaml``) when there is one, else
    the store's index (brain.graph.node_index); None when the store holds no such node."""
    from . import graph
    f = Path(store) / "nodes" / f"{item}.yaml"
    rows = graph.load_yaml_file(f) if f.is_file() else None
    hit = next((n for n in rows if isinstance(n, dict) and n.get("id") == item), None) \
        if isinstance(rows, list) else None
    if hit is not None:
        return hit
    got = graph.node_index(Path(store)).get(item)
    return got[1] if isinstance(got, tuple) and isinstance(got[1], dict) else None


@dataclass
class Target:
    session: str
    cwd: Path
    item: str
    project: str
    store: Path


def first_item(payload: dict, cfg_data: dict | None = None, env=None) -> tuple[str, str, str] | None:
    """(session, folder, item) of a first prompt that names its task's item with claims on; None otherwise."""
    from . import config, paths, succession
    sid, cwd, prompt = (str(payload.get(k) or "") for k in ("session_id", "cwd", "prompt"))
    if "wi-" not in prompt or not cwd or not SID.fullmatch(sid):
        return None
    if claims.mode(config.load().data if cfg_data is None else cfg_data)[0] == "off":
        return None
    item = task_of(prompt, env)
    transcript = paths.find_transcript(sid) if item else None
    return (sid, cwd, item) if transcript is not None and succession.first_prompt(transcript) else None


def target(payload: dict, cfg_data: dict | None = None, env=None) -> Target | None:
    """What the first prompt of ``payload`` claims, None for nothing (claims off, no item, not the first prompt, an
    item the project's graph does not hold open)."""
    from . import projects, resume, standards
    got = first_item(payload, cfg_data, env)
    if got is None:
        return None
    sid, cwd, item = got
    p = standards.project_of_repo(Path(cwd)) or resume.project_for(Path(cwd))   # as brain claim reads it there
    for store in (s for s in projects.stores_of(p) if s.is_dir()):
        node = node_of(store, item)
        if node is not None:
            open_ = node.get("type", "WorkItem") == "WorkItem" and node.get("status") not in claims.CLOSED
            return Target(sid, Path(cwd), item, p.name, store) if open_ else None
    return None


def take(t: Target, env=None) -> str:
    """The claim of ``t`` taken (brain.claims.take), within :data:`BUDGET`: the line said to the session."""
    seat = ""
    try:
        seat = claims.my_seat(env)
        end = time.monotonic() + BUDGET
        st = claims.planning_store(t.store, "origin", timeout=BUDGET, deadline=end)
        r = claims.git(t.cwd, "rev-parse", "--abbrev-ref", "HEAD", timeout=max(end - time.monotonic(), 0.1))
        branch = r.stdout.strip() if r.returncode == 0 and r.stdout.strip() != "HEAD" else ""
        c, = claims.take(st, t.project, [t.item], seat=seat, session=t.session, branch=branch, note=NOTE)
    except claims.ClaimError as exc:
        return held_line(t.project, t.item, str(exc), seat) if exc.code == 1 else not_taken(t, str(exc))
    except (OSError, ValueError) as exc:
        return not_taken(t, f"{type(exc).__name__}: {exc}")
    return (f"Brain: claimed {c.project}/{t.item} for this session (its task's item; claims are on), until "
            f"{c.lease_until}, renewed while it works; `brain claim {t.item} --lot <lot>` adds the lot, `brain claim "
            f"{t.item} --release` lets it go, the merge that closes it releases it.")


def at_start(payload: dict, env=None, cfg_data: dict | None = None) -> str:
    """The claim of a session's first prompt (:func:`target`, then :func:`take`): the line said to the session, ''
    when nothing was to claim. An unexpected error raises: the hook logs it (brain.midsession)."""
    t = target(payload, cfg_data, env)
    return take(t, env) if t else ""


def not_taken(t: Target, why: str) -> str:
    return (f"Brain: the claim of {t.project}/{t.item}, this session's task, was not taken ({why}). Claims are on: "
            f"take it before building it, `brain claim {t.item} --lot <lot>`, or ask who started this session.")


def held_line(project: str, item: str, why: str, seat: str = "") -> str:
    """What a session whose task's item another worker holds is told: not to build it, and how the holder is found."""
    same = f" If the holder is a session of this seat (`{seat}`) this one takes over from, `brain claim {item} " \
           f"--release` releases it (a seat's session may release its claims by name), then `brain claim {item}`." \
        if seat and seat in why else ""
    return (f"Brain: {project}/{item}, this session's task, is held by another worker ({why}). Do not build it: two "
            f"machines on one item lose a lot. Tell whoever started this session; `brain claims` names the holder, "
            f"and `brain claim {item} --break` takes down a claim whose lease has run out.{same}")

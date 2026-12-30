"""The coordinator's hand-over, drafted (wi-brain-coordinator-auto-handover): ``brain handover draft`` and the
remote reading of ``brain handover check``. Standard library and brain only, read-only, zero token, no network.

A coordinator hands over at a share of its context (the owner's 60 % mandate of 2026-12-11, or the run mode's
``handover_at`` once config.json sets one: :func:`threshold`). The budget watch says so once at that step
(brain.budget's master's watch); this module drafts the note it then completes, never a blank:

- the mode and the threshold, the context now (the budget watch's state);
- the chain log: of the hand-over notes in ``<BRAIN_HOME>/handover/`` the session and its ancestors wrote (a note's
  first app id is its writer's), the last written that holds ``- UPDATE`` lines, and its last ones; the
  predecessor's own note;
- the live children (brain.sessions' tree: the app's files, else the ledger's SessionStart events and the briefs, so
  it reads on a host whose app runs on another machine), each with both ids, its state, its items, its PRs and what
  it waits on (its report), and the stalled ones (brain.childwatch);
- the PRs (the children's and its own report's) and what waits on the owner (a blocked report), then the sections
  only the coordinator can write (``TODO``).

The successor is then proposed as a card (start_session, initiation ``own_initiative``, the brief ``brain handover
write --successor`` leaves beside the note as its prompt): the desktop app starts a session only in a turn the owner
typed. The other way is the owner's: a scheduled task they create, which the note is offered to (``--successor-task``,
brain.handoverclaim, wi-brain-unattended-successor-start), once its test run has passed.

:func:`remote_check` is ``brain handover check`` where the app's files are not on this machine (a host the app drives
from another one): the guard's conditions cannot be read there, but the session's children and its
predecessor's are, from the same tree and brain.childwatch: only the app's archive flag counts as archived, so
every child blocks there, one whose SessionEnd the ledger holds included (the app resumes an ended session on a
message: whether it is archived is read where the app runs).
"""

from __future__ import annotations

import time
from pathlib import Path

from . import paths, sessions

THRESHOLD = 0.6   # the owner's mandate (2026-12-11): a coordinator hands over at 60 % of its context
THRESHOLD_SOURCE = "the owner's 60 % mandate (2026-12-11)"
UPDATES = 8       # the chain log's last UPDATE lines a draft carries
UPDATE_PREFIX = "- UPDATE "
COPIED = "> "     # before an UPDATE line a draft copies: the note it becomes is not taken for the chain log
UNATTENDED_ITEM = "wi-brain-unattended-successor-start"


def threshold(cfg=None) -> tuple[float, str, str]:
    """(the coordinator's hand-over threshold as a share of its context budget, its source, the mode in force): the
    run mode's ``handover_at`` when config.json sets it (``run_modes.<mode>.handover_at``, or ``night.restart_at``
    for the night), else :data:`THRESHOLD`. The run modes' own default (80 %, the sub-session rule) is a lot's, not
    a coordinator's."""
    from . import config, runmodes
    try:
        m = runmodes.mode(cfg or config.load())
        src = m["sources"]["handover_at"]
    except (OSError, ValueError, TypeError, KeyError, AttributeError):   # unreadable: the owner's mandate
        return THRESHOLD, THRESHOLD_SOURCE, runmodes.CURRENT
    return (m["handover_at"], src, m["name"]) if src != "default" else (THRESHOLD, THRESHOLD_SOURCE, m["name"])


def _first_ids(d: Path) -> dict[str, list[Path]]:
    """{the first app id of a note's opening: its ``*.md``, the newest first} in the hand-over folder (any age)."""
    from . import guards
    out: dict[str, list[tuple[float, Path]]] = {}
    try:
        files = list(d.glob("*.md"))
    except OSError:
        return {}
    for f in files:
        try:
            st = f.lstat()
            if not f.is_file() or f.is_symlink() or st.st_size > guards.HANDOVER_MAX:
                continue
            m = guards.LOCAL_ID.search(f.read_text(encoding="utf-8", errors="replace")[:guards.HANDOVER_HEAD])
        except OSError:
            continue
        if m:
            out.setdefault(m.group(0), []).append((st.st_mtime, f))
    return {h: [f for _, f in sorted(fs, reverse=True)] for h, fs in out.items()}


def ancestors(tree: sessions.Tree, key: str) -> list[str]:
    """The keys from ``key``'s predecessor (Tree.predecessor: a coordinator detached at its hand-over still has one) up
    to its root (a loop cut)."""
    out, seen = [], {key}
    while True:
        p = tree.predecessor(key)
        if not p or p in seen or p not in tree.nodes:
            return out
        out.append(p)
        seen.add(p)
        key = p


def _host(tree: sessions.Tree, key: str) -> str:
    return str(tree.nodes.get(key, {}).get("host_id") or (key if sessions.HOST_RE.match(key) else ""))


def _mtime(f: Path) -> float:
    try:
        return f.stat().st_mtime
    except OSError:
        return 0.0


def chain_log(tree: sessions.Tree, key: str, notes: dict[str, list[Path]]) -> Path | None:
    """The chain log: of the notes the session and its ancestors wrote, the last written that holds an ``- UPDATE``
    line (the log the chain keeps appending to: a chain re-rooted on the way, as one was on 2026-12-10, has
    older roots above it), else the topmost; None without one."""
    mine = [fs for fs in (notes.get(_host(tree, a)) for a in [key, *ancestors(tree, key)]) if fs]
    logs = [f for fs in mine for f in fs if updates(f, 1)]
    return max(logs, key=_mtime) if logs else (mine[-1][0] if mine else None)


def updates(f: Path | None, n: int = UPDATES) -> list[str]:
    """The last ``n`` ``- UPDATE`` lines of note ``f``."""
    if f is None or n <= 0:
        return []
    try:
        text = f.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [ln.rstrip() for ln in text.splitlines() if ln.startswith(UPDATE_PREFIX)][-n:]


def _pr_texts(prs) -> list[str]:
    out = []
    for p in prs or []:
        if isinstance(p, dict) and p.get("number"):
            out.append(f"{p.get('repo') or '?'}#{p['number']}" + (f" ({p['state']})" if p.get("state") else ""))
    return out


def _waits(rep: dict, state: str) -> str:
    """What a blocked report waits on; '' once the session went on since (its question was answered: it works now),
    as brain.budget.kid_state reads it."""
    still = state in ("idle", "ended", "unknown", "archived", rep.get("turn"))
    return str(rep.get("waits_on") or "") if rep.get("blocked") and still else ""


def child_rows(tree: sessions.Tree, key: str, now: float | None = None) -> list[dict]:
    """Each session ``key`` started: {id, session, name, state, live, items, prs, waits, branch, head}; ``live`` is
    brain.sessions.Tree.is_open; ``waits`` what its last report waits on, while that is still so (:func:`_waits`)."""
    out = []
    for k in tree.children.get(key, []):
        n = tree.nodes[k]
        sid = str(n.get("session") or "")
        rep = sessions.read_report(sid) if sid else {}
        state = sessions.state_of(n, tree.ends, now)
        out.append({"id": _host(tree, k), "session": sid, "name": str(n.get("name") or rep.get("name") or ""),
                    "title": str(n.get("title") or "")[:60], "state": state,
                    "live": tree.is_open(k), "items": list(rep.get("items") or [])[:5],
                    "prs": _pr_texts(rep.get("prs")), "waits": _waits(rep, state), "branch": str(rep.get("branch") or ""), "head": str(rep.get("head") or "")[:8]})
    return out


def _context(sid: str) -> dict:
    """{used, budget, pct} from the budget watch's state of ``sid``, {} without one."""
    from . import budget
    st = budget._load(sid) if sid else None
    m = budget.measures(st).get("context") if st and "ctx" in st else None
    return {"used": m["used"], "budget": m["budget"], "pct": round(m["pct"], 1)} if m else {}


def _me(tree: sessions.Tree, host: str | None, env=None) -> str:
    me = sessions.here(env)
    ref = (host or me["host_id"] or me["session"] or "").strip()
    key = tree.key_of(ref)
    if not key:
        from .succession import SuccessionError
        raise SuccessionError(f"{ref or 'this session'} is in no session file nor ledger on this machine: pass --id "
                              "local_<uuid>" if ref else "no session id: pass --id local_<uuid>")
    return key


def _stalled(tree: sessions.Tree, now: float, parents: set[str]) -> list[dict]:
    """brain.childwatch.stalled of ``parents``' children, [] when the probe fails (it never breaks a draft or a
    check; Justified: a read-only probe, as childwatch.safe_stalled, which takes no tree)."""
    from . import childwatch
    try:
        return childwatch.stalled(tree, now, parents=parents)
    except Exception:  # noqa: BLE001 - a read-only probe must not take its readers down
        return []


def _prs_waits(own: dict, live: list[dict]) -> tuple[list[str], list[str]]:
    """(the PRs the session's report and its live children's name, what waits on the owner: a blocked report's)."""
    prs = list(dict.fromkeys([*_pr_texts(own.get("prs")), *(p for c in live for p in c["prs"])]))
    waits = ([f"this session: {own['waits_on']}"] if own.get("blocked") and own.get("waits_on") else []) + \
        [f"{c['name'] or c['id']}: {c['waits']}" for c in live if c["waits"]]
    return prs, waits


def _who(tree: sessions.Tree, key: str) -> tuple[str, str, dict]:
    """(the session's transcript id, its predecessor's app id, else its key, its own report)."""
    sid, pk = str(tree.nodes[key].get("session") or ""), tree.predecessor(key)
    return sid, _host(tree, pk) or pk, sessions.read_report(sid) if sid else {}


def draft(host: str | None = None, *, chain: str | None = None, n: int = UPDATES, now: float | None = None,
          tree: sessions.Tree | None = None, cfg=None, env=None) -> dict:
    """The draft's facts: {id, session, name, mode, threshold, threshold_source, context, chain_log, updates,
    predecessor, predecessor_note, children, stalled, prs, waits}."""
    from . import childwatch, guards
    now = time.time() if now is None else now
    tree = sessions.load(now, fresh=True) if tree is None else tree
    key = _me(tree, host, env)
    sid, parent, own = _who(tree, key)
    notes = _first_ids(paths.brain_home() / guards.HANDOVER_DIR)
    log = Path(chain).expanduser() if chain else chain_log(tree, key, notes)
    kids = child_rows(tree, key, now)
    at, src, mode = threshold(cfg)
    prs, waits = _prs_waits(own, [c for c in kids if c["live"]])
    return {"id": _host(tree, key), "session": sid, "name": str(tree.nodes[key].get("name") or own.get("name") or ""),
            "mode": mode, "threshold": at, "threshold_source": src, "context": _context(sid),
            "chain_log": str(log or ""), "updates": updates(log, n), "predecessor": parent,
            "predecessor_note": str(next(iter(notes.get(parent) or []), "")), "children": kids,
            "stalled": [childwatch.describe(r) for r in _stalled(tree, now, {key})], "prs": prs, "waits": waits}


TODO = "TODO(coordinator)"


def _kid_line(c: dict) -> str:
    bits = [f"app {c['id'] or '-'}, transcript {c['session'] or '-'}", c["state"]]
    bits += [f"items {', '.join(c['items'])}"] if c["items"] else []
    bits += [f"PR {', '.join(c['prs'])}"] if c["prs"] else []
    bits += [f"branch {c['branch']}" + (f" at {c['head']}" if c["head"] else "")] if c["branch"] else []
    bits += [f"waits on {c['waits']}"] if c["waits"] else []
    return f"- {c['name'] or c['title'] or '-'}: " + "; ".join(bits)


def render(d: dict) -> str:
    """The draft as the note's body (Markdown): what the files say, then the ``TODO`` sections only the coordinator
    can write. ``brain handover write --from FILE`` puts its own first line above it."""
    ctx = d["context"]
    ctx_text = (f"{ctx['used'] // 1000}k of {ctx['budget'] // 1000}k ({ctx['pct']:g} %)" if ctx else
                "unknown (no budget watch state)")
    live = [c for c in d["children"] if c["live"]]
    out = [f"# {d['name'] or d['id']} hands over (draft: brain handover draft)", "",
           f"Run mode {d['mode']}: hand-over at {d['threshold'] * 100:g} % of the context ({d['threshold_source']}); "
           f"context now {ctx_text}.",
           f"Chain log: {d['chain_log'] or 'none found (' + TODO + ': name it)'}."
           + (f" Predecessor {d['predecessor']}'s note: {d['predecessor_note']}." if d["predecessor_note"] else ""),
           "", "## Mandate (the owner)", f"- {TODO}: the owner's standing words this chain runs on, carried over.",
           "", f"## Live children ({len(live)} of {len(d['children'])} started)"]
    out += [_kid_line(c) for c in live] or ["- none"]
    if d["stalled"]:
        out += ["", "## Stalled children (brain.childwatch)"] + [f"- {s}" for s in d["stalled"]]
    out += ["", "## PRs the reports name (check their state)"] + ([f"- {p}" for p in d["prs"]] or ["- none named"])
    out += ["", "## Waits on the owner"] + [f"- {w}" for w in d["waits"]] + [
        f"- {TODO}: what else waits on the owner (brain queue), recorded on its item, never only here."]
    if d["updates"]:
        out += ["", f"## The chain log's last {len(d['updates'])} UPDATE lines (copies: the log stays in its own note)"]
        out += [COPIED + u for u in d["updates"]]
    out += ["", "## Left", f"- {TODO}: what the successor does first, and how to resume.", "",
            "## The successor",
            "- brain handover write --from <this file> --successor <name>: the note and its brief beside it.",
            "- Propose it as a card (start_session, initiation own_initiative, the brief as its prompt): the app "
            "starts a session only in a turn the owner typed, so the owner starts it from the card.",
            "- Or, where the owner's scheduled task for successors exists and has passed its test run: add "
            f"--successor-task <its id>, fire it once, the card as the fallback ({UNATTENDED_ITEM}).",
            "- Then brain handover check, brain handover wait --successor <id>, Remote Control on for it, the "
            "children told and detached, Remote Control off on yourself (the coordinator-handover procedure)."]
    return "\n".join(out) + "\n"


ENDED_ADVICE = ("its SessionEnd is in the ledger, but the app resumes a session on a message: whether it is archived "
                "is read only where the app runs; there, archive it once its work is merged and verified, else "
                "detach it")


def _remote_kids(tree: sessions.Tree, key: str, stalled: dict[str, str], now: float, me: str = "") -> list[dict]:
    """:func:`child_rows` as brain.succession.children's verdicts: archived (the app's flag) only, else blocking,
    with the advice and the stalled line when childwatch has one. A SessionEnd in the ledger is no archive: the
    process ended (the app quit, or stopped an idle session), and the app resumes it on a message (brain.sessions.
    alive); what cannot be read here is never a guess (review of #466: an ended child read archived let the check
    advise archiving a predecessor whose child was still open)."""
    from .succession import _child_advice
    out = []
    for c in child_rows(tree, key, now):
        verdict = "archived" if c["state"] == "archived" else "blocking"   # brain.sessions.state_of: the flag
        ended = verdict == "blocking" and (c["state"] == "ended" or not c["live"])
        advice = "" if verdict == "archived" else (
            _child_advice(c["state"], c["waits"]) if c["waits"] or not ended else ENDED_ADVICE)
        row = {"id": c["id"] or c["session"], "name": c["name"], "state": "ended" if ended else c["state"],
               "verdict": verdict, "advice": advice}
        if c["waits"]:
            row["waits"] = c["waits"]
        if stalled.get(c["id"] or c["session"]):
            row["stalled"] = stalled[c["id"] or c["session"]]
        out.append(row)
    return out


def remote_check(host: str | None = None, *, now: float | None = None, tree: sessions.Tree | None = None,
                 env=None) -> dict:
    """``brain handover check`` where the app's files are not on this machine: {id, name, remote, parent, children,
    blocking, parent_children, parent_blocking, why, ok}; ``ok`` is False, the guard's conditions being read only
    where the app runs."""
    from . import childwatch
    now = time.time() if now is None else now
    tree = sessions.load(now, fresh=True) if tree is None else tree
    key = _me(tree, host, env)
    parent = tree.nodes[key].get("parent_key") or ""
    rows = _stalled(tree, now, {key, parent} - {""})
    stalled = {r["host_id"] or r["session"]: childwatch.describe(r) for r in rows}
    kids = _remote_kids(tree, key, stalled, now)
    pkids = _remote_kids(tree, parent, stalled, now) if parent else []
    return {"id": _host(tree, key) or key, "name": str(tree.nodes[key].get("name") or ""), "remote": True,
            "parent": _host(tree, parent) or parent, "children": kids,
            "blocking": [c["id"] for c in kids if c["verdict"] == "blocking"], "parent_children": pkids,
            "parent_blocking": [c["id"] for c in pkids if c["verdict"] == "blocking"],
            "why": "the desktop app's session files are not on this machine: the guard's conditions are read where "
                   "the app runs (brain handover check there); the children below come from the ledger and the "
                   "briefs", "ok": False}


def remote_lines(r: dict) -> list[str]:
    """:func:`remote_check` for a person."""
    def rows(kids):
        return [f"             - {c['id']} ({c['name'] or 'no name'}{', this session' * (c['id'] == r['id'])}): "
                f"{c['verdict']}"
                + (f" ({c['state']}): {c['advice']}" if c["verdict"] == "blocking" else "")
                + (f"; {c['stalled']}" if c.get("stalled") else "") for c in kids]
    out = [f"session      {r['id']} ({r['name'] or 'no name'}): read from the ledger and the briefs",
           f"conditions   unknown here: {r['why']}"]
    out += [f"children     {len(r['blocking'])} of {len(r['children'])} blocking" if r["children"] else
            "children     none (no session it started)"] + rows(r["children"])
    if r["parent"]:
        out += [f"predecessor  {r['parent']}: {len(r['parent_blocking'])} of its {len(r['parent_children'])} "
                "children blocking" + ("" if r["parent_blocking"] else ": an incoming coordinator archives it first")]
        out += rows([c for c in r["parent_children"] if c["verdict"] == "blocking"])
    return out

"""``brain review-owed``: the pull requests merged without their review round, until one is recorded
(wi-brain-post-merge-review-queue; docs/review.md, « Merged without its review »).

A PR merged on the owner's word while the usage guard refused the review agents is a debt. The mark is on the work item
the PR delivers, in the graph, so every machine and every later session reads it (a review stamp is one machine's
file, and a review run by a workflow may leave none: a missing stamp does not say that a PR was not reviewed, so the
mark is given, never guessed):

- ``props.review_owed``: the PRs that owe a review (``lab #12 | lab #13``), ``props.review_owed_why``: why they merged
  without it;
- ``props.review_settled``: each PR reviewed after its merge, with the day and what proves it (``lab #12 2026-12-15
  <evidence>``).

``brain next`` ends with the open ones, whatever their item's status: an item closed by such a PR still owes it.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from . import graph

OWED, WHY, SETTLED = "review_owed", "review_owed_why", "review_settled"
SEP = " | "
PR = re.compile(r"([A-Za-z0-9][\w.-]*(?:/[\w.-]+)?)\s*#(\d+)")


class OwedError(Exception):
    """A mark that cannot be written: the message says why."""


def pr_ref(text: str) -> str:
    """``lab #12`` from ``lab #12`` or ``lab#12``; OwedError for anything else."""
    m = PR.fullmatch(text.strip())
    if not m:
        raise OwedError(f"{text!r}: a PR is named « <repo> #<number> »")
    return f"{m.group(1)} #{int(m.group(2))}"


def _split(value) -> list[str]:
    return [x.strip() for x in str(value or "").split(SEP.strip()) if x.strip()]


def _props(node: dict) -> dict:
    return node.get("props") if isinstance(node.get("props"), dict) else {}


def _line(text: str, what: str) -> str:
    text = " ".join(text.split())
    if not text:
        raise OwedError(f"{what}: say it, on one line")
    if SEP.strip() in text:
        raise OwedError(f"{what}: no « {SEP.strip()} » in it, it separates the PRs")
    return text


def _item(store: Path, nid: str) -> tuple[str, dict]:
    """(the item's own id, its props); an alias is read as the id it names."""
    index = graph.node_index(store, generated=False)
    nid = graph.canonical(store, nid, index)
    if nid not in index:
        raise OwedError(f"{nid}: no such item in the store")
    return nid, _props(index[nid][1])


def add(store: Path, nid: str, pr: str, why: str) -> dict:
    """Mark ``pr``, merged without its review round, on the item ``nid``; marking it twice changes nothing."""
    pr, why = pr_ref(pr), _line(why, "--why")
    nid, props = _item(store, nid)
    owed = _split(props.get(OWED))
    if pr in owed:
        return {"item": nid, "pr": pr, "changed": False}
    if any(s.startswith(f"{pr} ") for s in _split(props.get(SETTLED))):
        raise OwedError(f"{nid}: {pr} was reviewed after its merge already (props.{SETTLED})")
    reasons = list(dict.fromkeys([*_split(props.get(WHY)), why]))
    graph.set_item(store, nid, [f"{OWED}={SEP.join([*owed, pr])}", f"{WHY}={SEP.join(reasons)}"])
    return {"item": nid, "pr": pr, "changed": True}


def settle(store: Path, nid: str, pr: str, evidence: str, today: str | None = None) -> dict:
    """Record the post-merge review of ``pr``: no longer owed, its day and evidence kept; refused when the item does
    not owe it (a wrong item or number would leave the real debt open, unsaid)."""
    pr, evidence = pr_ref(pr), _line(evidence, "--evidence")
    nid, props = _item(store, nid)
    owed = _split(props.get(OWED))
    if pr not in owed:
        raise OwedError(f"{nid}: owes no review of {pr}" + (f" (it owes {', '.join(owed)})" if owed else "")
                        + "; brain review-owed lists the open ones")
    left = [x for x in owed if x != pr]
    done = [*_split(props.get(SETTLED)), f"{pr} {today or date.today().isoformat()} {evidence}"]
    graph.set_item(store, nid, [f"{OWED}={SEP.join(left)}", f"{SETTLED}={SEP.join(done)}",
                                *([] if left else [f"{WHY}="])])
    return {"item": nid, "pr": pr, "changed": True}


def rows(nodes: dict[str, dict]) -> list[dict]:
    """The open debts of a store's nodes (id -> node), one per PR, by item id."""
    return [{"item": nid, "pr": pr, "why": str(_props(n).get(WHY) or ""), "status": str(n.get("status") or ""),
             "title": " ".join(str(n.get("title") or "").split())}
            for nid, n in sorted(nodes.items()) for pr in _split(_props(n).get(OWED))]


def lines(found: list[dict]) -> list[str]:
    """What brain next ends with; [] when nothing is owed."""
    if not found:
        return []
    return [f"Merged without their review round ({len(found)}): review each, then brain review-owed settle ITEM --pr PR "
            "--evidence E",
            *(f"  {r['pr']}  {r['item']}" + (f": {r['why'][:120]}" if r["why"] else "") for r in found)]

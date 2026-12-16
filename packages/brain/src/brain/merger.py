"""One merger per repo across machines and accounts, central mode (wi-brain-ship-lock-repo; spec-brain-multi-seat
§ 3.4, PL-4): config.json ``merge.merger`` names the machine that merges (brain.machine.name's form). Zero token.

- On any other machine, ``gh pr merge`` (and ``gh api`` on a pull request's ``/merge``) is refused by the guard
  (``merges:merger``, brain.guards.check_merger), ``brain ship --run`` refuses to start, and ``brain merge-ready``
  says that this machine is not the merger: its READY is advice, the merge is the merger's.
- A lot on another machine ends with ``brain ship <pr>``: instead of the local queue, it writes a **ship request**,
  the label :data:`LABEL` on the PR (``gh pr edit --add-label``; the label created once in the repo), which every
  machine reads from GitHub.
- The merger's ``brain ship --run`` first reads the ship requests (``gh pr list --label``) of each repo of the
  registry it has a checkout of, and queues them (:func:`requests`); its gate judges each PR whatever harness wrote
  it. A PR it merged leaves the label on a closed PR; a PR the gate refused keeps it (it is read again at the next
  run, the local entry says why it was refused).

Without ``merge.merger`` every machine merges as before (one merger per machine: ``BRAIN_HOME/locks/ship.lock``).
The lock record across machines (a dispatching worker, ``merge.mode: dispatch``) is reserved for later
(wi-brain-merge-dispatch-worker).
"""

from __future__ import annotations

import json
import re

LABEL = "brain-ship"
LABEL_COLOR = "0e8a16"
LABEL_TEXT = "a ship request: the merger (config.json merge.merger) merges it through brain ship --run"
# a pull request's /merge, its repo and its number as written: a variable, a substitution or gh's {owner}/{repo} too
MERGE_API = re.compile(r"(?s)(?:^|/)repos/(.+)/pulls/([^/]+)/merge/?(?:\?.*)?$")


def name(cfg_data: dict | None = None) -> str:
    """The merger's machine, normalized (brain.machine.normalize); '' when config.json names none."""
    from . import config, machine

    data = config.load().data if cfg_data is None else cfg_data
    merge = data.get("merge") if isinstance(data, dict) else None
    raw = merge.get("merger") if isinstance(merge, dict) else None
    return machine.normalize(raw) if isinstance(raw, str) else ""


def elsewhere(cfg_data: dict | None = None) -> str:
    """Why this machine does not merge ('' when it does: no merger named, or it is this one)."""
    from . import machine

    merger = name(cfg_data)
    here = machine.name()
    if not merger or merger == here:
        return ""
    return (f"config.json merge.merger names {merger}, and this machine is {here}: the merge is {merger}'s "
            f"(brain ship <pr> sends it a ship request, the label {LABEL})")


# --- the ship request, written on another machine ---

def request(runner, slug: str, pr: int, cwd=None) -> None:
    """The label on the PR, made first in the repo (``--force``: made or kept). ShipError when the PR cannot be
    labelled."""
    from . import ship
    runner([ship._gh(), "label", "create", LABEL, "--repo", slug, "--color", LABEL_COLOR, "--description",
            LABEL_TEXT, "--force"], cwd, ship.GH_TIMEOUT)   # its failure shows in the edit's below
    r = runner([ship._gh(), "pr", "edit", str(pr), "--repo", slug, "--add-label", LABEL], cwd, ship.GH_TIMEOUT)
    if not r.ok:
        raise ship.ShipError(f"the ship request (gh pr edit {pr} --add-label {LABEL}): {r.why()}")


def ask(pr_text: str, repo_dir, slug: str = "", remote: str = "origin", runner=None) -> dict:
    """``brain ship PR`` on a machine that is not the merger: the PR read (it must be open: gh is needed, unlike the
    local queue) and labelled; nothing queued here. The request as a dict: repo, pr, title, status ``requested``,
    merger, label. ShipError as brain.ship.queue_pr gives it."""
    from . import ship
    runner = runner or ship.run
    url_slug, pr = ship.parse_pr(pr_text)
    top, remote_slug = ship.locate(runner, repo_dir, remote)
    ship._same_repo(pr, remote, remote_slug, slug, url_slug)
    slug = slug or url_slug or remote_slug
    data = ship.gh_pr(runner, pr, slug, "number,state,title,url", top)
    slug = slug or ship._url_slug(data)
    if str(data.get("state") or "") != "OPEN":
        raise ship.ShipError(f"{slug}#{pr} is {str(data.get('state') or 'unknown').lower()}: only an open PR is "
                             "sent to the merger")
    request(runner, slug, pr, top)
    return {"repo": slug, "pr": pr, "title": str(data.get("title") or ""), "status": "requested", "merger": name(),
            "label": LABEL}


# --- the merger's read of the requests ---

def _wanted(p, old: dict | None) -> bool:
    """Whether the listed PR ``p`` is queued: new, or failed or refused and changed since its entry."""
    if old is None:
        return True
    from .ship import OPEN_STATES
    return old.get("status") not in (*OPEN_STATES, "merged") and \
        str(p.get("updatedAt") or "") > str(old.get("updated") or "")


def _listed(runner, slug: str, checkout: str):
    """The open PRs of ``slug`` labelled :data:`LABEL` (a list), else why they could not be read (a text)."""
    from pathlib import Path

    from . import ship
    r = runner([ship._gh(), "pr", "list", "--repo", slug, "--label", LABEL, "--state", "open", "--json",
                "number,title,headRefName,updatedAt", "--limit", "100"], Path(checkout), ship.GH_TIMEOUT)
    try:
        rows = json.loads(r.out) if r.ok else None
    except ValueError:
        rows = None
    return rows if isinstance(rows, list) else (r.why() if not r.ok else "not a list")


def requests(runner, repos: list[tuple[str, str]], say=print) -> int:
    """For each (slug, checkout) of ``repos``, its open PRs labelled :data:`LABEL` queued in the local queue (a new
    one; a failed or refused one again once the PR changed since its entry: a new head, a comment). How many were
    queued; a repo gh cannot read is said and skipped."""
    from . import ship
    known = {(str(e["repo"]).lower(), int(e["pr"])): e for e in ship.entries()}
    n = 0
    for slug, checkout in repos:
        rows = _listed(runner, slug, checkout)
        if isinstance(rows, str):
            say(f"brain ship: the ship requests of {slug} could not be read: {rows}")
            continue
        for p in rows:
            key = (slug.lower(), int(p["number"])) if isinstance(p, dict) and str(p.get("number", "")).isdigit() \
                else None
            if key is None or not _wanted(p, known.get(key)):
                continue
            ship.enqueue(slug, int(p["number"]), checkout, "origin", str(p.get("title") or ""),
                         str(p.get("headRefName") or ""), f"ship request ({LABEL})")
            n += 1
    return n


def registry_repos(say=None) -> list[tuple[str, str]]:
    """(slug, main checkout) of each GitHub repo of the registry with a checkout on this machine; the others said
    (``say``): their ship requests wait for a checkout here."""
    from . import branches, projects
    refs = branches.repos(list(projects.load().values()))
    for r in refs:
        if say and r.error:
            say(f"brain ship: {r.project}/{r.name}: {r.error}: its ship requests are not read on this machine")
    return [(r.slug, r.path) for r in refs if r.slug and not r.error]

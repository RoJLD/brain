"""One merger per repo across machines and accounts, central mode (wi-brain-ship-lock-repo; spec-brain-multi-seat
§ 3.4, PL-4): config.json names the machine that merges a repo (brain.machine.name's form). Zero token.

- ``merge.repos.<owner/name>.merger`` names the merger of that repo (wi-brain-merger-per-repo) and takes precedence
  over ``merge.merger``, the merger of every other repo (brain-wide). A repo neither names has no merger: every
  machine merges it. So one machine can run the engine's merge train while another merges the brain's own repo.
- On any other machine than a repo's merger, ``brain ship <pr>`` of that repo writes a **ship request** instead of
  queuing: the label :data:`LABEL` on the PR (``gh pr edit --add-label``; the label created once in the repo), which
  every machine reads from GitHub. ``brain merge-ready`` says that this machine is not the repo's merger: its READY
  is advice, the merge is the merger's. The night queue (brain.nightgate) holds the PR.
- ``brain ship --run`` refuses to start on a machine that merges no repo (the brain-wide merger is another machine
  and no repo names this one: :func:`merges_nothing`). Where it runs, a queued entry of a repo whose merger is
  another machine (queued before config.json named it) is refused first, naming that merger (:func:`foreign`).
- The merger's ``brain ship --run`` first reads the ship requests (``gh pr list --label``) of each repo of the
  registry it has a checkout of and is the merger of (:func:`mine`), and queues them (:func:`requests`); its gate
  judges each PR whatever harness wrote it. A PR it merged leaves the label on a closed PR; a PR the gate refused
  keeps it (it is read again at the next run, the local entry says why it was refused).
- The guard (``merges:merger``, brain.guards.check_merger) asks :func:`elsewhere` with no repo, which keeps the
  brain-wide answer: it refuses ``gh pr merge`` (and ``gh api`` on a pull request's ``/merge``) on any machine but
  ``merge.merger``'s. A repo's own merger is not the guard's yet: that needs the repo of the merge the call names,
  passed as ``elsewhere(repo=...)``.

Without any merger named every machine merges as before (one merger per machine: ``BRAIN_HOME/locks/ship.lock``).
The lock record across machines (a dispatching worker, ``merge.mode: dispatch``) is reserved for later
(wi-brain-merge-dispatch-worker).
"""

from __future__ import annotations

import json
import re

LABEL = "brain-ship"
LABEL_COLOR = "0e8a16"
LABEL_TEXT = "a ship request: the repo's merger (config.json merge) merges it through brain ship --run"
MERGE_API = re.compile(r"(?:^|/)repos/[^/\s]+/[^/\s]+/pulls/\d+/merge/?$")


def _data(cfg_data: dict | None) -> dict:
    from . import config
    data = config.load().data if cfg_data is None else cfg_data
    return data if isinstance(data, dict) else {}


def _merge(data: dict) -> dict:
    merge = data.get("merge")
    return merge if isinstance(merge, dict) else {}


def _norm(raw) -> str:
    from . import machine
    return machine.normalize(raw) if isinstance(raw, str) else ""


def per_repo(cfg_data: dict | None = None) -> dict[str, str]:
    """{owner/name, lowercase: its merger, normalized} of each ``merge.repos.<owner/name>.merger`` that names one."""
    repos = _merge(_data(cfg_data)).get("repos")
    out: dict[str, str] = {}
    for slug, conf in (repos.items() if isinstance(repos, dict) else ()):
        merger = _norm(conf.get("merger")) if isinstance(conf, dict) else ""
        if merger:
            out[str(slug).lower()] = merger
    return out


def name(cfg_data: dict | None = None, repo: str = "") -> str:
    """The merger's machine of ``repo`` (owner/name, any case), normalized (brain.machine.normalize):
    ``merge.repos.<repo>.merger``, else ``merge.merger``; with no repo, ``merge.merger`` alone. '' when config.json
    names none."""
    data = _data(cfg_data)
    own = per_repo(data).get(repo.lower()) if repo else ""
    return own or _norm(_merge(data).get("merger"))


def _key(data: dict, repo: str) -> str:
    """The config.json key that names ``repo``'s merger: its own, else the brain-wide one."""
    return f"merge.repos.{repo}.merger" if repo and repo.lower() in per_repo(data) else "merge.merger"


def elsewhere(cfg_data: dict | None = None, repo: str = "") -> str:
    """Why this machine does not merge ``repo`` ('' when it does: no merger named for it, or it is this one). With
    no repo, the brain-wide ``merge.merger``'s answer, as before the per-repo key."""
    from . import machine

    data = _data(cfg_data)
    merger = name(data, repo)
    here = machine.name()
    if not merger or merger == here:
        return ""
    return (f"config.json {_key(data, repo)} names {merger}, and this machine is {here}: the merge is {merger}'s "
            f"(brain ship <pr> sends it a ship request, the label {LABEL})")


def central(cfg_data: dict | None = None) -> bool:
    """Whether config.json names any merger, brain-wide or for a repo (central mode)."""
    data = _data(cfg_data)
    return bool(_norm(_merge(data).get("merger")) or per_repo(data))


def merges_nothing(cfg_data: dict | None = None) -> str:
    """Why ``brain ship --run`` does not start here: the brain-wide merger is another machine and no repo names this
    one ('' when this machine may merge some repo)."""
    from . import machine

    data = _data(cfg_data)
    why = elsewhere(data)
    return "" if not why or machine.name() in per_repo(data).values() else why


def foreign(rows: list[dict], cfg_data: dict | None = None) -> list[tuple[dict, str]]:
    """(entry, why) of each open entry of ``rows`` whose repo's merger is another machine: queued before config.json
    named that merger (or left running by a killed run), it is not this machine's to merge. A running entry a live
    merger of this host holds is left to it."""
    from . import ship
    data = _data(cfg_data)
    out = []
    for e in rows:
        if not isinstance(e, dict) or e.get("status") not in ship.OPEN_STATES or \
                (e.get("status") == "running" and ship._held_by_live(e, "")):
            continue
        why = elsewhere(data, str(e.get("repo") or ""))
        if why:
            out.append((e, why))
    return out


def mine(repos: list[tuple[str, str]], cfg_data: dict | None = None) -> list[tuple[str, str]]:
    """The (slug, checkout) of ``repos`` whose named merger is this machine: the repos whose ship requests it reads
    (a repo no merger is named for gets no ship request)."""
    from . import machine

    data = _data(cfg_data)
    here = machine.name()
    return [(slug, top) for slug, top in repos if name(data, slug) == here]


def repo_of(pr_text: str, repo_dir, slug: str = "", remote: str = "origin", runner=None) -> str:
    """The GitHub repo (owner/name) ``brain ship PR`` names: --slug, else the PR's URL, else the checkout's remote,
    else (a remote gh reads but its URL does not name, an SSH host alias) the PR's URL as gh reads it; '' when none
    says. ShipError as brain.ship.queue_pr gives it."""
    from . import ship
    runner = runner or ship.run
    url_slug, pr = ship.parse_pr(pr_text)
    top, remote_slug = ship.locate(runner, repo_dir, remote)
    ship._same_repo(pr, remote, remote_slug, slug, url_slug)
    found = slug or url_slug or remote_slug
    if not found:
        try:
            found = ship._url_slug(ship.gh_pr(runner, pr, "", "url", top))
        except ship.ShipError:
            found = ""
    return found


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
    ship._refuse_night("brain ship")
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
    return {"repo": slug, "pr": pr, "title": str(data.get("title") or ""), "status": "requested",
            "merger": name(repo=slug), "label": LABEL}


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

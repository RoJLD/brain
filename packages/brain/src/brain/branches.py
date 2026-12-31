"""The registry's branches beyond tidy (wi-brain-branch-health, wi-brain-repo-auto-delete-branches): a health
indicator, the code host's delete-at-merge setting, and an archive step before a remote branch is deleted.

**Health.** For each repo of the projects in scope (brain.tidy's repos, each git repository once), the branches NOT
merged into the default branch and idle for ``branches.idle_days`` (IDLE_DAYS, 14) days: work left hanging, each named
with its last commit and its PR (one ``gh pr list`` per repo, only where some hang and only when asked). It reads
``refs/remotes/origin/*`` as last fetched and ``refs/heads/*`` (git for-each-ref, no network); a branch is merged when
origin/<default> or the local <default> holds its tip (brain.tidy.default_branch), or, where the PRs are read, when
its tip is the head its merged PR had (a squash or rebase merge leaves no ancestry). The raw branch total says nothing
(hundreds of merged branches pile up while the code host keeps them); the unmerged idle ones are the signal.
``brain health branches`` prints them, ``brain branches`` too, and ``brain alerts`` / ``brain status`` carry one alert
per repo (source ``branch``, key ``branches:<repo>``, warn unless the project's ``alerts: levels: {branch: ...}``).

**Delete at merge.** config.json ``branches.delete_on_merge`` maps an owner (all its registry repos) or an
``owner/name`` (that repo, over its owner's entry) to true or false: the code host's ``delete_branch_on_merge``.
``brain branches settings`` is the plan (``gh api repos/<slug>``, read only: what is set, what config wants), then
``--apply`` sets each difference (``gh api -X PATCH``), only outside a Claude Code session's shell (a repository
setting is the owner's gesture, brain.detail.refused): in a session it prints the ``brain queue add`` that puts the
exact command to them. A repo config does not name is left as it is.

**Archive.** Before the engine deletes a remote branch (``brain tidy --remote --apply``, ``brain branches archive
--delete``), the archive step of config.json ``branches.archive`` keeps it:

- ``mode`` ``ref`` (the default): a ref ``refs/archive/<YYYY-MM-DD>/<branch>`` on origin, pushed in the same atomic
  push that deletes the branch (``--force-with-lease`` on its tip: a branch that moved since is kept, and so is its
  archive's absence); ``bundle``: a git bundle ``<store>/<owner>/<name>/<YYYY-MM-DD>/<branch>.bundle`` holding the
  commits the default branch does not (its prerequisites, the default branch's commits, are in every clone), or a
  ``.sha`` file when the default branch holds them all; ``none``: no archive;
- ``store``: the bundles' folder (absolute, ~, or relative to config.json's folder; default ``<BRAIN_HOME>/archive``);
- ``retention_days``: per class, ``merged`` (its tip held by the default branch; default 30), ``unmerged`` (365) and
  ``memory`` (a memory sync branch, ``memory/...``; 30), a number of days or ``"forever"``;
- ``repos``: ``{owner/name: {mode, store, retention_days}}`` over the above for one repo.

``brain branches archived`` lists the archives and when each expires, ``brain branches prune`` the expired ones, then
``--apply`` deletes them (the owner's, as above), ``brain branches restore BRANCH`` puts one back on origin (the latest
archive, or ``--date``). A deletion GitHub makes at merge (``delete_branch_on_merge``), or of a PR's head the engine
closes (a superseded memory sync PR) or merges (brain decision answer), leaves ``refs/pull/<N>/head`` on the code host:
that PR's own archive, restorable from its page. The archive matters most for an unmerged or PR-less branch.

Zero token: git and gh only. Never a deletion from a session's shell, never an unmerged branch through brain tidy.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config, detail, net, paths, projects, tidy

CHECK = "branches"            # brain health's name for it
IDLE_DAYS = 14                # an unmerged branch whose last commit is older is left hanging
CLASSES = ("merged", "unmerged", "memory")
RETENTION = {"merged": 30, "unmerged": 365, "memory": 30}   # days an archive is kept, per class
MODES = ("ref", "bundle", "none")
NAMESPACE = "refs/archive"    # refs/archive/<YYYY-MM-DD>/<branch>: a public contract (the restore reads it)
MEMORY_PREFIX = "memory/"     # the memory sync's branches (brain.guards.BRANCHES: memory/<host>/<date>)
SHOWN = 3                     # the branches an alert names
PUSH_CHUNK = tidy.PUSH_CHUNK
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
GITHUB = re.compile(r"github\.com[:/]+([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")


# --- config.json --------------------------------------------------------------------------------------------------

def options(cfg: config.Config | None = None) -> dict:
    """config.json's ``branches`` section, {} when absent or not a mapping."""
    cfg = cfg or config.load()
    data = cfg.data.get("branches")
    return data if isinstance(data, dict) else {}


def idle_days(cfg: config.Config | None = None) -> int:
    """``branches.idle_days``: a positive integer, else IDLE_DAYS."""
    n = options(cfg).get("idle_days")
    return n if isinstance(n, int) and not isinstance(n, bool) and n >= 1 else IDLE_DAYS


def delete_on_merge(slug: str, cfg: config.Config | None = None) -> bool | None:
    """What ``branches.delete_on_merge`` wants for the repo ``slug`` (owner/name, any case): its own entry, else its
    owner's; None when it names neither."""
    table = options(cfg).get("delete_on_merge")
    if not isinstance(table, dict) or "/" not in (slug or ""):
        return None
    low = {str(k).lower(): v for k, v in table.items() if isinstance(v, bool)}
    owner = slug.split("/", 1)[0].lower()
    return low.get(slug.lower(), low.get(owner))


@dataclass
class Policy:
    mode: str = "ref"
    store: Path | None = None
    retention: dict = field(default_factory=lambda: dict(RETENTION))   # class -> days, None: forever

    def keep(self, cls: str) -> int | None:
        return self.retention.get(cls, RETENTION.get(cls))


def _retention(value, base: dict) -> dict:
    out = dict(base)
    for cls, days in (value.items() if isinstance(value, dict) else ()):
        if cls in CLASSES and days == "forever":
            out[cls] = None
        elif cls in CLASSES and isinstance(days, int) and not isinstance(days, bool) and days >= 1:
            out[cls] = days
    return out


def _store(value, cfg: config.Config) -> Path | None:
    if not isinstance(value, str) or not value.strip():
        return None
    p = Path(os.path.expanduser(value))
    return p if p.is_absolute() else (cfg.root / p)


def policy(slug: str, cfg: config.Config | None = None) -> Policy:
    """The archive policy of the repo ``slug``: ``branches.archive``, its ``repos.<slug>`` entry over it."""
    cfg = cfg or config.load()
    arch = options(cfg).get("archive")
    arch = arch if isinstance(arch, dict) else {}
    repos = arch.get("repos") if isinstance(arch.get("repos"), dict) else {}
    own = next((v for k, v in repos.items() if str(k).lower() == (slug or "").lower() and isinstance(v, dict)), {})
    pol = Policy()
    for layer in (arch, own):
        if layer.get("mode") in MODES:
            pol.mode = layer["mode"]
        pol.store = _store(layer.get("store"), cfg) or pol.store
        pol.retention = _retention(layer.get("retention_days"), pol.retention)
    pol.store = pol.store or (paths.brain_home() / "archive")
    return pol


def branch_class(name: str, merged: bool) -> str:
    """memory for a memory sync branch, else merged or unmerged."""
    return "memory" if name.startswith(MEMORY_PREFIX) else ("merged" if merged else "unmerged")


# --- the repos ----------------------------------------------------------------------------------------------------

def _git(repo, *args: str, timeout: float = 60) -> subprocess.CompletedProcess:
    return tidy._git(repo, *args, timeout=timeout)


def _out(repo, *args: str) -> str:
    return tidy._out(repo, *args)


def _ok(repo, *args: str) -> bool:
    return tidy._git_ok(repo, *args)


def slug_of(repo) -> str:
    """``owner/name`` of origin when it is a GitHub remote, else ''."""
    m = GITHUB.search(_out(repo, "remote", "get-url", "origin").strip())
    return f"{m.group(1)}/{m.group(2)}" if m else ""


@dataclass
class RepoRef:
    project: str
    name: str
    path: str
    slug: str = ""
    default: str = ""
    refs: list[str] = field(default_factory=list)   # the refs that hold the merged commits
    error: str = ""


NO_DEFAULT = "no default branch (origin/HEAD, main or master)"


def repos(scope: list[projects.Project]) -> list[RepoRef]:
    """Each git repository of ``scope``'s projects once (by its common git folder), first project first."""
    out, seen = [], set()
    for p in scope:
        if not p.root.is_dir():
            out.append(RepoRef(p.name, p.name, str(p.root), error="its root is not on this machine"))
            continue
        for name, path, _prod in tidy._repos(p):
            common = os.path.normcase(_out(path, "rev-parse", "--path-format=absolute", "--git-common-dir").strip())
            if common in seen:
                continue
            seen.add(common)
            default, refs = tidy.default_branch(path)
            out.append(RepoRef(p.name, name, str(paths.main_checkout(path) or path), slug_of(path), default, refs,
                               "" if refs else NO_DEFAULT))
    return out


def held_by_default(repo, sha: str, refs: list[str]) -> bool:
    return bool(sha) and any(_ok(repo, "merge-base", "--is-ancestor", sha, r) for r in refs)


# --- health -------------------------------------------------------------------------------------------------------

@dataclass
class Hanging:
    branch: str
    sha: str
    date: str          # its last commit's, UTC ISO
    days: int          # since then
    subject: str
    where: str         # origin, local or both
    pr: dict = field(default_factory=dict)   # {number, state, url} of its latest PR, {} when none or not asked


FORMAT = "%(refname)%00%(objectname)%00%(committerdate:unix)%00%(subject)"


def _not_in(repo, ref: str) -> dict[str, list[str]]:
    """{ref: [sha, unix time, subject]} of the branches ``ref`` does not hold; raises OSError when git fails."""
    res = _git(repo, "for-each-ref", f"--no-merged={ref}", f"--format={FORMAT}", "refs/remotes/origin", "refs/heads")
    if res.returncode:
        err = (res.stderr or "").strip().splitlines()
        raise OSError(f"git for-each-ref: {err[-1] if err else f'exit {res.returncode}'}")
    rows = (line.split("\0") for line in res.stdout.splitlines())
    return {parts[0]: parts[1:] for parts in rows if len(parts) == 4}


def _no_merged(repo, refs: list[str]) -> dict[str, tuple[str, int, str, set]]:
    """{branch: (sha, unix time, subject, {origin, local})} of the branches none of ``refs`` holds. Raises OSError or
    SubprocessError when git does not answer: that is no repo without branches."""
    sets = [_not_in(repo, ref) for ref in refs]
    common = set(sets[0]).intersection(*sets[1:]) if sets else set()
    out: dict[str, tuple[str, int, str, set]] = {}
    for ref in sorted(common):
        sha, ct, subject = sets[0][ref]
        if ref.startswith("refs/remotes/origin/"):
            name, where = ref.removeprefix("refs/remotes/origin/"), "origin"
        else:
            name, where = ref.removeprefix("refs/heads/"), "local"
        if name == "HEAD":
            continue
        t = int(ct) if ct.isdigit() else 0
        if name in out:
            o_sha, o_t, o_sub, o_where = out[name]
            if where == "origin" or t > o_t:   # origin's tip names it; the latest commit dates it
                o_sha, o_sub = (sha, subject) if where == "origin" else (o_sha, o_sub)
            out[name] = (o_sha, max(o_t, t), o_sub, o_where | {where})
        else:
            out[name] = (sha, t, subject, {where})
    return out


def _total(repo) -> int:
    names = {r.removeprefix("refs/remotes/origin/").removeprefix("refs/heads/")
             for r in _out(repo, "for-each-ref", "--format=%(refname)", "refs/remotes/origin", "refs/heads").split()}
    names.discard("HEAD")
    return len(names)


def hanging(r: RepoRef, days: int, now: float | None = None) -> tuple[list[Hanging], int, int]:
    """(the branches of ``r`` not merged into its default branch and idle ``days`` days or more, oldest first; the
    unmerged count; the branch total, origin's and local names once each)."""
    now = time.time() if now is None else now
    found = _no_merged(r.path, r.refs)
    keep = {r.default, *tidy.KEEP}
    out = []
    unmerged = 0
    for name, (sha, t, subject, where) in found.items():
        if name in keep:
            continue
        unmerged += 1
        idle = int((now - t) // 86400) if t else 10 ** 6
        if idle < days:
            continue
        out.append(Hanging(name, sha, datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                           if t else "", idle, subject, "both" if len(where) > 1 else next(iter(where))))
    out.sort(key=lambda h: (h.date, h.branch))
    return out, unmerged, _total(r.path)


def _gh(args: list[str], cwd) -> subprocess.CompletedProcess:
    return subprocess.run(["gh", *args], cwd=str(cwd), capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=60, stdin=subprocess.DEVNULL)


def prs_of(r: RepoRef) -> tuple[dict[str, dict], str]:
    """({head branch: its latest PR {number, state, url}}, why not read): one gh pr list of every state."""
    if not r.slug:
        return {}, "no GitHub remote"
    try:
        res = net.call(f"gh:{r.slug}", lambda: _gh(["pr", "list", "--repo", r.slug, "--state", "all", "--limit",
                                                      "1000", "--json", "number,headRefName,headRefOid,state,url"],
                                                r.path),
                       retries=0)
    except (OSError, subprocess.SubprocessError, net.Unavailable) as exc:
        return {}, f"gh did not answer ({type(exc).__name__})"
    if res.returncode:
        err = (res.stderr or "").strip().splitlines()
        return {}, f"gh pr list failed ({err[-1] if err else res.returncode})"
    try:
        rows = json.loads(res.stdout or "[]")
    except ValueError:
        return {}, "gh pr list: not JSON"
    return latest_prs(rows if isinstance(rows, list) else []), ""


def latest_prs(rows: list) -> dict[str, dict]:
    """{head branch: its latest PR {number, state, url, head}} of gh pr list's rows; a malformed row is skipped."""
    out: dict[str, dict] = {}
    for p in rows:
        ok = isinstance(p, dict) and p.get("headRefName") and isinstance(p.get("number"), int)
        if ok and p["number"] > out.get(p["headRefName"], {}).get("number", 0):
            out[p["headRefName"]] = {"number": p["number"], "state": str(p.get("state") or "").lower(),
                                     "url": str(p.get("url") or ""), "head": str(p.get("headRefOid") or "")}
    return out


def row(r: RepoRef, days: int, *, prs: bool = False, now: float | None = None) -> dict:
    """One repo's health: {project, repo, path, slug, default, days, total, unmerged, hanging: [Hanging], pr_note} or
    {..., error}."""
    d = {"project": r.project, "repo": r.name, "path": Path(r.path).as_posix(), "slug": r.slug, "default": r.default,
         "days": days}
    if r.error:
        return {**d, "error": r.error}
    try:
        found, unmerged, total = hanging(r, days, now)
    except (OSError, subprocess.SubprocessError) as exc:
        return {**d, "error": str(exc) if isinstance(exc, OSError) else f"git: {type(exc).__name__}"}
    note, squashed = "", 0
    if prs and found:
        table, note = prs_of(r)
        found, squashed = with_prs(found, table)
    return {**d, "total": total, "unmerged": unmerged - squashed, "hanging": [asdict(h) for h in found],
            "pr_note": note, "prs_read": bool(prs and found and not note)}


def with_prs(found: list[Hanging], table: dict[str, dict]) -> tuple[list[Hanging], int]:
    """(``found`` with each one's latest PR, less those whose tip is the head their merged PR had: a squash or rebase
    merge leaves no ancestry, the branch is merged all the same; how many were left out)."""
    keep = []
    for h in found:
        pr = table.get(h.branch) or {}
        if pr.get("state") == "merged" and pr.get("head") == h.sha:
            continue
        h.pr = {k: v for k, v in pr.items() if k != "head"}
        keep.append(h)
    return keep, len(found) - len(keep)


def rows(scope: list[projects.Project], cfg: config.Config | None = None, *, prs: bool = False,
         now: float | None = None) -> list[dict]:
    days = idle_days(cfg)
    return [row(r, days, prs=prs, now=now) for r in repos(scope)]


def project_rows(p: projects.Project, carrier: dict[str, str], *, prs: bool = False,
                 cfg: config.Config | None = None, owners: dict[str, str] | None = None) -> list[dict]:
    """``p``'s repos that ``p`` carries in one run (``carrier``: a repo's common git folder -> the project of the run
    that carries it, the first to ask): brain status's and brain alerts' probe, so that a repo several projects span is
    one alert. Never raises: a failure is a row's error."""
    days = idle_days(cfg)
    out = []
    try:
        refs = repos([p])
    except Exception as exc:  # a probe never fails a status
        return [{"project": p.name, "repo": p.name, "path": "", "error": f"cannot list its repos: {exc}"}]
    for r in refs:
        key = os.path.normcase(os.path.normpath(r.path))
        if carrier.setdefault(key, (owners or {}).get(key) or p.name) != p.name:   # the repo's own project first
            continue
        out.append(row(r, days, prs=prs))
    return out


def _pr_text(h: dict) -> str:
    pr = h.get("pr") or {}
    return f"PR #{pr['number']} {pr.get('state') or ''}".rstrip() if pr.get("number") else "no PR"


def describe(h: dict, with_pr: bool = True) -> str:
    when = (h.get("date") or "")[:10] or "?"
    text = f"{h['branch']} (last commit {when} {h['sha'][:8]}, {h['days']} days"
    return text + (f", {_pr_text(h)})" if with_pr else ")")


def render(rows_: list[dict]) -> list[str]:
    lines = []
    for d in rows_:
        head = f"{d['project']}: {d['repo']}" + (f" ({d['slug']})" if d.get("slug") else "")
        if d.get("error"):
            lines.append(f"{head}: {d['error']}")
            continue
        lines.append(f"{head}: {len(d['hanging'])} branch(es) not merged into {d['default']} and idle {d['days']} "
                     f"days or more; {d['unmerged']} unmerged of {d['total']}"
                     + (f" ({d['pr_note']})" if d.get("pr_note") else ""))
        for h in d["hanging"]:
            lines.append(f"  {h['branch']}  last commit {(h['date'] or '?')[:10]} {h['sha'][:8]} "
                         f"{json.dumps(h['subject'], ensure_ascii=False)}  {h['days']} days, {h['where']}"
                         + (f", {_pr_text(h)}" if d.get("prs_read") else "")
                         + (f" {h['pr']['url']}" if (h.get("pr") or {}).get("url") else ""))
    return lines


def health(root: Path | None = None, *, project: str | None = None, named: bool = True, out=None,
           now: float | None = None) -> int:
    """``brain health branches``: each registry repo's unmerged idle branches (--project: that project's), with their
    last commit and PR. OK when none hangs, a warning line per repo where some do; exit 0 (an indicator, never a
    failure; brain alerts carries it)."""
    def say(line: str) -> None:
        print(line, file=out, flush=True)

    reg = projects.load(root)
    scope = [projects.get(project, root)] if project else list(reg.values())
    if not scope:
        if named:
            say(f"{CHECK} OFF (no project registry)")
        return 0
    cfg = config.load(root)
    data = rows(scope, cfg, prs=True, now=now)
    hang = [d for d in data if d.get("hanging")]
    n = sum(len(d["hanging"]) for d in hang)
    if not n and not named:
        return 0   # --all, not named: silent when nothing hangs, as the machine's other checks
    unmerged = sum(d.get("unmerged", 0) for d in data)
    total = sum(d.get("total", 0) for d in data)
    say(f"{CHECK} {'OK' if not n else 'warning'} ({n} branch(es) not merged and idle {idle_days(cfg)} days or more "
        f"in {len(hang)} of {len(data)} repo(s); {unmerged} unmerged of {total} branches)")
    for line in render([d for d in data if d.get("hanging") or (named and d.get("error"))]):
        say(f"  {line}")
    return 0


# --- delete at merge (the code host's setting) --------------------------------------------------------------------

def settings_plan(scope: list[projects.Project], cfg: config.Config | None = None) -> list[dict]:
    """[{slug, want, have, action, note}] for each GitHub repo of ``scope`` once: action set, ok, skip (config names
    it not) or error. Reads the setting with ``gh api repos/<slug>`` only where config wants one."""
    cfg = cfg or config.load()
    out, seen = [], set()
    for r in repos(scope):
        if not r.slug or r.slug.lower() in seen:
            continue
        seen.add(r.slug.lower())
        want = delete_on_merge(r.slug, cfg)
        d = {"slug": r.slug, "path": Path(r.path).as_posix(), "want": want, "have": None, "action": "skip", "note": ""}
        if want is None:
            d["note"] = "config.json branches.delete_on_merge names neither it nor its owner"
            out.append(d)
            continue
        try:
            res = _gh(["api", f"repos/{r.slug}", "--jq", ".delete_branch_on_merge"], r.path)
        except (OSError, subprocess.SubprocessError) as exc:
            out.append({**d, "action": "error", "note": f"gh api failed ({type(exc).__name__})"})
            continue
        have = (res.stdout or "").strip().lower()
        if res.returncode or have not in ("true", "false"):
            err = (res.stderr or "").strip().splitlines()
            out.append({**d, "action": "error", "note": f"gh api repos/{r.slug}: {err[-1] if err else have or res.returncode}"})
            continue
        d["have"] = have == "true"
        d["action"] = "ok" if d["have"] == want else "set"
        out.append(d)
    return out


def settings_queue(scope_args: list[str]) -> list[str]:
    run = ["brain", "branches", "settings", *scope_args, "--apply"]
    return ["brain", "queue", "add", "--kind", "action", "--title", "Apply the code host's delete-at-merge setting",
            "--what", f"{' '.join(run)}: gh api -X PATCH repos/<slug> -F delete_branch_on_merge=<config.json>, the "
                      f"repos brain branches settings {' '.join(scope_args)} lists to set".replace("  ", " "),
            "--command", " ".join(run), "--item", "wi-brain-repo-auto-delete-branches"]


def settings_apply(plan: list[dict], scope_args: list[str], env: dict | None = None) -> list[str]:
    todo = [d for d in plan if d["action"] == "set"]
    errors = [f"failed: {d['slug']}: {d['note']} (its setting could not be read: left as it is)"
              for d in plan if d["action"] == "error"]
    if not todo:
        return errors or ["nothing to set"]
    why = detail.refused(env)
    if why:
        return [f"{len(todo)} repo setting(s) left: {why}; put it to {config.owner_of()}: "
                f"{shlex.join(settings_queue(scope_args))}"] + errors
    lines = list(errors)
    for d in todo:
        try:
            res = _gh(["api", "-X", "PATCH", f"repos/{d['slug']}", "-F",
                       f"delete_branch_on_merge={'true' if d['want'] else 'false'}", "--silent"], d["path"])
            ok, msg = res.returncode == 0, (res.stderr or "").strip()
        except (OSError, subprocess.SubprocessError) as exc:
            ok, msg = False, type(exc).__name__
        lines.append(f"set {d['slug']} delete_branch_on_merge={str(d['want']).lower()}" if ok else
                     f"failed: {d['slug']}: {msg.splitlines()[-1] if msg else 'gh api failed'}")
    return lines


def render_settings(plan: list[dict]) -> list[str]:
    lines = []
    for d in plan:
        if d["action"] == "skip":
            lines.append(f"  skip  {d['slug']}: {d['note']}")
        elif d["action"] == "error":
            lines.append(f"  error {d['slug']}: {d['note']}")
        else:
            verb = "ok   " if d["action"] == "ok" else "set  "
            lines.append(f"  {verb} {d['slug']}: delete_branch_on_merge {str(d['have']).lower()}"
                         + ("" if d["action"] == "ok" else f" -> {str(d['want']).lower()}"))
    return lines


# --- the archive --------------------------------------------------------------------------------------------------

def today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def archive_ref(branch: str, day: str) -> str:
    return f"{NAMESPACE}/{day}/{branch}"


def _store_dir(pol: Policy, slug: str, repo_name: str) -> Path:
    return Path(pol.store) / (slug or repo_name)


def _has_commit(repo, sha: str) -> bool:
    return _ok(repo, "cat-file", "-e", f"{sha}^{{commit}}")


def remote_heads(repo) -> tuple[dict[str, str], str]:
    """({branch: sha} of origin, read now with git ls-remote; why not)."""
    try:
        res = net.call(f"git-remote:{Path(repo).name}", lambda: _git(repo, "ls-remote", "--heads", "origin"),
                       retries=0)
    except (OSError, subprocess.SubprocessError, net.Unavailable) as exc:
        return {}, f"git ls-remote failed ({type(exc).__name__})"
    if res.returncode:
        err = (res.stderr or "").strip().splitlines()
        return {}, f"git ls-remote failed ({err[-1] if err else res.returncode})"
    out = {}
    for line in res.stdout.splitlines():
        sha, _, name = line.partition("\t")
        if name.startswith("refs/heads/"):
            out[name.removeprefix("refs/heads/")] = sha
    return out, ""


def plan_note(slug: str, cfg: config.Config | None = None) -> str:
    """One line for brain tidy's --remote plan: what the archive step keeps before the deletion."""
    pol = policy(slug, cfg)
    if pol.mode == "none":
        return "archived first: no (config.json branches.archive.mode none)"
    where = (f"{NAMESPACE}/{today()}/<branch> on origin" if pol.mode == "ref"
             else f"a bundle in {Path(pol.store).as_posix()}")
    keep = pol.keep("merged")
    return (f"archived first: {where}, " + (f"prunable after {keep} days (brain branches prune --apply, by hand)"
                                            if keep else "kept forever") + "; brain branches restore puts one back")


def archive(repo: str, slug: str, repo_name: str, pairs: list[tuple[str, str]], refs: list[str], *,
            delete: bool = False, day: str | None = None, cfg: config.Config | None = None) -> tuple[list[str], list[str]]:
    """Archive each (branch, sha) of origin per the repo's policy, then (``delete``) delete it from origin; a branch
    whose archive failed is never deleted, and the deletion leases its tip (``--force-with-lease``): one that moved
    since is kept. (lines, the branches done). The caller checks that deleting is allowed (brain.detail.refused)."""
    pol = policy(slug, cfg)
    day = day or today()
    lines: list[str] = []
    ready: list[tuple[str, str]] = list(pairs)
    if pol.mode == "bundle":   # the files first: a branch whose bundle failed is not deleted
        made = [(b, sha, *_bundle(repo, slug, repo_name, b, sha, refs, pol, day)) for b, sha in pairs]
        lines += [msg for _, _, _, msg in made]
        ready = [(b, sha) for b, sha, ok, _ in made if ok]
    if pol.mode != "ref" and not delete:
        return lines, [b for b, _ in ready]   # a bundle kept, nothing to push
    done: list[str] = []
    for i in range(0, len(ready), PUSH_CHUNK):
        chunk = ready[i:i + PUSH_CHUNK]
        ok, line = _push(repo, chunk, ref=pol.mode == "ref", delete=delete, day=day)
        if not ok and len(chunk) > 1:   # one refused ref (a lease, an archive ref there already) holds no other back
            for one in chunk:
                ok1, line1 = _push(repo, [one], ref=pol.mode == "ref", delete=delete, day=day)
                lines.append(line1 if ok1 else f"{line1} [{one[0]}]")
                done += [one[0]] if ok1 else []
            continue
        lines.append(line)
        done += [b for b, _ in chunk] if ok else []
    return lines, done


def _push(repo: str, chunk: list[tuple[str, str]], *, ref: bool, delete: bool, day: str) -> tuple[bool, str]:
    """One atomic push of ``chunk``: each archive ref (``ref``) and each deletion (``delete``) leased on its tip;
    all or nothing. The commits an archive ref needs are fetched first when missing here."""
    specs = [f"{sha}:{archive_ref(b, day)}" for b, sha in chunk] if ref else []
    leases = [f"--force-with-lease=refs/heads/{b}:{sha}" for b, sha in chunk] if delete else []
    specs += [f":refs/heads/{b}" for b, _ in chunk] if delete else []
    missing = [b for b, sha in chunk if ref and not _has_commit(repo, sha)]
    if missing:
        _git(repo, "fetch", "-q", "origin", *[f"refs/heads/{b}" for b in missing], timeout=300)
    ok, msg = tidy._run(repo, "push", "--atomic", *leases, "origin", *specs)
    what = " and ".join(([f"archived to {NAMESPACE}/{day}/"] if ref else []) + (["deleted"] if delete else []))
    return ok, (f"{what} {len(chunk)} branch(es) of origin" if ok else
                f"failed: git push --atomic origin ({len(chunk)} branches, nothing changed): {msg}")


def _bundle(repo: str, slug: str, repo_name: str, branch: str, sha: str, refs: list[str], pol: Policy,
            day: str) -> tuple[bool, str]:
    folder = _store_dir(pol, slug, repo_name) / day
    target = folder / f"{branch}.bundle"
    if not _has_commit(repo, sha):
        _git(repo, "fetch", "-q", "origin", f"refs/heads/{branch}", timeout=300)
        if not _has_commit(repo, sha):
            return False, f"failed: bundle {branch}: its commit {sha[:8]} is not here"
    target.parent.mkdir(parents=True, exist_ok=True)
    if held_by_default(repo, sha, refs):
        target.with_suffix(".sha").write_text(sha + "\n", encoding="utf-8")
        return True, f"archived {branch}: {target.with_suffix('.sha').as_posix()} (the default branch holds it)"
    ref = archive_ref(branch, day)
    _git(repo, "update-ref", ref, sha)
    try:
        ok, msg = tidy._run(repo, "bundle", "create", str(target), ref, *[f"^{r}" for r in refs])
    finally:
        _git(repo, "update-ref", "-d", ref, sha)
    return (ok, f"archived {branch}: {target.as_posix()}" if ok else f"failed: bundle {branch}: {msg}")


@dataclass
class Archived:
    branch: str
    day: str
    sha: str
    kind: str          # ref or bundle
    where: str         # the ref, or the file
    cls: str = ""
    keep: int | None = None   # days, None: forever
    expires: str = ""         # YYYY-MM-DD, '' when kept forever
    expired: bool = False


def archived(r: RepoRef, cfg: config.Config | None = None, *, now: datetime | None = None) -> tuple[list[Archived], str]:
    """(the archives of ``r``: origin's refs/archive/* and the policy's bundles, oldest first; why some could not be
    read). Each with its class, retention and expiry."""
    pol = policy(r.slug, cfg)
    out, note = _remote_archives(r.path)
    out += _bundle_archives(_store_dir(pol, r.slug, r.name))
    for a in out:
        _classify(a, r, pol, now or datetime.now(timezone.utc))
    out.sort(key=lambda a: (a.day, a.branch))
    return out, note


def _remote_archives(repo: str) -> tuple[list[Archived], str]:
    """origin's refs/archive/<day>/<branch>, read now (git ls-remote); why not."""
    try:
        res = _git(repo, "ls-remote", "origin", f"{NAMESPACE}/*")
    except (OSError, subprocess.SubprocessError) as exc:
        return [], f"git ls-remote failed ({type(exc).__name__})"
    err = (res.stderr or "").strip().splitlines()
    note = f"git ls-remote failed ({err[-1] if err else res.returncode})" if res.returncode else ""
    out = []
    for line in res.stdout.splitlines():
        sha, _, name = line.partition("\t")
        parts = name.removeprefix(NAMESPACE + "/").split("/", 1)
        if len(parts) == 2 and DAY.match(parts[0]):
            out.append(Archived(parts[1], parts[0], sha, "ref", name))
    return out, note


def _bundle_archives(base: Path) -> list[Archived]:
    """The bundles and .sha files under ``base``/<day>/<branch>."""
    if not base.is_dir():
        return []
    out = []
    for day_dir in sorted(d for d in base.iterdir() if d.is_dir() and DAY.match(d.name)):
        for f in sorted(x for x in day_dir.rglob("*") if x.suffix in (".bundle", ".sha") and x.is_file()):
            sha = f.read_text(encoding="utf-8").strip() if f.suffix == ".sha" else _bundle_sha(f)
            out.append(Archived(f.relative_to(day_dir).with_suffix("").as_posix(), day_dir.name, sha, "bundle",
                                f.as_posix()))
    return out


def _classify(a: Archived, r: RepoRef, pol: Policy, now: datetime) -> None:
    """Its class (a .sha file was merged when written), retention and expiry; a day that is no date never expires."""
    merged = a.where.endswith(".sha") or (_has_commit(r.path, a.sha) and held_by_default(r.path, a.sha, r.refs))
    a.cls = branch_class(a.branch, merged)
    a.keep = pol.keep(a.cls)
    try:
        start = datetime.strptime(a.day, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        return
    if a.keep:
        end = start + timedelta(days=a.keep)
        a.expires = end.strftime("%Y-%m-%d")
        a.expired = now >= end


def _bundle_sha(f: Path) -> str:
    try:
        res = subprocess.run(["git", "bundle", "list-heads", str(f)], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", timeout=60, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return ""
    return (res.stdout.split() or [""])[0] if res.returncode == 0 else ""


def render_archived(r: RepoRef, items: list[Archived], note: str) -> list[str]:
    head = f"{r.project}: {r.name}" + (f" ({r.slug})" if r.slug else "")
    if r.error:
        return [f"{head}: {r.error}"]
    lines = [f"{head}: {len(items)} archive(s), {sum(a.expired for a in items)} expired" + (f" ({note})" if note else "")]
    for a in items:
        until = f"until {a.expires}" if a.expires else "kept forever"
        lines.append(f"  {'EXPIRED ' if a.expired else ''}{a.day} {a.branch}  {a.sha[:8]}  {a.cls}, {until}  "
                     f"{a.where}")
    return lines


def prune(r: RepoRef, items: list[Archived], env: dict | None = None, scope_args: list[str] | None = None,
          cfg: config.Config | None = None) -> list[str]:
    """Delete ``r``'s expired archives: origin's refs (git push origin --delete), the bundles' files. The owner's:
    only outside a Claude Code session's shell, else the brain queue add that puts it to them."""
    gone = [a for a in items if a.expired]
    if not gone:
        return []
    why = detail.refused(env)
    if why:
        run = ["brain", "branches", "prune", *(scope_args or ["--project", r.project]), "--apply"]
        q = ["brain", "queue", "add", "--kind", "action", "--title", f"Prune the {len(gone)} expired branch archives "
             f"of {r.name}", "--what", f"{' '.join(run)}: the archives past their retention (brain branches archived "
             "lists them)", "--command", " ".join(run), "--item", "wi-brain-repo-auto-delete-branches"]
        return [f"{len(gone)} expired archive(s) left: {why}; put it to {config.owner_of()}: {shlex.join(q)}"]
    lines = []
    refs = [a.where for a in gone if a.kind == "ref"]
    for i in range(0, len(refs), PUSH_CHUNK):
        chunk = refs[i:i + PUSH_CHUNK]
        ok, msg = tidy._run(r.path, "push", "origin", "--delete", *chunk)
        lines.append(f"pruned {len(chunk)} archive ref(s) of origin" if ok else f"failed: prune refs: {msg}")
    for a in gone:
        if a.kind != "bundle":
            continue
        try:
            Path(a.where).unlink()
            lines.append(f"pruned {a.where}")
            _remove_empty(Path(a.where).parent, _store_dir(policy(r.slug, cfg), r.slug, r.name))
        except OSError as exc:
            lines.append(f"failed: prune {a.where}: {exc}")
    return lines


def _remove_empty(folder: Path, stop: Path) -> None:
    while folder != stop and stop in folder.parents:
        try:
            folder.rmdir()
        except OSError:
            return
        folder = folder.parent


def restore(r: RepoRef, branch: str, day: str | None = None, cfg: config.Config | None = None) -> tuple[bool, str]:
    """Put ``branch`` back on origin from its latest archive (``day``: that day's): fetched from origin's archive ref
    or the bundle, then pushed to refs/heads/<branch>. Refused when origin has that branch already."""
    items, note = archived(r, cfg)
    found = [a for a in items if a.branch == branch and (day is None or a.day == day)]
    if not found:
        return False, f"no archive of {branch}{f' on {day}' if day else ''} in {r.name}" + (f" ({note})" if note else "")
    a = found[-1]
    heads, why = remote_heads(r.path)
    if why:
        return False, why
    if branch in heads:
        return False, f"origin already has {branch} (at {heads[branch][:8]}): nothing restored"
    if a.kind == "ref":
        ok, msg = tidy._run(r.path, "fetch", "-q", "origin", a.where)
    elif a.where.endswith(".bundle"):
        ok, msg = tidy._run(r.path, "fetch", "-q", a.where, archive_ref(a.branch, a.day))
    else:
        ok, msg = _has_commit(r.path, a.sha), f"its commit {a.sha[:8]} is not here (git fetch origin first)"
    if not ok:
        return False, f"cannot read the archive {a.where}: {msg}"
    ok, msg = tidy._run(r.path, "push", "origin", f"{a.sha}:refs/heads/{branch}")
    if not ok:
        return False, f"git push origin {branch} failed: {msg}"
    _git(r.path, "fetch", "-q", "origin", f"refs/heads/{branch}:refs/remotes/origin/{branch}")
    return True, f"restored {branch} on origin at {a.sha[:8]} from {a.where}"


def delete_remote(rp_path: str, names: list[str], refs: list[str], cfg: config.Config | None = None,
                  repo_name: str = "") -> list[str]:
    """brain tidy --remote --apply's deletion: origin's branches ``names`` read again now (a branch whose tip the
    default branch no longer holds is kept), each archived per the policy, then deleted. The caller checks the gesture
    (brain.detail.refused)."""
    heads, why = remote_heads(rp_path)
    if why:
        return [f"failed: {why}: nothing deleted"]
    pairs, lines = [], []
    for b in names:
        sha = heads.get(b)
        if not sha:
            continue   # gone already
        if not (_has_commit(rp_path, sha) and held_by_default(rp_path, sha, refs)):
            lines.append(f"kept {b}: it moved since the plan ({sha[:8]} is not merged)")
            continue
        pairs.append((b, sha))
    if not pairs:
        return lines or ["nothing to delete on origin"]
    slug = slug_of(rp_path)
    out, _ = archive(rp_path, slug, repo_name or Path(rp_path).name.lower(), pairs, refs, delete=True, cfg=cfg)
    return lines + out


def archive_command(r: RepoRef, names: list[str], *, delete: bool, env: dict | None = None,
                    scope_args: list[str] | None = None) -> list[str]:
    """``brain branches archive BRANCH...``: archive origin's named branches per the policy (merged or not); with
    ``--delete``, then delete them from origin, the owner's gesture (outside a session's shell only)."""
    if r.error:
        return [f"{r.name}: {r.error}"]
    why = detail.refused(env) if delete else ""
    if why:
        run = ["brain", "branches", "archive", *(scope_args or ["--project", r.project]), "--repo", r.name,
               "--delete", *names]
        q = ["brain", "queue", "add", "--kind", "action", "--title", f"Archive and delete {len(names)} branch(es) "
             f"of {r.name}", "--what", f"{' '.join(run)}: each archived (config.json branches.archive), then "
             "deleted from origin", "--command", " ".join(run), "--item", "wi-brain-repo-auto-delete-branches"]
        return [f"nothing archived or deleted: {why}; put it to {config.owner_of()}: {shlex.join(q)}"]
    return _archive_named(r, names, delete)


def _archive_named(r: RepoRef, names: list[str], delete: bool) -> list[str]:
    heads, why = remote_heads(r.path)
    if why:
        return [f"failed: {why}"]
    missing = [b for b in names if b not in heads]
    keep = [b for b in names if b in (r.default, *tidy.KEEP)]
    lines = [f"skipped {b}: origin has no such branch" for b in missing]
    lines += [f"skipped {b}: the default branch is never archived away" for b in keep]
    pairs = [(b, heads[b]) for b in names if b in heads and b not in keep]
    if pairs and policy(r.slug).mode == "none":
        lines.append("note: config.json branches.archive.mode is none: nothing is kept")
    if pairs:
        out, _ = archive(r.path, r.slug, r.name, pairs, r.refs, delete=delete)
        lines += out
    return lines

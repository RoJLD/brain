"""``brain check --public [--repo DIR] [--remote NAME] [--history] [--engine] [--json]``: nothing private leaves for a
public repo (wi-brain-public-boundary-check). Zero token:
git and the files, read by script.

It runs in the checkout of a public repo (config.json ``public.repos``) from the personal brain's installed engine, so
the lists it reads never leave the private side: the config is the brain's (brain.config), never one in the checked
repo. It refuses, one finding per line, exit code 1:

- ``denied``: a term of ``public.deny`` (people, users, hosts, repos, paths) or one derived from the brain's own
  registries (brain.denylist: its machines, people, projects, specs and modules, ``public.derive``), as brain boundary
  counts it (whole words, case-insensitive, ``/`` and ``\\`` alike, the separators ``-``, ``_`` and a space in every
  spelling, none included); a term inside a longer public name (``public.public_names``, the names of
  ``public.repos``) is that name, not the term: ``acme`` in ``acme-tools`` passes when ``acme-tools`` is
  public (wi-brain-public-check-own-ids);
- ``secret``: a line brain.secretscan matches (a private key block included), unless it carries ``gitleaks:allow``;
  with ``--history``, gitleaks over the commits when it is on the PATH (else the patterns alone, and it says so);
- ``pattern``: the generic shapes of personal data, written here with nothing personal in them: an e-mail address
  outside the example and no-reply domains, a home folder (``/Users/x``, ``C:\\Users\\x``, ``/home/x``) other than a
  placeholder; a line that carries ``public-check:allow`` passes;
- ``file``: a data or sealed file: Parquet, Feather, Arrow, SQLite, DuckDB anywhere; CSV, TSV, JSONL under a data
  folder (``data/``, ``datasets/``, ``raw/``, ``exports/``, ``dumps/``, ``ledger/``); ``*.age``, ``*.gpg``, ``*.pgp``;
  the vault's ``heirs.yaml`` and ``members.yaml``; any file under a ``notes/owner/`` folder, the owner's card and
  dossier (brain.owner: the engine's fixtures of them live elsewhere, with an invented owner); ``.env`` files and key files (``*.pem``, ``*.key``, ``*.p12``,
  ``*.pfx``, ``id_rsa``, ``id_ed25519``); the reference library's binaries, PDF and EPUB (spec-brain-second-brain
  §3.13; a document meant to be published goes under ``public.allow``);
- ``domain``: a domain's own refusals, from its template: ``public.patterns`` (``{name: regex}`` a line must not
  match, a data venue's derived columns say) and ``public.refuse`` (``{glob: reason}`` of files that must not be
  there, the research-IP paths of a split).

- ``graph``: the personal graph's ids and ADR titles (brain.privateids, wi-brain-public-private-ids): an ADR's or a
  DDR's id, any id of another project than the public repo's own (``wi-``, ``adr-``, ``feat-``, ``ddr-``, ``spec-``,
  ``les-``, as a store of the registry holds it), an ADR's title on its first 8 words; in a changelog fragment
  (``packages/brain/changes/``, ``changes/``), also an ADR's title or id that a worktree of the records repo holds and
  the store not yet, a records PR still open (brain.fragmenttitles, wi-brain-fragment-adr-title-lint: Rules.drafts,
  read by :func:`scan_lines` in the tree and, with ``--history``, in the commits read), so that the engine PR is
  refused before the records merge and main fails this check. A PR's title and body are read against both
  (:func:`scan_pr`), its ``Contract:`` line free to name its ADR's id. Also a node of the private scope tree or
  registry, its id with its title, parent or floor (brain.privatetree).

- ``copied``: with ``--history``, a passage of a private repo of this machine (brain.privatecopy,
  wi-brain-public-check-host-and-private-text): 8 words of one of its commit subjects, 12 of one of its documents, in
  what the commits read add, in their messages or in the PR's title and body, unless the remote's default branch
  holds it already, or the default branch of a repo of ``public.published_from`` (a public template). A line that is exactly one the engine writes in every generated README.md or FEATURES.md
  (:func:`generated_lines`) is left out of this check only. The finding names the place and the repo, never the
  passage.

``public.allow`` (``{glob: reason}``) excepts a file from every check but ``secret`` (a licence keeps its author's
name). A ``denied`` term on a line of an append-only file (a journal, a decision log, a graph's nodes) that the remote's
default branch holds word for word passes, counted in a note (:func:`_not_published`). The tracked files are read at HEAD's working tree; ``--history`` adds the lines and the files of every commit
beyond the remote's default branch as last fetched (:func:`history_base`: a branch's commits already pushed are read
too; the whole history before a first push), their messages (every check of a line) and their author's and
committer's e-mail addresses (a no-reply one passes), and the title and body of the branch's open PR (gh; a note says
when they were not read), the remote being ``--remote``, else the one whose URL is in ``public.repos``,
else ``origin``. ``--engine`` checks, in the personal brain's own checkout, the files brain
boundary sends to the engine instead (the extraction's dry run: no history, no stamp).

A green check with ``--history`` writes the stamp ``<BRAIN_HOME>/public-check/<owner>/<repo>/<sha>`` (HEAD's sha, the
repo's GitHub owner and name): the ``public`` guard (brain.guards) refuses a ``git push`` to a repo of
``public.repos`` until every commit it pushes has one. A stamp is a derived file keyed by what it was checked under
(``v`` 2, ``key``: the engine version, the sha256 of config.json's public deny, allow, patterns, refuse and published_from, and
whether gitleaks read the history; wi-brain-public-stamp-binding): the guard refuses one whose key differs from
now's, and one without a key (0.2.5 and older), naming the fix, « rerun brain check --public --history ». Its
``base`` says the range it read, which the merge gate holds against the PR's commits (:func:`base_refusal`,
wi-brain-public-stamp-says-its-range); a check that can state no range stamps nothing.

:func:`gate` is what ``brain check`` runs in a brain or repo with a boundary.yaml (``brain init`` writes one): brain
boundary's check and the ``--engine`` scan, so that what may be published one day holds nothing private from the
first commit (wi-brain-public-ready-init).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

# fragmenttitles, inventory and privatecopy (with tarfile, ast...) are imported where a check reads them: the guard hook
# imports this module on every call and needs none of them (tests/test_perf_imports.py)
from . import boundary, config, diffs, lazyre, paths, privateids, secretscan

if TYPE_CHECKING:
    from . import privatecopy

STAMPS = "public-check"
STAMP_V = 2  # none: no v and no key (up to 0.2.5); 2: keyed by the engine, the rules and gitleaks
NO_STAMP = "has no green brain check --public"
CHECKS = ("denied", "secret", "pattern", "file", "domain", "graph", "copied")
MAX_FILE = 1_000_000
ALLOW_MARK = "public-check:allow"

_EMAIL = lazyre.compile(r"(?<![\w.%+-])([A-Za-z0-9._%+-]+)@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})(?![\w-])")
_EMAIL_LOCAL_OK = {"noreply", "no-reply", "git"}
_EMAIL_DOMAIN_OK = lazyre.compile(r"(?i)(?:^|\.)(?:example\.(?:com|org|net)|example|invalid|test|localhost|"
                                  r"noreply\.github\.com)$")
_HOME = lazyre.compile(r"(?i)(?:\b[A-Z]:[\\/]+Users|(?<![\w.-])/Users|(?<![\w.-])/home)[\\/]+([A-Za-z0-9._-]+)")
_HOME_PLACEHOLDERS = {"user", "username", "you", "your", "name", "me", "runner", "example", "public", "default",
                      "shared", "x", "someone"}
_ALWAYS = {".parquet": "Parquet data", ".feather": "Feather data", ".arrow": "Arrow data", ".sqlite": "a SQLite base",
           ".sqlite3": "a SQLite base", ".db": "a database file", ".duckdb": "a DuckDB base",
           ".age": "a sealed file", ".gpg": "a sealed file", ".pgp": "a sealed file",
           ".pem": "key material", ".key": "key material", ".p12": "key material", ".pfx": "key material",
           ".pdf": "a library binary (PDF)", ".epub": "a library binary (EPUB)"}
_UNDER_DATA = {".csv": "CSV", ".tsv": "TSV", ".jsonl": "JSON lines", ".ndjson": "JSON lines"}
_DATA_DIRS = {"data", "datasets", "raw", "exports", "dumps", "ledger", "ledgers"}
_NAMES = {"heirs.yaml": "the vault's heirs", "members.yaml": "the vault's members", ".env": "an environment file",
          "id_rsa": "a private key", "id_ed25519": "a private key"}


class PublicError(Exception):
    """Not a git checkout, or HEAD unreadable (exit code 2)."""


@dataclass(frozen=True)
class Finding:
    check: str
    path: str
    line: int
    what: str
    commit: str = ""

    def text(self) -> str:
        where = f"{self.commit[:8]}:" if self.commit else ""
        return f"{where}{self.path}" + (f":{self.line}" if self.line else "") + f": {self.check}: {self.what}"


# --- the repo and its stamp ---

def repo_slug(url: str) -> str:
    """``owner/name`` of a GitHub remote URL (https, ssh or scp-like, ``.git`` or not), else ''."""
    m = re.search(r"github\.com[:/]+([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$", (url or "").strip())
    return f"{m.group(1)}/{m.group(2)}" if m else ""


def public_repos(cfg: config.Config) -> list[str]:
    pub = cfg.data.get("public") if isinstance(cfg.data.get("public"), dict) else {}
    repos = pub.get("repos")
    return [r for r in repos if isinstance(r, str) and r] if isinstance(repos, list) else []


def published_from(cfg: config.Config) -> list[str]:
    """public.published_from: the public repos whose published text is no copy in another public repo
    (brain.privatecopy), each once."""
    pub = cfg.data.get("public") if isinstance(cfg.data.get("public"), dict) else {}
    names = pub.get("published_from")
    return list(dict.fromkeys(n for n in names if isinstance(n, str) and n)) if isinstance(names, list) else []


def engine_repo(cfg: config.Config) -> str:
    """The public repo the engine side leaves for: config.json engine.repo when it is one of public.repos, else the
    first of them, else ''."""
    engine = cfg.data.get("engine") if isinstance(cfg.data.get("engine"), dict) else {}
    repo = engine.get("repo") if isinstance(engine.get("repo"), str) else ""
    return repo if is_public(repo, cfg) else (public_repos(cfg) or [""])[0]


def is_public(slug: str, cfg: config.Config) -> bool:
    return bool(slug) and slug.lower() in {r.lower() for r in public_repos(cfg)}


def _git(repo: Path, *args: str, timeout: float = 60) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, timeout=timeout,
                          stdin=subprocess.DEVNULL)


def _out(repo: Path, *args: str) -> str:
    r = _git(repo, *args)
    return r.stdout.decode("utf-8", "replace").strip() if r.returncode == 0 else ""


def remote_of(repo: Path, cfg: config.Config, name: str = "") -> tuple[str, str]:
    """(remote name, owner/name): ``name``, else the remote whose URL is a public repo, else origin."""
    names = _out(repo, "remote").split()
    if name:
        return name, repo_slug(_out(repo, "remote", "get-url", name))
    for n in names:
        slug = repo_slug(_out(repo, "remote", "get-url", n))
        if is_public(slug, cfg):
            return n, slug
    return ("origin", repo_slug(_out(repo, "remote", "get-url", "origin"))) if "origin" in names else ("", "")


def stamp_path(slug: str, sha: str) -> Path:
    owner, _, name = slug.partition("/")
    return paths.brain_home() / STAMPS / owner.lower() / name.lower() / sha


def stamped(slug: str, sha: str) -> bool:
    """A stamp file exists for ``sha``, whatever its key: :func:`stamp_refusal` is what the guard asks."""
    return bool(slug and sha) and stamp_path(slug, sha).is_file()


def gitleaks_exe() -> str | None:
    return shutil.which("gitleaks")


def rules_hash(cfg: config.Config) -> str:
    """sha256 of the rules a check applies from config.json: public.deny (as brain.config reads it), allow, patterns
    and refuse, and published_from when it names a repo (a config without it keeps the hash it had), in a canonical
    form (key order and whitespace do not count)."""
    pub = cfg.data.get("public") if isinstance(cfg.data.get("public"), dict) else {}

    def as_map(key: str) -> dict:
        v = pub.get(key)
        return {str(k): str(x) for k, x in v.items()} if isinstance(v, dict) else {}

    canon = {"deny": [list(t) for t in config.deny_terms(cfg)], "allow": config.allowed(cfg),
             "patterns": as_map("patterns"), "refuse": as_map("refuse")}
    if sources := published_from(cfg):
        canon["published_from"] = sorted(s.lower() for s in sources)
    return hashlib.sha256(json.dumps(canon, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def stamp_key(cfg: config.Config, gitleaks: bool) -> dict:
    """What a stamp is valid for (spec-brain-data-compat N2, wi-brain-public-stamp-binding): the engine version that
    checked, the hash of the rules it applied, and whether gitleaks read the history."""
    from . import __version__
    return {"engine": __version__, "rules": rules_hash(cfg), "gitleaks": bool(gitleaks)}


def stamp_refusal(slug: str, sha: str, cfg: config.Config) -> str:
    """Why the stamp of ``sha`` does not let it be pushed now, '' when it does: none, unreadable, of the old format
    (no key), made by another engine version, under other rules, or with gitleaks where it is now missing (or the
    other way round). Never raises: anything unexpected refuses (the guard fails closed)."""
    try:
        return _stamp_refusal(slug, sha, cfg)
    except Exception as exc:  # noqa: BLE001 - a deeply nested file (RecursionError) or any other surprise refuses
        return f"has an unreadable stamp ({type(exc).__name__})"


def _stamp_refusal(slug: str, sha: str, cfg: config.Config) -> str:
    f = stamp_path(slug, sha) if slug and sha else None
    try:
        data = json.loads(f.read_text(encoding="utf-8")) if f else None
    except FileNotFoundError:
        data = None
    except (OSError, ValueError):
        return "has an unreadable stamp"
    if data is None:
        return NO_STAMP
    v = data.get("v") if isinstance(data, dict) else None
    if isinstance(v, int) and not isinstance(v, bool) and v > STAMP_V:
        return f"has a stamp written by a newer brain (v {v}, this engine knows v {STAMP_V})"
    key = data.get("key") if isinstance(data, dict) else None
    if not isinstance(key, dict) or v != STAMP_V:
        return "has a stamp of an older format (no ruleset key)"
    now = stamp_key(cfg, gitleaks_exe() is not None)
    if key.get("engine") != now["engine"]:
        return (f"was stamped by brain {key.get('engine')}, not this brain {now['engine']} (if a rerun does not clear "
                "it, the hook and the brain command run different engine copies: brain sync)")
    if key.get("rules") != now["rules"]:
        return ("was stamped under other rules (config.json public.deny, allow, patterns, refuse or published_from changed since, or "
                "the scope tree that public.deny_from_tree reads, or a registry public.derive reads: a new machine, "
                "project, person, spec or module)")
    if key.get("gitleaks") is not now["gitleaks"]:
        return ("was stamped without gitleaks, which is now on the PATH (if the check says gitleaks failed, fix it "
                "or take it off the PATH)" if now["gitleaks"] else
                "was stamped with gitleaks, which is no longer on the PATH")
    return ""


# --- the checks ---

@dataclass
class Rules:
    terms: list[tuple[str, str, re.Pattern]]
    allow: list[re.Pattern]
    patterns: list[tuple[str, re.Pattern]]
    refuse: list[tuple[str, re.Pattern, str]]
    errors: list[str]
    any_term: re.Pattern | None = None   # every term in one regex: a line none matches skips the terms one by one
    graph: privateids.Index | None = None   # the personal graph's ids and ADR titles (rules(cfg, slug))
    public: re.Pattern | None = None   # the public names (rules(cfg)): a denied term inside one is masked
    drafts: object = None   # brain.fragmenttitles.Drafts: the records worktrees' ADRs, for the fragments (check())
    tree: dict | None = None   # brain.privatetree.Nodes: the private scope tree and registry (rules(cfg, slug))

    def __post_init__(self) -> None:
        if self.any_term is None and self.terms:
            self.any_term = re.compile(r"(?i)(?<![A-Za-z0-9_])(?:" + "|".join(
                boundary.term_body(t) for _, t, _ in self.terms) + r")(?![A-Za-z0-9_])")

    def allowed(self, path: str) -> bool:
        return any(rx.match(path) for rx in self.allow)

    def denied(self, rx: re.Pattern, flat: str) -> bool:
        """Whether the term ``rx`` is in ``flat`` outside the public names: a match that a longer public name's match
        holds whole (``acme`` in ``acme-tools``) is that name, not the term."""
        spans = [m.span() for m in self.public.finditer(flat)] if self.public is not None else []
        return any(not any(a <= m.start() and m.end() <= b and b - a > m.end() - m.start() for a, b in spans)
                   for m in rx.finditer(flat))


def public_names(cfg: config.Config) -> list[str]:
    """The names a line may hold although a denied term is derived inside them (wi-brain-public-check-own-ids): the
    keys of public.public_names and the names of the public.repos (their owner and repo), the names brain.denylist
    never derives."""
    from . import denylist
    names = list(denylist.public_names(cfg))
    names += [p for r in public_repos(cfg) for p in r.split("/") if p]
    return list(dict.fromkeys(n for n in names if n.strip()))


def public_regex(names: list[str]) -> re.Pattern | None:
    """One regex of ``names`` in every spelling (brain.boundary.term_body), the longest first; None for none."""
    if not names:
        return None
    body = "|".join(boundary.term_body(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(r"(?i)(?<![A-Za-z0-9_])(?:" + body + r")(?![A-Za-z0-9_])")


def rules(cfg: config.Config, slug: str = "", quick: bool = False) -> Rules:
    """The rules of config.json, and the personal graph's ids the public repo ``slug`` refuses (brain.privateids),
    read only for a repo of public.repos: a caller without the repo (a render, a PR body) checks no graph id, since
    which ids are its own depends on the repo. ``quick``: the ids by brain.privateids.quick, for one call of the guard
    hook (:func:`scan_lines` finds the same)."""
    pub = cfg.data.get("public") if isinstance(cfg.data.get("public"), dict) else {}
    patterns, errors = [], []
    for name, rx in (pub.get("patterns") or {}).items() if isinstance(pub.get("patterns"), dict) else []:
        try:
            patterns.append((str(name), re.compile(str(rx))))
        except re.error as exc:
            errors.append(f"config.json public.patterns {name}: {exc}")
    refuse = [(g, boundary.glob_regex(g), str(why)) for g, why in (pub.get("refuse") or {}).items()] \
        if isinstance(pub.get("refuse"), dict) else []
    graph = (privateids.quick if quick else privateids.index)(cfg.root, slug) if is_public(slug, cfg) else None
    errors += graph.errors if graph is not None else []
    tree = _tree(cfg, errors) if graph is not None else None
    return Rules([(cat, t, boundary.term_regex(t)) for cat, t in config.deny_terms(cfg)],
                 [boundary.glob_regex(g) for g in config.allowed(cfg)], patterns, refuse, errors, graph=graph or None,
                 public=public_regex(public_names(cfg)), tree=tree)


def _tree(cfg: config.Config, errors: list[str]) -> dict | None:
    from . import privatetree
    try:
        return privatetree.nodes(cfg) or None
    except Exception as exc:   # noqa: BLE001 - an unreadable registry: the deny terms' own reading refuses too
        errors.append(f"the scope tree's nodes are not checked ({type(exc).__name__})")
        return None


def _generic(line: str) -> list[str]:
    out = []
    for m in _EMAIL.finditer(line):
        local, domain = m.group(1), m.group(2)
        if line[max(0, m.start() - 3):m.start()].endswith("//"):
            continue  # a URL's user (https://user@host): a credential is the secrets' check
        if local.lower() not in _EMAIL_LOCAL_OK and not _EMAIL_DOMAIN_OK.search(domain):
            out.append(f"an e-mail address ({m.group(0)})")
    for m in _HOME.finditer(line):
        if m.group(1).lower() not in _HOME_PLACEHOLDERS:
            out.append(f"a home folder ({m.group(0)})")
    return out


def scan_lines(path: str, lines, r: Rules, commit: str = "") -> list[Finding]:
    """The findings of ``lines`` ((number, text) pairs) of the file ``path``."""
    out: list[Finding] = []
    allowed = r.allowed(path)
    if r.tree and not allowed:
        from . import privatetree
        lines = list(lines)
        kept = [(n, "" if ALLOW_MARK in line else line) for n, line in lines]
        out += [Finding("graph", path, n, what, commit) for n, what in privatetree.find(kept, r.tree)]
    for n, line in lines:
        flat = line.replace("\\", "/")
        if not allowed and r.any_term is not None and r.any_term.search(flat):
            for cat, term, rx in r.terms:
                if r.denied(rx, flat):
                    out.append(Finding("denied", path, n, f"{cat} term {term!r}", commit))
        if not allowed and r.graph:   # apart from the terms' prefilter: a line with no denied term may hold an id
            out += [Finding("graph", path, n, what, commit) for what in privateids.find(line, r.graph)]
        out += [] if allowed else _draft_findings(path, n, line, r, commit)
        out += [Finding("secret", path, n, f"looks like a secret ({name})", commit)
                for name in secretscan.find_in_line(line, path)[:1]]
        if allowed or ALLOW_MARK in line:
            continue
        out += [Finding("pattern", path, n, what, commit) for what in _generic(line)]
        out += [Finding("domain", path, n, f"matches public.patterns {name}", commit)
                for name, rx in r.patterns if rx.search(line)]
    return out


# The line a pull request must hold to change a public contract (brain.contracts): it names the owner's decision by id.
_PR_CONTRACT = lazyre.compile(r"(?i)^[ \t>*-]*Contract:")
_PR_ADR = lazyre.compile(r"(?i)(?<![\w-])adr-[\w.-]+")


def scan_pr(path: str, rows, r: Rules) -> list[Finding]:
    """The findings of a pull request's title and body (or another text of gh): every check of a line, the graph's ids and
    ADR titles among them, those of the records not merged or not pulled yet too (``r.drafts``). A ``Contract:`` line
    may name its ADR's id, never its title (wi-brain-public-check-pr-text-graph)."""
    from . import fragmenttitles
    rows = list(rows)
    out = scan_lines(path, rows, replace(r, graph=None, drafts=None))
    if r.graph is None and r.drafts is None:
        return out
    for n, line in rows:
        text = _PR_ADR.sub("", line) if _PR_CONTRACT.match(line) else line
        found = fragmenttitles.find(text, r.graph, r.drafts) if r.drafts is not None else privateids.find(text, r.graph)
        out += [Finding("graph", path, n, what) for what in found]
    return out


def _draft_findings(path: str, n: int, line: str, r: Rules, commit: str) -> list[Finding]:
    """The ``graph`` findings of a changelog fragment's line against the records worktrees' ADRs not in the store yet
    (``r.drafts``, a records PR still open: brain.fragmenttitles); none for another file or without drafts."""
    from . import fragmenttitles
    if r.drafts is None or not fragmenttitles.is_fragment(path):
        return []
    return [Finding("graph", path, n, fragmenttitles.reword(what), commit)
            for what in fragmenttitles.find(line, None, r.drafts)]


def with_drafts(r: Rules, cfg: config.Config, files: list[str], history: bool) -> None:
    """``r.drafts`` read when the graph is checked and a fragment may be read: one tracked, or the history."""
    from . import fragmenttitles
    if r.graph is not None and (history or any(fragmenttitles.is_fragment(f) for f in files)):
        r.drafts = fragmenttitles.drafts(cfg, r.graph)


_OWNERS = lazyre.compile(r"/notes/owner/(?:card\.|dossier/)")   # brain.owner's two formats, in clear or sealed


def file_finding(path: str, r: Rules, commit: str = "") -> Finding | None:
    """The finding of the file ``path`` itself: a data, sealed or key file, or a path a domain refuses."""
    if r.allowed(path):
        return None
    parts = path.lower().split("/")
    name = parts[-1]
    ext = os.path.splitext(name)[1]
    what = _NAMES.get(name) or ("an environment file" if name.startswith(".env.") else "") or _ALWAYS.get(ext, "")
    if not what and _OWNERS.search(f"/{path.lower()}"):
        what = "the owner's card or dossier"
    if not what and ext in _UNDER_DATA and _DATA_DIRS & set(parts[:-1]):
        what = f"{_UNDER_DATA[ext]} under a data folder"
    if what:
        return Finding("file", path, 0, what, commit)
    for glob, rx, why in r.refuse:
        if rx.match(path):
            return Finding("domain", path, 0, f"refused by public.refuse {glob} ({why})", commit)
    return None


def scan_tree(repo: Path, files: list[str], r: Rules) -> tuple[list[Finding], list[str]]:
    """The findings of the working tree's ``files``, and the files not read (binary, too large or missing)."""
    out, unread = [], []
    for path in files:
        f = file_finding(path, r)
        if f:
            out.append(f)
        full = repo / path
        try:
            if full.is_symlink():   # git keeps a link's target as its text: scanned, never followed
                out += scan_lines(path, [(1, os.readlink(full))], r)
                continue
            if not full.is_file() or full.stat().st_size > MAX_FILE:
                unread.append(path)
                continue
            text = full.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            unread.append(path)
            continue
        out += scan_lines(path, enumerate(text.splitlines(), 1), r)
    return out, unread


def _log(repo: Path, args: list[str]) -> str:
    """git's output for ``args``; :class:`PublicError` when git fails (a history that cannot be read is never read
    as empty: it would stamp what was not checked)."""
    r = _git(repo, *args, timeout=300)
    if r.returncode != 0:
        raise PublicError(f"git {' '.join(diffs.shown(args))}: {r.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return r.stdout.decode("utf-8", "replace")


def scan_history(repo: Path, rev_range: list[str], r: Rules, text: bool = False) -> tuple[list[Finding], int]:
    """The findings of the lines and files the commits of ``rev_range`` add, and how many commits it holds.
    ``text``: every file's patch as text, whatever its attributes say (``-diff`` would show « Binary files differ »
    and hide its lines: a PR's own .gitattributes, when the check runs on someone else's head)."""
    shas = _log(repo, ["rev-list", *rev_range]).split()
    if not shas:
        return [], 0
    out: list[Finding] = []
    log = _log(repo, diffs.argv("log", "-p", *(["--text"] if text else []), "--cc", "-U0", "--no-renames",
                                "--format=%x00%H", *rev_range))
    for commit, files in diffs.log_records(log):   # brain.diffs: the engine's one reader
        for f in files:
            if f.new and (lines := _patch_lines(repo, commit, f, text)):
                out.extend(scan_lines(f.new, lines, r, commit))
    names = _log(repo, [*diffs.CONFIG, "log", "--name-only", "--diff-filter=AMR", "--no-renames", "--format=%x00%H",
                        *rev_range])
    commit = ""
    for raw in names.splitlines():
        if raw.startswith("\0"):
            commit = raw[1:].strip()
        elif raw.strip():
            f = file_finding(raw.strip(), r, commit)
            if f:
                out.append(f)
    return out + scan_messages(repo, rev_range, r), len(shas)


def _patch_lines(repo: Path, commit: str, f: diffs.FileDiff, text: bool) -> list[tuple[int, str]]:
    """The lines ``commit`` adds to ``f``. With ``text``, a merge's own file that git shows as binary all the same
    (``--text`` changes nothing in a combined patch) is read against each parent: the lines none of them has."""
    if not (text and f.binary):
        return f.added()
    parents = _log(repo, ["rev-list", "--parents", "-n", "1", commit]).split()[1:]
    sides = []
    for parent in parents if len(parents) > 1 else []:
        patch = _log(repo, diffs.argv("diff", "--text", "-U0", "--no-renames", parent, commit, "--", f":(literal){f.new}"))
        sides.append({row for g in diffs.parse(patch) for row in g.added()})
    return sorted(set.intersection(*sides)) if sides else f.added()


def scan_messages(repo: Path, rev_range: list[str], r: Rules) -> list[Finding]:
    """The findings of the commits' messages (path ``<message>``: every check of a line) and of their author's and
    committer's e-mail addresses (path ``<author>``: the generic e-mail shape; a no-reply address passes). A name is
    not checked: the owner signs a public commit as they sign its licence."""
    log = _log(repo, ["log", "--format=%x00%H%x00%ae%x00%ce%x00%B%x01", *rev_range])
    out: list[Finding] = []
    for record in log.split("\x01"):
        parts = record.lstrip("\r\n").split("\0")
        if len(parts) < 5:
            continue
        _, commit, author, committer, body = parts[:5]
        out += scan_lines("<message>", enumerate(body.strip("\r\n").splitlines(), 1), r, commit)
        for email in dict.fromkeys((author, committer)):
            out += [Finding("pattern", "<author>", 0, what, commit) for what in _generic(email)]
    return out


# --- the text copied from a private repo, and the PR's text (wi-brain-public-check-host-and-private-text) ---

def _messages(repo: Path, rev_range: list[str]) -> list[tuple[str, str]]:
    """(sha, message) of the commits of ``rev_range``."""
    log = _log(repo, ["log", "--format=%H%x00%B%x01", *rev_range])
    parts = (r.lstrip("\r\n").partition("\0") for r in log.split("\x01"))
    return [(sha, body) for sha, _, body in parts if sha]


def passages(repo: Path, rev_range: list[str], text: bool = False) -> list[privatecopy.Passage]:
    """What the commits of ``rev_range`` publish: each file's added lines (a merge's own, ``--cc``: what resolving a
    conflict wrote), and each message; ``text`` as :func:`scan_history`'s."""
    from . import privatecopy
    out = [privatecopy.Passage("<message>", tuple(enumerate(body.splitlines(), 1)), sha)
           for sha, body in _messages(repo, rev_range)]
    log = _log(repo, diffs.argv("log", "-p", *(["--text"] if text else []), "--cc", "-U0", "--no-renames",
                                "--format=%x00%H", *rev_range))
    return out + [privatecopy.Passage(f.new, tuple(_patch_lines(repo, commit, f, text)), commit)
                  for commit, files in diffs.log_records(log) for f in files if f.new]


def generated_lines() -> frozenset[str]:
    """The fixed lines the engine writes in every generated README.md and FEATURES.md, whole: a private repo with
    such a file holds them too, and they say nothing of it. (features imports this module: read here, not above.)"""
    from . import features, readme
    return frozenset({readme.BANNER, features.LEGEND, features.DOMAIN_HEAD})


def copied(found: list[privatecopy.Passage], r: Rules, cfg: config.Config, slug: str, repo: Path | None,
           remote: str) -> tuple[list[Finding], str]:
    """(the ``copied`` findings of the passages, a note on what was compared); a file of public.allow, a line marked
    :data:`ALLOW_MARK`, a line that is exactly one of :func:`generated_lines` and a frozen store
    (inventory.frozen_store: what a release's own commands wrote, and write in a private project too) are not read.
    PublicError when a private repo here cannot be read."""
    from . import inventory, privatecopy
    fixed = generated_lines()
    kept = [privatecopy.Passage(p.path, tuple((n, t) for n, t in p.rows if ALLOW_MARK not in t and t not in fixed),
                                p.commit)
            for p in found if not (r.allowed(p.path) or inventory.frozen_store(p.path))]
    try:
        done = privatecopy.compare(kept, cfg, slug, repo, remote)
    except privatecopy.CopyError as exc:
        raise PublicError(f"the private repos cannot be compared: {exc}; repair that checkout, or name the repo in "
                          "config.json public.public_names when it is public") from exc
    note = (f"private repos compared: {done.repos}" + (f" ({done.absent} of the registry not on this machine: not "
                                                        "compared)" if done.absent else "")
            + (f" ({done.no_git} folder(s) in no git checkout: not compared)" if done.no_git else "")
            + (f"; public.published_from not read, its text counts as private: {', '.join(done.unread)} (in public.repos, "
               "a checkout the registry names, its default branch fetched?)" if done.unread else "")) if kept else ""
    return [Finding("copied", c.path, c.line, c.what, c.commit) for c in done.copies], note


def gh_prs(repo: Path, slug: str, branch: str) -> list[dict] | None:
    """The open PRs of ``branch`` ({number, title, body}), None when gh is missing, offline or not logged in."""
    exe = shutil.which("gh")
    if not exe:
        return None
    try:
        p = subprocess.run([exe, "pr", "list", "--repo", slug, "--head", branch, "--state", "open", "--json",
                            "number,title,body"], cwd=repo, capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
        rows = json.loads(p.stdout.decode("utf-8", "replace")) if p.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else None


def pr_passages(repo: Path, slug: str, body: str | None) -> tuple[list[privatecopy.Passage], str]:
    """(the PR's text to check, a note): ``body`` when it is given (``--pr-body``, before the PR is opened), else the
    title and body of the branch's open PRs."""
    from . import privatecopy
    if body is not None:
        return [privatecopy.Passage("<PR body>", tuple(enumerate(body.splitlines(), 1)))], ""
    branch = _out(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if branch == "HEAD":
        return [], "a detached HEAD: no PR's title and body were read; --pr-body FILE checks them"
    if branch in ("", "main", "master"):
        return [], ""
    rows = gh_prs(repo, slug, branch)
    if rows is None:
        return [], ("the branch's PR was not read (gh is missing, offline or not logged in): its title and body are "
                    "not checked; --pr-body FILE checks them")
    return [privatecopy.Passage(f"<PR {row.get('number')}>", tuple(enumerate(
        [str(row.get("title") or ""), *str(row.get("body") or "").splitlines()]))) for row in rows], ""


def gitleaks_history(repo: Path, rev_range: list[str]) -> list[Finding] | None:
    """gitleaks over the commits of ``rev_range`` (``git``, then the older ``detect``): its findings, or None when
    it is not on the PATH or fails."""
    import tempfile
    exe = gitleaks_exe()
    if not exe:
        return None
    opts = " ".join(rev_range)
    with tempfile.TemporaryDirectory() as tmp:
        report = os.path.join(tmp, "report.json")
        for sub in (["git", f"--log-opts={opts}"], ["detect", "--source", ".", f"--log-opts={opts}"]):
            try:
                res = subprocess.run([exe, *sub, "--redact", "--no-banner", "--exit-code", "1", "--report-format",
                                      "json", "--report-path", report], cwd=repo, capture_output=True, timeout=300,
                                     stdin=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError):
                return None
            if res.returncode == 0:
                return []
            if res.returncode == 1 and os.path.exists(report):
                with open(report, encoding="utf-8") as fh:
                    found = json.load(fh) or []
                return [Finding("secret", str(f.get("File")), int(f.get("StartLine") or 0),
                                f"gitleaks {f.get('RuleID')}", str(f.get("Commit") or "")) for f in found]
    return None


def _dedupe(found: list[Finding]) -> list[Finding]:
    """One finding per check, file, line and what: a line the tree and a commit both hold shows once (the tree's)."""
    seen, out = set(), []
    for f in found:
        key = (f.check, f.path, f.what) if f.commit else (f.check, f.path, f.line, f.what)
        tree_key = (f.check, f.path, f.what)
        if key in seen or (f.commit and tree_key in seen):
            continue
        seen.update({key, tree_key})
        out.append(f)
    return out


def history_base(repo: Path, remote: str) -> tuple[str | None, str]:
    """(the sha the check's history stops at, its name): the default branch of ``remote`` as last fetched
    (brain.privatecopy.published_ref), not every branch it holds: a commit already pushed on a pull request's branch is
    one the merge gate asks about (wi-brain-public-stamp-says-its-range). ('', '') when ``remote`` has no branch here
    (a first push: the whole history); (None, '') when it has some and none is known as its default one."""
    from . import privatecopy
    try:
        ref = privatecopy.published_ref(repo, remote)
    except privatecopy.CopyError as exc:
        raise PublicError(f"the branches of {remote} cannot be read: {exc}") from exc
    if ref:
        sha = _git_out(repo, "rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").decode("ascii").strip()
        return sha, _out(repo, "rev-parse", "--abbrev-ref", ref) or ref
    tracked = remote and _git_out(repo, "for-each-ref", "--count=1", f"refs/remotes/{remote}").strip()
    return (None, "") if tracked else ("", "")


def shallow(repo: Path) -> bool:
    """Whether ``repo`` is a shallow clone (or git cannot say it is not): its history is cut, so neither what a check
    read of it nor what two commits share can be told there."""
    return _out(repo, "rev-parse", "--is-shallow-repository") != "false"


def check(repo: Path, cfg: config.Config | None = None, *, history: bool = False, remote: str = "",
          engine: bool = False, pr_body: str | None = None, since: str = "", slug: str = "") -> dict:
    """The findings of ``repo``, with what was read: {repo, slug, remote, head, files, unread, commits, gitleaks,
    findings, counts, notes, base, base_name, no_range}. ``since`` (a commit's sha): the history read is
    ``HEAD --not since`` instead of the commits beyond the remote's default branch (:func:`check_head`: a PR's
    commits beyond its base); ``slug``: the repo's owner/name when the remote's URL does not say it. ``base``: the sha
    whose commits the history read left out, '' when it was read whole, None when no range can be stated (then nothing is stamped, and
    ``no_range`` says why: a shallow clone, a default branch unknown here)."""
    cfg = cfg or config.load()
    top = _out(repo, "rev-parse", "--show-toplevel")
    if not top:
        raise PublicError(f"{repo}: not a git checkout")
    from . import denylist
    try:   # a registry that cannot be read: no check under a shorter list (the guards refuse too)
        denylist.terms(cfg)
    except denylist.DeriveError as exc:
        raise PublicError(f"the deny terms cannot be derived from the registries: {exc}; fix it (brain check "
                          "--all), or narrow config.json public.derive") from exc
    repo = Path(top)
    head = _out(repo, "rev-parse", "--verify", "HEAD")
    notes: list[str] = []
    if engine:
        try:
            files = boundary.report(repo, cfg)["by_side"]["engine"]
        except boundary.BoundaryError as exc:
            raise PublicError(str(exc)) from exc
        name, slug = "", engine_repo(cfg)
    else:
        files = boundary.tracked(repo)
        name, found = remote_of(repo, cfg, remote)
        slug = slug or found
        if not is_public(slug, cfg):
            notes.append(f"{slug or 'this checkout'} is not in config.json public.repos: checked all the same, "
                         "not stamped")
    r = rules(cfg, slug)
    notes = list(r.errors) + notes
    if not config.deny_terms(cfg):
        notes.append("config.json has no public.deny: no private term is looked for")
    with_drafts(r, cfg, files, history and not engine)   # the fragments, of the tree and of the history
    found, unread = scan_tree(repo, files, r)
    if not engine:
        found, held = _not_published(repo, name, found)
        if held:
            notes.append(f"{held} line(s) of append-only files hold a denied term and pass: {name}'s default branch "
                         "publishes them already, word for word")
    commits, leaks, failed = 0, None, False
    base, base_name, no_range = None, "", ""
    if history and not engine and head:
        base, base_name = (since, since[:8]) if since else history_base(repo, name)
        rev_range = (["HEAD", "--not", f"--remotes={name}"] if base is None else ["HEAD", "--not", base] if base
                     else ["HEAD"])
        if shallow(repo):   # first: the commits past its cut are read nowhere, whatever the base
            base, no_range = None, "a shallow clone"
            notes.append("a shallow clone: its history is cut, so the commits past the cut were not read; run git "
                         "fetch --unshallow, then rerun")
        elif base is None:
            no_range = f"the default branch of {name} is unknown here"
            notes.append(f"{no_range}: only the commits {name} lacks were read, not those of the branch pushed "
                         f"already; run git remote set-branches --add {name} <default branch> && git fetch {name}, "
                         f"<default branch> being its name on {name} (git ls-remote --symref {name} HEAD says it), "
                         f"then, when it is not main, git remote set-head {name} --auto; then rerun. A name {name} "
                         f"does not have makes each later fetch fail: git remote set-branches {name} <the branches "
                         f"you want>, without --add, writes the list again")
        hist, commits = scan_history(repo, rev_range, r, text=bool(since))
        found += hist
        pr, unseen = pr_passages(repo, slug, pr_body) if is_public(slug, cfg) or pr_body is not None else ([], "")
        found += [f for p in pr for f in scan_pr(p.path, p.rows, r)]
        copies, compared = copied((passages(repo, rev_range, text=bool(since)) if commits else []) + pr, r, cfg,
                                  slug, repo, name)
        found += copies
        notes += [n for n in (unseen, compared) if n]
        # no commit to read: gitleaks counts as run when it is there (the stamp's key says what the push will find)
        leaks = (gitleaks_history(repo, (["--text"] if since else []) + rev_range) if commits   # attributes: as above
                 else ([] if gitleaks_exe() else None))
        found += leaks or []
        failed = leaks is None and gitleaks_exe() is not None
        if failed:
            notes.append("gitleaks is on the PATH but failed: nothing is stamped (the push guard would refuse a stamp "
                         "made without it); fix gitleaks or take it off the PATH, then rerun")
        elif leaks is None:
            notes.append("gitleaks is not on the PATH: the history's secrets by brain.secretscan's patterns only")
    found = _dedupe(found)
    notes += _pending_allow(cfg, found)
    return {"repo": str(repo), "slug": slug, "remote": name, "head": head, "engine": engine, "history": history,
            "files": len(files), "unread": unread, "commits": commits, "gitleaks": leaks is not None,
            "gitleaks_failed": failed, "base": base, "base_name": base_name, "no_range": no_range,
            "findings": [asdict(f) for f in found],
            "counts": {c: sum(1 for f in found if f.check == c) for c in CHECKS}, "notes": notes}


# The files a brain only adds to, in a public repo that is one (a journal, a decision log, a graph's nodes): a line
# published there is never rewritten.
_GROWN = lazyre.compile(r"(?:^|/)(?:(?:journal|decisions|scientific_decisions)\.md|(?:journal|decisions)/[^/]+\.md|"
                              r"graph/(?:nodes|edges)/[^/]+\.yaml)$")


def _not_published(repo: Path, remote: str, found: list[Finding]) -> tuple[list[Finding], int]:
    """(the tree's findings without the denied terms of a line that an append-only file holds, word for word, on
    ``remote``'s default branch as last fetched already, how many went): what is published there stays (the owner's
    answer), and rewriting it would unpublish nothing. Any other line, and any other check, stays refused."""
    from . import privatecopy
    due = {f.path for f in found if f.check == "denied" and _GROWN.search(f.path)}
    try:
        ref = privatecopy.published_ref(repo, remote) if due else ""
    except privatecopy.CopyError:
        ref = ""
    if not ref:
        return found, 0
    held: dict[str, tuple[list[str], set[str]]] = {}
    for path in due:
        old = _git(repo, "show", f"{ref}:{path}")
        try:
            here = (repo / path).read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        if old.returncode == 0:
            held[path] = here, set(old.stdout.decode("utf-8", "replace").splitlines())
    kept = [f for f in found if not (f.check == "denied" and f.path in held and f.line <= len(held[f.path][0])
                                     and held[f.path][0][f.line - 1] in held[f.path][1])]
    return kept, len({(f.path, f.line) for f in found}) - len({(f.path, f.line) for f in kept})


def _pending_allow(cfg: config.Config, found: list[Finding]) -> list[str]:
    """What to do when a finding's file is under a public.allow entry that this brain has not taken yet: one written in
    another worktree of it (its PR not merged), or merged and not pulled here (wi-brain-public-allow-order)."""
    from . import privatecopy, tidy
    paths = sorted({f.path for f in found if f.check != "secret" and not f.path.startswith("<")})
    top = privatecopy.checkout(cfg.root) if paths and cfg.file else None
    if top is None:
        return []
    try:
        rel = cfg.file.resolve().relative_to(top).as_posix()
        places = [(Path(w.path) / rel, "") for w in tidy.worktrees(top) if not w.prunable
                  and Path(w.path).resolve() != top]
        ref = privatecopy.published_ref(top, "origin")
        texts = [(f.as_posix(), f.read_text(encoding="utf-8")) for f, _ in places if f.is_file()]
        if ref:
            texts.insert(0, (ref, _git(top, "show", f"{ref}:{rel}").stdout.decode("utf-8", "replace")))
    except Exception:   # noqa: BLE001 - advice: what cannot be read says nothing, the findings stand
        return []
    now, out = set(config.allowed(cfg)), []
    for where, text in texts:
        try:
            data = json.loads(text)
            allow = config.allowed(config.Config(None, cfg.root, data)) if isinstance(data, dict) else {}
        except (ValueError, AttributeError, TypeError):
            continue
        mine = [g for g in allow if g not in now and any(boundary.glob_regex(g).match(p) for p in paths)]
        if not mine:
            continue
        if where == ref:
            how = f"merged and not pulled: git pull in {top.as_posix()}, then rerun"
        else:
            how = (f"not merged: merge that brain's pull request first and pull it in {top.as_posix()}; until then "
                   f"BRAIN_CONFIG={where} brain check --public --history shows whether the entry is enough (its stamp "
                   "opens no push before the merge)")
        out.append(f"public.allow of {where} excepts {', '.join(mine[:3])}, {how}")
        now.update(mine)
    return out


def stamp(data: dict, cfg: config.Config | None = None) -> Path | None:
    """Write the stamp of a green check with its history of a public repo's HEAD, keyed by :func:`stamp_key` (the
    rules of ``cfg``, the config the check read), its ``base`` the range read ('': the whole history); None when it
    does not qualify."""
    if (data["findings"] or not data["history"] or data["engine"] or not data["head"] or not data["slug"]
            or data.get("gitleaks_failed") or data["base"] is None):
        return None
    cfg = cfg or config.load()
    f = stamp_path(data["slug"], data["head"])
    f.parent.mkdir(parents=True, exist_ok=True)
    at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps({"v": STAMP_V, "key": stamp_key(cfg, data["gitleaks"]), "at": at, "repo": data["repo"],
                               "remote": data["remote"], "files": data["files"], "commits": data["commits"],
                               "gitleaks": data["gitleaks"], "base": data["base"]},
                              sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, f)
    return f


def _branch(ref: str, remote: str = "") -> str:
    """The branch the full ref ``ref`` of ``remote`` tracks (``refs/remotes/<remote>/`` off, its slashes kept)."""
    return ref.removeprefix(f"refs/remotes/{remote or 'origin'}/")


def base_refusal(repo: Path, slug: str, sha: str, base: str, remote: str = "") -> str:
    """Why the stamp of ``sha`` does not answer for a PR whose base is now ``base`` (a full ref of ``repo``, tracking
    ``remote``), '' when it does. A stamp says the range it read by its ``base``: every commit of ``sha`` which that
    base does not hold ('': all of them). It answers only when each commit of the PR (of ``sha``, beyond ``base``) is
    in that range: a PR stacked on another branch, checked against it, then retargeted to main is checked again. A
    stamp that says no range (``brain check --public --history`` before it did, which read nothing of a head pushed
    already) answers for none. Never raises: anything unreadable refuses."""
    try:
        data = json.loads(stamp_path(slug, sha).read_text(encoding="utf-8"))
        old = data.get("base") if isinstance(data, dict) else None
    except FileNotFoundError:
        return ""   # no stamp: stamp_refusal says so
    except (OSError, ValueError, RecursionError) as exc:
        return f"has an unreadable stamp ({type(exc).__name__})"
    if old is None:
        return "has a stamp that does not say which commits it read"
    if old == "":
        return ""
    if not (isinstance(old, str) and re.fullmatch(r"[0-9a-f]{40,64}", old)):
        return "has a stamp whose base cannot be read"
    name = _branch(base, remote)
    lost = f"has a stamp whose base {old[:8]} git cannot compare with {name} here"
    try:
        if shallow(repo):   # a commit both hold past the cut would read as none
            return f"{lost} (a shallow clone: git fetch --unshallow)"
        r = _git(repo, "merge-base", "--all", sha, old)
        if r.returncode not in (0, 1):
            return lost
        held = r.stdout.decode("ascii").split()   # the tips of what the head and the stamp's base share: not read
        unread = int(_git_out(repo, "rev-list", "--count", *held, "--not", base)) if held else 0
    except (OSError, ValueError, subprocess.SubprocessError, PublicError) as exc:
        return f"{lost} ({type(exc).__name__})"
    return (f"was stamped by a check against another base ({old[:8]}): {unread} commit(s) beyond {name} were not read"
            if unread else "")


GITLEAKS_FILES = (".gitleaks.toml", ".gitleaksignore")   # gitleaks reads them from the tree it scans
# git-lfs's own pointer decoder (lfs/pointer.go, DecodeFrom and decodeKVData): the first 1024 bytes of a blob, trimmed
# of Unicode white space, holding one of these words, its first line not an extension's the version, of these values
LFS_READ = 1024
LFS_HEADER = lazyre.compile(r"git-media|hawser|git-lfs")
LFS_VERSIONS = ("https://git-lfs.github.com/spec/v1", "https://hawser.github.com/spec/v1", "http://git-media.io/v/2")
ATTR_KEPT = frozenset("abcdefghijklmnopqrstuvwxyz0123456789.~")   # what is left of a name compared to .gitattributes
SCRATCH_BEAT = 60   # seconds between the touches of a check's scratch folder (brain.ship.Merger.sweep reads its age)
CAT_TIMEOUT = 300   # seconds git cat-file --batch may take for one call


def _git_input(repo: Path, args: list[str], data: bytes) -> bytes:
    r = subprocess.run(["git", "-C", str(repo), *args], input=data, capture_output=True, timeout=300)
    if r.returncode != 0:
        what = " ".join(a for a in args if not a.startswith("-"))[:40]
        raise PublicError(f"git {what}: {r.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return r.stdout


def _git_out(repo: Path, *args: str) -> bytes:
    r = _git(repo, *args, timeout=300)
    if r.returncode != 0:
        raise PublicError(f"git {args[0]}: {r.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return r.stdout


def lfs_pointer(head: bytes) -> bool:
    """Whether git-lfs may read ``head``, a blob's first :data:`LFS_READ` bytes, as a pointer: wider than its decoder,
    never narrower (what it reads as a pointer, a checkout replaces by the LFS object's content). It trims every
    Unicode space (Python's set holds Go's unicode.IsSpace), needs one of its header words, skips the blank lines and
    the lines of an extension (``ext-N-name ...``, before the version too), then the first line must be the version,
    one of git-lfs's three. Its oid, size and the lines after are not judged: one git-lfs would refuse is refused
    here too (fail closed). The empty blob is git-lfs's empty pointer, whose content is empty: no."""
    text = head[:LFS_READ].decode("utf-8", "replace").strip()
    if not text or not LFS_HEADER.search(text):
        return False
    for line in text.split("\n"):
        line = line.rstrip("\r")
        key, _, value = line.partition(" ")
        if not line or key.startswith("ext-"):
            continue
        return key == "version" and value.strip() in LFS_VERSIONS
    return False


class _Head:
    """A blob's first :data:`LFS_READ` bytes (what git-lfs reads of it)."""

    def __init__(self) -> None:
        self.data = b""

    def feed(self, chunk: bytes) -> None:
        if len(self.data) < LFS_READ:
            self.data += chunk[:LFS_READ - len(self.data)]

    def result(self) -> bytes:
        return self.data


ATTR_WORDS = (b"filter", b"lfs", b"encoding")


ATTR_LINE = 2048   # git skips a longer attribute line (2.39 and later; older ones apply it)
ATTR_SIZE = 100 << 20   # git skips a larger attribute file


class _AttrWords:
    """Which of :data:`ATTR_WORDS` a blob holds, any case, its NUL bytes dropped (a UTF-16 text), and whether some git
    may read it otherwise than as it is (a NUL byte, a line over :data:`ATTR_LINE` bytes, over :data:`ATTR_SIZE`):
    (words, odd). A word in a comment (a line whose first character is ``#``) sets nothing and counts only in an odd
    file. Git reads an attribute file's bytes as they are (no escape, a macro's value written out), so one
    that sets filter=lfs holds ``filter`` and ``lfs``; one whose bytes a checkout converts first (working-tree-encoding)
    is set by one that holds ``encoding``. Read whole, never held."""

    def __init__(self) -> None:
        self.tail, self.seen, self.odd, self.line, self.size = b"", set(), False, 0, 0
        self.live: set[bytes] = set()   # the words outside the comments
        self.lead, self.comment, self.end = True, False, b""   # of the line open now: only blanks yet, a comment, its end

    def feed(self, chunk: bytes) -> None:
        low = chunk.lower()
        parts = low.split(b"\n")
        first = self.line + len(parts[0])   # the line the last chunk left open goes on
        longest = max([first, *map(len, parts[1:])])
        self.line = first if len(parts) == 1 else len(parts[-1])
        self.size += len(chunk)
        self.odd = self.odd or b"\0" in low or longest >= ATTR_LINE or self.size > ATTR_SIZE
        text = self.tail + low.replace(b"\0", b"")
        self.seen.update(w for w in ATTR_WORDS if w in text)
        self.tail = text[-(max(map(len, ATTR_WORDS)) - 1):]
        if not self.odd:
            self._live(parts)

    def _live(self, parts: list[bytes]) -> None:
        # a lone carriage return ends a line too: some readers other than git take it so, and then it hides nothing
        for k, part in enumerate(b"\n".join(parts).replace(b"\r", b"\n").split(b"\n")):
            if k:
                self.lead, self.comment, self.end = True, False, b""
            if self.lead and (first := part.lstrip(b" \t")):   # the blanks git skips before a line's first word
                self.lead, self.comment = False, first.startswith(b"#")
            if part and not self.comment:
                text = self.end + part
                self.live.update(w for w in ATTR_WORDS if w in text)
                self.end = text[-(max(map(len, ATTR_WORDS)) - 1):]

    def result(self) -> tuple[frozenset[bytes], bool]:
        return frozenset(self.seen if self.odd else self.live), self.odd


def _blob_heads(repo: Path, shas: list[str], reader=_Head) -> dict[str, object]:
    """{sha: what ``reader`` (a class: feed(chunk), result()) made of the blob}, by default its first LFS_READ bytes;
    git cat-file --batch streamed by chunks of 1 MiB: a large blob is never held whole. :class:`PublicError` when an
    object is missing, the output is cut, git fails or takes over :data:`CAT_TIMEOUT` s (fail closed)."""
    import tempfile
    import threading
    found: dict[str, object] = {}
    killed = threading.Event()
    with tempfile.TemporaryFile() as feed:
        feed.write("".join(f"{s}\n" for s in shas).encode("ascii"))
        feed.seek(0)
        p = subprocess.Popen(["git", "-C", str(repo), "cat-file", "--batch"], stdin=feed, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL)

        def kill() -> None:
            killed.set()
            p.kill()
        timer = threading.Timer(CAT_TIMEOUT, kill)
        timer.daemon = True
        try:
            timer.start()
            out = p.stdout
            for _ in shas:
                row = out.readline().split()
                if len(row) != 3 or not row[2].isdigit():
                    raise PublicError(f"git cat-file --batch: {b' '.join(row).decode('ascii', 'replace')[:80]}")
                left, blob = int(row[2]), reader()
                while left > 0:
                    chunk = out.read(min(left, 1 << 20))
                    if not chunk:
                        break
                    blob.feed(chunk)
                    left -= len(chunk)
                if left or out.read(1) != b"\n":
                    raise PublicError("git cat-file --batch: its output was cut")
                found[row[0].decode("ascii")] = blob.result()
        except PublicError:
            if killed.is_set():
                raise PublicError(f"git cat-file --batch: over {CAT_TIMEOUT} s reading {len(shas)} blob(s)") from None
            raise
        finally:
            p.stdout.close()
            try:
                rc = p.wait(timeout=30)
            except subprocess.TimeoutExpired:
                p.kill()
                rc = p.wait()
            timer.cancel()
        if rc != 0:
            raise PublicError(f"git cat-file --batch failed ({rc})")
    return found


def attr_file(path: bytes) -> bool:
    """Whether a checkout may read the file at ``path`` as a .gitattributes, on any file system: its last part (``/``
    or ``\\``), NFKC and case folded (folded as it is and as upper case: ``ı`` is ``i`` there), less what is not in
    :data:`ATTR_KEPT` (HFS+ ignores some characters, NTFS drops trailing dots and spaces and reads a stream after
    ``:``), starts with ``.gitattributes``, or is an NTFS short name (``gi...~N``). Wider than git, never narrower."""
    import unicodedata
    name = unicodedata.normalize("NFKC", re.split(rb"[/\\]", path)[-1].decode("utf-8", "replace"))
    for folded in (name.casefold(), name.upper().casefold()):
        kept = "".join(c for c in folded if c in ATTR_KEPT)
        if kept.startswith(".gitattributes") or (kept.startswith("gi") and "~" in kept):
            return True
    return False


def _attr_lfs(repo: Path, paths: list[bytes], source: str) -> set[bytes]:
    """The ``paths`` whose ``filter`` attribute is ``lfs`` in the tree-ish ``source`` (check-attr --source, git 2.40),
    under either case rule (a clone on a case-insensitive file system matches ``*.DAT`` to ``x.dat``). It only names
    files: :func:`lfs_files` decides by the attribute files' own bytes."""
    if not paths:
        return set()
    found: set[bytes] = set()
    for case in ("false", "true"):
        args = ["-c", f"core.ignorecase={case}", "check-attr", "--stdin", "-z", f"--source={source}", "filter"]
        f = _git_input(repo, args, b"\0".join(paths) + b"\0").split(b"\0")
        found |= {f[i] for i in range(0, len(f) - 2, 3) if f[i + 2] == b"lfs"}
    return found


def _told(repo: Path, paths: list[bytes], source: str) -> set[bytes] | None:
    """:func:`_attr_lfs`, or None when git cannot tell (older than 2.40): the refusal then names the attribute
    files (it stands either way)."""
    try:
        return _attr_lfs(repo, paths, source)
    except PublicError:
        return None


def _tree_blobs(repo: Path, tree: str) -> list[tuple[bytes, str, bool]]:
    """(path, blob sha, a symbolic link) of every blob of the tree-ish ``tree``."""
    rows = []
    for row in _git_out(repo, "ls-tree", "-r", "-z", tree).split(b"\0"):
        meta, _, path = row.partition(b"\t")
        parts = meta.split()
        if len(parts) == 3 and parts[1] == b"blob":
            rows.append((path, parts[2].decode("ascii"), parts[0] == b"120000"))
    return rows


def _commit_trees(repo: Path, base: str) -> list[tuple[str, str]]:
    """(commit, its tree) of every commit beyond ``base``, the newest first."""
    words = _git_out(repo, "rev-list", "--format=%T", "HEAD", "--not", base).decode("ascii").split()
    if len(words) % 3 or any(w != "commit" for w in words[::3]):
        raise PublicError(f"git rev-list --format: {' '.join(words[:6])[:80]}")
    return [(words[i + 1], words[i + 2]) for i in range(0, len(words), 3)]


def _untold(path: bytes, link: bool, encoding: bool, commit: str = "") -> str:
    at = f"@{commit[:8]}" if commit else ""
    why = (" (a symbolic link)" if link else " (names an encoding: what a checkout makes of the files is not told "
           "here)" if encoding else " (names filter and lfs: its files not all told here)")
    return path.decode("utf-8", "replace") + at + why


def lfs_files(repo: Path, base: str) -> tuple[list[str], list[str]]:
    """What the scratch of :func:`check_head` may read only as an LFS pointer, its content on a server never called:
    (the head's, the PR's history's), both empty when nothing is. It decides without emulating git's attributes (a
    machine's own info/attributes, a config, an encoding or a case rule would fool that). A tree may set filter=lfs
    only through an attribute file (:func:`attr_file`) whose bytes name filter and lfs, one whose bytes name an
    encoding (a checkout may convert another attribute file, or a blob, into what git-lfs reads), or a symbolic link
    of that name; a blob git-lfs may read as a pointer (:func:`lfs_pointer`) is one whatever the attributes say
    (git-lfs's pre-push finds the objects to send by such blobs). So: HEAD's tree holding such an attribute file, or a
    new blob of it (beyond ``base``) shaped as a pointer, gives the head's list; a commit beyond ``base`` holding one
    HEAD's tree does not, or a new blob shaped as a pointer HEAD's tree does not hold, the history's. The files are
    named by check-attr --source (both case rules; a history one with its blob's short sha when the head's list names
    the path too, or the history names it twice); an attribute file some git may read otherwise than check-attr here
    (any but the top .gitattributes, a NUL byte, a line or a size git skips, an encoding, a link) is named itself, in
    the history too when its commit holds a new blob HEAD's tree does not, as one is where git names no file. Each
    distinct tree is listed once (only its attribute files kept), and once more when it holds a flagged one. Fail
    closed: :class:`PublicError` when git cannot answer."""
    kinds: dict[bytes, bool] = {}

    def attrs_of(rows: list[tuple[bytes, str, bool]]) -> list[tuple[bytes, str, bool]]:
        out = []
        for p, s, link in rows:
            part = p.rsplit(b"/", 1)[-1]
            if part not in kinds:
                kinds[part] = attr_file(part)
            if kinds[part]:
                out.append((p, s, link))
        return out
    head_rows = _tree_blobs(repo, "HEAD")
    commits = _commit_trees(repo, base)
    inherited = set(attrs_of(_tree_blobs(repo, base)))
    tree_attrs: dict[str, list[tuple[bytes, str, bool]]] = {}
    for _, t in commits:
        if t not in tree_attrs:
            tree_attrs[t] = attrs_of(_tree_blobs(repo, t))
    head_attrs = attrs_of(head_rows)
    shas = sorted({s for rows in (head_attrs, *tree_attrs.values()) for _, s, link in rows if not link})
    words = _blob_heads(repo, shas, _AttrWords) if shas else {}

    def flagged(rows: list[tuple[bytes, str, bool]]) -> list[tuple[bytes, str, bool]]:
        return [(p, s, link) for p, s, link in rows if link or {b"filter", b"lfs"} <= words[s][0]
                or b"encoding" in words[s][0]]

    def readable(p: bytes, s: str, link: bool) -> bool:   # every git reads it as it is: check-attr names its files
        return not link and p == b".gitattributes" and not words[s][1] and b"encoding" not in words[s][0]
        # the top one only: a folder's may match its files' folder under another case rule than check-attr's

    def note(f: tuple[bytes, str, bool], commit: str = "") -> str:
        return _untold(f[0], f[2], not f[2] and b"encoding" in words[f[1]][0], commit)
    head = {p: s for p, s, link in head_rows}
    by_sha: dict[str, list[bytes]] = {}
    for path, sha in head.items():
        by_sha.setdefault(sha, []).append(path)
    names: dict[str, str] = {}
    for line in _git_out(repo, "rev-list", "--objects", "HEAD", "--not", base).decode("utf-8", "replace").split("\n"):
        sha, _, path = line.partition(" ")   # split on newlines only: a file name may hold \r or \u2028
        if sha:
            names.setdefault(sha, path)
    new: set[str] = set()
    if names:
        for row in _git_input(repo, ["cat-file", "--batch-check=%(objectname) %(objecttype)"],
                              "".join(f"{s}\n" for s in names).encode("ascii")).decode("ascii", "replace").split("\n"):
            sha, _, kind = row.partition(" ")
            if kind == "blob":
                new.add(sha)
    tree: set[bytes] = set()
    history: dict[tuple[str, str], None] = {}
    for sha, first in (_blob_heads(repo, sorted(new)) if new else {}).items():
        if lfs_pointer(first):
            if sha in by_sha:
                tree.update(by_sha[sha])
            else:
                history[(names.get(sha) or sha, sha)] = None
    head_flags = flagged(head_attrs)
    tree_notes: list[str] = []
    if head_flags:
        told = _told(repo, [p for p, _, link in head_rows if not link], "HEAD") or set()
        tree |= told
        tree_notes = [note(f) for f in head_flags if not told or not readable(*f)]
    history_notes: dict[tuple[bytes, str, bool], str] = {}
    done: set[str] = set()
    for commit, t in commits:
        flags = flagged(tree_attrs[t])
        if not flags or t in done:   # a tree read once: its newest commit names it
            continue
        done.add(t)
        fresh = {p: s for p, s, link in _tree_blobs(repo, t) if s in new and not link}
        answer = _told(repo, list(fresh), t)
        told = answer or set()
        for path in told:   # its blob an LFS file of the head, at any path (a rename): the head's list names it
            if not any(q in tree for q in by_sha.get(fresh[path], ())):
                history[(path.decode("utf-8", "replace"), fresh[path])] = None
        beyond = any(s not in by_sha for s in fresh.values())   # a new blob HEAD's tree does not hold
        for f in flags:
            if f in inherited and (not fresh or (answer is not None and readable(*f))):
                continue   # the base's own file, over nothing new here, or whose new files git just told: not the PR's
            # one HEAD's tree holds as it is: the head's list names it, unless git cannot read it and
            if (f not in head_flags or (beyond and not readable(*f))) and (not told or not readable(*f)):
                history_notes.setdefault(f, note(f, commit))   # this commit holds what the head does not
    shown = sorted(p.decode("utf-8", "replace") for p in tree)
    paths = [p for p, _ in history]
    listed = [f"{p}@{s[:8]}" if p in shown or paths.count(p) > 1 else p for p, s in history]
    return shown + tree_notes, listed + list(history_notes.values())


def _beat(scratch: Path, stop) -> None:
    """The scratch folder's time renewed while its check runs: the sweep removes only one no live check touches. A
    renewal that fails is tried again at the next beat; the beat ends with the check, or the folder."""
    while not stop.wait(SCRATCH_BEAT):
        try:
            os.utime(scratch)
        except OSError:
            if not scratch.exists():
                return


def _scratch(repo: Path, head: str) -> Path:
    """A detached worktree of ``head`` under the merger's scratch folder (brain.ship.scratch_root: its sweep removes
    one a gate killed hard left: no live check renews its time for brain.ship.PUBLIC_SCRATCH_AGE), no checkout hook
    run, no LFS smudge (a PR's .lfsconfig names no server to call: :func:`lfs_files` then refuses what only a
    pointer stands for)."""
    import tempfile
    from .ship import scratch_root   # ship imports this module
    root = scratch_root()
    root.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="public-", dir=root))
    shutil.rmtree(scratch, ignore_errors=True)
    hooks = Path(tempfile.mkdtemp(prefix="brain-public-hooks-"))
    try:
        r = subprocess.run(["git", "-c", f"core.hooksPath={hooks.as_posix()}", "worktree", "add", "--detach",
                            "--quiet", str(scratch), head], cwd=repo, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=300, stdin=subprocess.DEVNULL,
                           env={**os.environ, "GIT_LFS_SKIP_SMUDGE": "1"})
    finally:
        shutil.rmtree(hooks, ignore_errors=True)
    if r.returncode != 0:
        shutil.rmtree(scratch, ignore_errors=True)
        raise PublicError(f"git worktree add {head[:8]}: {(r.stderr or r.stdout).strip()[:200]}")
    return scratch


def _drop(repo: Path, scratch: Path) -> None:
    """The scratch worktree removed, whatever happens (a cleanup that fails never hides the check's answer)."""
    try:
        subprocess.run(["git", "worktree", "remove", "--force", str(scratch)], cwd=repo, capture_output=True,
                       timeout=300, stdin=subprocess.DEVNULL)
        if scratch.exists():
            shutil.rmtree(scratch, ignore_errors=True)
            subprocess.run(["git", "worktree", "prune"], cwd=repo, capture_output=True, timeout=300,
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        shutil.rmtree(scratch, ignore_errors=True)


def _base_gitleaks(scratch: Path, base: str) -> None:
    """gitleaks' own files as the base has them: a PR's .gitleaks.toml or .gitleaksignore never silences the check
    of its own commits (their text is still scanned in its history)."""
    for name in GITLEAKS_FILES:
        f = scratch / name
        if f.is_symlink() or f.is_file():   # first: a PR's link here would carry the write outside the scratch
            f.unlink()
        r = _git(scratch, "show", f"{base}:{name}")
        if r.returncode == 0:
            f.write_bytes(r.stdout)   # a directory of that name fails closed: OSError, the check does not run


def _merger_name(cfg: config.Config, slug: str) -> str:
    """The machine whose stamp the gate reads: config.json's merger of ``slug`` (brain.merger), else this machine."""
    from . import machine, merger
    return merger.name(cfg.data, slug) or machine.name()


def _lfs_refusal(tree: list[str], history: list[str], cfg: config.Config, slug: str, base: str) -> str:
    """Why an LFS file blocks: no check here reads its content. A file of the head: the owner's decision, by a stamp
    made on the merger with the content there, which reads the head's text files under 1 MB, and the commits as
    patches, where a pointer stands for its content; an LFS object only in the history: no check reads
    it, so the PR's branch is rebuilt without it, or the owner decides."""
    def few(names: list[str]) -> str:
        return ", ".join(names[:3]) + (f" (and {len(names) - 3} more)" if len(names) > 3 else "")
    host, why = _merger_name(cfg, slug), []
    if tree:
        why.append(f"{len(tree)} LFS file(s) in the head: {few(tree)}: the check reads their pointers only, so the "
                   f"owner decides: on the merger ({host}), the head checked out with its LFS content (git lfs pull), "
                   "brain check --public --history writes the stamp the gate reads, which reads the head's text files "
                   "under 1 MB with their LFS content, and the PR's commits with the pointers only")
    if history:
        why.append(f"{len(history)} LFS object(s) only in the PR's history: {few(history)}: no check reads the "
                   f"content of a commit's LFS object, and commits added on top never clear it; the PR's branch must "
                   f"be rebuilt without the commits that add them (a new branch from {base}, a new PR), or the "
                   "owner decides")
    return "; ".join(why)


def check_head(repo: Path, slug: str, head: str, base: str, body: str | None, cfg: config.Config,
               remote: str = "") -> tuple[str, str]:
    """The public check with its history run on this machine on ``head`` of the checkout ``repo`` (a commit already
    fetched, a PR's head; wi-brain-ship-stamps-across-machines), for a merger that holds no valid stamp of it (one
    made on another machine stays there): a scratch detached worktree of ``head`` (:func:`_scratch`, its folder's time
    renewed every :data:`SCRATCH_BEAT` s while the check runs), its history the commits beyond ``base`` (the PR's
    base, a full ref: refs/remotes/<remote>/<base>, resolved once and recorded in the stamp: :func:`base_refusal`),
    read as text whatever the PR's attributes say (but a merge commit's own combined patch, where git leaves --text
    out), gitleaks with the
    base's own config, ``body`` the PR's title and body (no gh call), the repo ``slug``. Green, its stamp is written
    as ``brain check --public --history``'s would be: ('', its notes, such as the private repos not on this machine).
    Else (why, ''): an LFS file (:func:`lfs_files`: the scratch has only its pointer, so nothing is checked; the why
    names the merger, and tells a file of the head from an LFS object only in the history), the first findings, or
    gitleaks failing. The worktree is removed whatever happens; :class:`PublicError` when it cannot be made, loses a
    file or its .git link during the check, or the check cannot run."""
    from . import inventory
    import threading
    if not (head and slug and is_public(slug, cfg)):
        return "not a public repo's head", ""
    branch = _branch(base, remote)
    scratch, stop, beat = None, threading.Event(), None
    try:
        scratch = _scratch(repo, head)
        beat = threading.Thread(target=_beat, args=(scratch, stop), daemon=True)
        beat.start()
        base = _git_out(repo, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}").decode(
            "ascii").strip()   # the base as read, once: the stamp records it (base_refusal)
        tree, history = lfs_files(scratch, base)
        if tree or history:
            return _lfs_refusal(tree, history, cfg, slug, branch), ""
        _base_gitleaks(scratch, base)
        data = check(scratch, cfg, history=True, remote=remote, pr_body=body, since=base, slug=slug)
        if not (scratch / ".git").is_file():   # its git link gone: git would answer for a folder above
            raise PublicError("the scratch worktree lost its .git link during the check")
        gone = _git(scratch, "ls-files", "--deleted", "-z", timeout=300)   # a sweep under the check: a file it
        missing = [f for f in gone.stdout.decode("utf-8", "replace").split("\0") if f and f not in GITLEAKS_FILES]
        if gone.returncode != 0 or missing:   # missed is unread, no finding: the tree was not read whole
            raise PublicError("the scratch worktree lost files during the check"
                              + (f" ({', '.join(missing[:3])})" if missing else ""))
        if stamp(data, cfg):
            return "", "; ".join(data["notes"])[:300]
        found = [Finding(**f).text() for f in data["findings"]]
        if found:
            more = f" (and {len(found) - 3} more)" if len(found) > 3 else ""
            return f"{len(found)} finding(s): " + "; ".join(found[:3]) + more, ""
        if data["no_range"]:
            return f"{data['no_range']}: nothing stamped (git fetch --unshallow)", ""
        return ("gitleaks failed: nothing stamped" if data.get("gitleaks_failed") else "not stamped"), ""
    except (OSError, ValueError, RuntimeError, MemoryError, subprocess.SubprocessError, inventory.AuditError) as exc:
        raise PublicError(f"the public check of {head[:8]} could not run here: {exc}") from None
    finally:
        stop.set()
        if beat is not None and beat.is_alive():
            beat.join(timeout=5)
        if scratch is not None:
            _drop(repo, scratch)


def _range_text(data: dict) -> str:
    """Which commits the history read holds, said after their count."""
    if data["base"] is None:
        return " read, their range unknown"
    return f" beyond {data['base_name']} ({data['base'][:8]})" if data["base"] else ", the whole history"


def unranged(data: dict, cfg: config.Config) -> str:
    """Why the check of a public repo's history can state no range ('' when it can, or for another repo, which is
    never stamped): refused, no stamp."""
    return data["no_range"] if is_public(data["slug"], cfg) else ""


def render(data: dict, stamped_at: Path | None = None, no_range: str = "") -> list[str]:
    what = "the engine side of " if data["engine"] else ""
    head = (data["head"] or "no commit")[:8]
    lines = [f"brain check --public: {what}{data['slug'] or Path(data['repo']).name} ({data['repo']}), HEAD {head}, "
             f"{data['files']} file(s)" + (f", {data['commits']} commit(s){_range_text(data)}"
                                          if data["history"] and not data["engine"] else "")]
    c = data["counts"]
    lines.append("  " + ", ".join(f"{k} {c[k]}" for k in (*CHECKS, *(["text"] if "text" in c else []))))
    lines += ["  " + Finding(**f).text() for f in data["findings"]]
    if data["unread"]:
        lines.append(f"  not read (binary, over 1 MB or missing; their names were checked): {len(data['unread'])}")
    lines += [f"  note: {n}" for n in data["notes"]]
    if data["findings"]:
        lines.append(f"refused: {len(data['findings'])} finding(s); take them out (or except a file in public.allow, "
                     f"a line with {ALLOW_MARK}), nothing is stamped")
        if data["counts"].get("copied"):
            lines.append("  a copied finding is a passage of a private repo: write it again with invented names and "
                         "words (public.public_names names a repo that is public)")
        if data["counts"].get("text"):
            lines.append("  a text finding is a sentence of the rules or notes: rewrite it in the engine's own words")
    elif data.get("gitleaks_failed"):
        lines.append("refused: gitleaks failed, nothing is stamped (see the note)")
    elif no_range:
        lines.append(f"refused: {no_range}, nothing is stamped (see the note)")
    elif stamped_at:
        lines.append(f"green: stamped {stamped_at.as_posix()} (the public guard lets git push send {head})")
    elif data["engine"]:
        lines.append("green: the engine side holds nothing private (a dry run: no stamp)")
    else:
        lines.append("green" + ("" if data["history"] else ": the tree only; --history checks the branch's commits "
                                "and stamps HEAD for the public guard"))
    return lines


def gate(root: Path, cfg: config.Config | None = None) -> tuple[int, list[str]]:
    """What ``brain check`` adds for a brain or a repo with a boundary.yaml (wi-brain-public-ready-init): brain boundary
    --check (every tracked file classified, the engine side at or under readiness_max) and this module's scan of the
    engine side (``--engine``: no denied term, secret, e-mail address, home folder or data file in what may be
    published one day). (exit code, lines); nothing without a boundary.yaml, a note before the first ``git init``."""
    root = Path(root)
    if not (root / boundary.FILE).is_file():
        return 0, []
    if not _out(root, "rev-parse", "--show-toplevel"):
        return 0, [f"boundary: not a git checkout yet, nothing tracked to check ({boundary.FILE})"]
    cfg = cfg or config.load(root)
    try:
        data = boundary.report(root, cfg)
        scan = check(root, cfg, engine=True)
    except (boundary.BoundaryError, PublicError) as exc:
        return 1, [f"error: boundary: {exc}"]
    errors = [f"error: boundary: {p}: no rule of {boundary.FILE} classifies it (add one: engine, personal, claude or "
              "generated)" for p in data["unclassified"]]
    errors += [f"error: boundary: {e}" for e in data["errors"]]
    if boundary.over(data):
        errors.append(f"error: boundary: the engine side holds {data['readiness']['total']} denied term(s), over "
                      f"readiness_max {data['readiness_max']}: brain boundary --readiness names them")
    errors += [f"error: boundary: public: {Finding(**f).text()}" for f in scan["findings"]]
    if errors:
        return 1, errors + [f"boundary: {len(errors)} error(s); what may be published one day holds nothing private "
                            "(brain boundary, brain check --public --engine)"]
    cap = data["readiness_max"]
    return 0, [f"boundary: {data['files']} tracked file(s) classified; engine side {data['counts']['engine']} file(s), "
               f"readiness {data['readiness']['total']}" + (f" (max {cap})" if cap is not None else "")
               + ", public scan green"]


# --- the stamps refreshed after an engine change (wi-brain-public-stamp-refresh) ---

def checkouts(cfg: config.Config, root: Path | None = None) -> tuple[list[tuple[Path, str]], list[str]]:
    """The local checkouts of the public repos: every repo of the registry's projects (brain.projects.repos_of: their
    ``repos:`` and production checkouts) whose remote is in config.json ``public.repos``, deduplicated, as
    [(checkout, owner/name)]; and the notes on what could not be read (a project's bad ``repos:``, a folder git cannot
    read). A folder that does not exist on this machine is passed over (not every machine clones every repo)."""
    from . import projects

    out: list[tuple[Path, str]] = []
    notes: list[str] = []
    seen: set[str] = set()
    if not public_repos(cfg):
        return out, notes
    for p in projects.load(root or cfg.root).values():
        try:
            repos = projects.repos_of(p)
        except projects.RepoError as exc:
            notes.append(f"project {p.name}: {exc} (its checkouts not refreshed)")
            continue
        for r in repos:
            if not Path(r.path).is_dir():
                continue
            try:
                top = _out(Path(r.path), "rev-parse", "--show-toplevel")
                if not top or os.path.normcase(os.path.realpath(top)) in seen:
                    continue
                seen.add(os.path.normcase(os.path.realpath(top)))
                _, slug = remote_of(Path(top), cfg)
            except (OSError, subprocess.SubprocessError) as exc:   # git missing, or a timeout
                notes.append(f"{r.path}: git could not read it ({type(exc).__name__}: {exc})")
                continue
            if is_public(slug, cfg):
                out.append((Path(top), slug))
    return out, notes


def dirty(repo: Path) -> int:
    """How many tracked files of ``repo`` differ from HEAD (staged or not): the scan reads the working tree, the
    stamp names HEAD, so a checkout with uncommitted work is never stamped. -1 when git cannot say."""
    r = _git(repo, "status", "--porcelain", "--untracked-files=no")
    if r.returncode != 0:
        return -1
    return sum(1 for line in r.stdout.decode("utf-8", "replace").splitlines() if line.strip())


def refresh(cfg: config.Config | None = None, root: Path | None = None) -> tuple[int, list[str]]:
    """``brain check --public --refresh``: ``brain check --public --history`` in each local checkout of a public repo
    (:func:`checkouts`), by this engine, so that its stamps carry this engine's key after an install or ``brain
    update`` (the push guard refuses a stamp of another engine). A checkout whose HEAD's stamp is already valid is
    left (same); one with uncommitted work, or no commit yet, is skipped and named; one with findings is not stamped
    and named. Only each checkout's HEAD is stamped: a push of another local branch still asks its own check. (exit
    code: 1 when a check found something or failed, else 0; the lines). Writes only the stamps."""
    cfg = cfg or config.load(root)
    found, notes = checkouts(cfg, root)
    lines = [f"stamps   note: {n}" for n in notes]
    if not public_repos(cfg):
        return 0, ["stamps   config.json public.repos lists no public repo: nothing to refresh"]
    if not found:
        return 0, [*lines, "stamps   no local checkout of " + ", ".join(public_repos(cfg)) + " in the registry"]
    code = 0
    for repo, slug in found:
        try:   # one checkout that git cannot read (a timeout, a broken index) never stops the others
            failed, line = _refresh_one(repo, slug, cfg)
        except (PublicError, ValueError, OSError, subprocess.SubprocessError) as exc:
            failed, line = True, f"failed   {slug} {repo}: {type(exc).__name__}: {exc}"
        code = 1 if failed else code
        lines.append(line)
    return code, lines


def _refresh_one(repo: Path, slug: str, cfg: config.Config) -> tuple[bool, str]:
    """(whether it failed or found something, its line) for one public checkout."""
    head = _out(repo, "rev-parse", "--verify", "HEAD")
    if not head:
        return False, f"skip     {slug} {repo}: no commit yet, nothing to stamp"
    changed = dirty(repo)
    if changed:
        what = "git status failed" if changed < 0 else f"{changed} tracked file(s) not committed"
        return False, f"skip     {slug} {repo}: {what}; brain check --public --history there once it is committed"
    if not stamp_refusal(slug, head, cfg):
        return False, f"same     {slug} {repo}: HEAD {head[:8]} already stamped by this engine"
    data = check(repo, cfg, history=True)
    where = stamp(data, cfg)
    if where:
        return False, f"stamped  {slug} {repo}: HEAD {data['head'][:8]} ({where.as_posix()})"
    n = len(data["findings"])
    why = (f"{n} finding(s)" if n else "gitleaks failed" if data.get("gitleaks_failed") else
           unranged(data, cfg) or "not stamped")
    return True, f"refused  {slug} {repo}: {why}; brain check --public --history there names them"


def _release_texts(repo: Path) -> tuple[str, list[str]]:
    """(the last release tag before HEAD, its files' texts), ("", []) without one: a tag HEAD itself carries is the
    release being checked, never its own past. A tag counts only once a remote's branch holds its commit: a local one
    published nothing."""
    r = _git(repo, "describe", "--tags", "--abbrev=0", "HEAD^")
    tag = r.stdout.decode("utf-8", "replace").strip() if r.returncode == 0 else ""
    if not tag or not _git(repo, "for-each-ref", "--count=1", "--contains", f"refs/tags/{tag}^{{commit}}",
                           "refs/remotes").stdout.strip():
        return "", []
    shas = sorted({s for _, s, link in _tree_blobs(repo, f"refs/tags/{tag}") if not link})
    raw, out, pos = _git_input(repo, ["cat-file", "--batch"], "".join(f"{s}\n" for s in shas).encode()), [], 0
    while pos < len(raw):
        end = raw.index(b"\n", pos)
        size = int(raw[pos:end].split()[2])
        body, pos = raw[end + 1:end + 1 + size], end + size + 2
        if size <= MAX_FILE:
            try:
                out.append(body.decode("utf-8"))
            except UnicodeDecodeError:
                continue
    return tag, out


def private_text(data: dict, cfg: config.Config) -> None:
    """``--private-text`` (brain.privatetext): the tree's files compared with the personal brain's rules and notes by
    windows of 8 words, its findings (check ``text``) added to ``data``; never stamped, never in the stamp's key. A
    passage the repo's last release holds already is counted in a note, not refused (:func:`_release_texts`)."""
    from . import privatetext
    idx = privatetext.index(cfg)
    repo, r = Path(data["repo"]), rules(cfg)
    held = []
    for path in boundary.tracked(repo):
        if r.allowed(path) or path in data["unread"] or not (repo / path).is_file() \
                or (repo / path).stat().st_size > MAX_FILE:
            continue
        try:
            text = (repo / path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        held += [(path, *run) for run in privatetext.runs(text, idx)]
    tag, texts = _release_texts(repo) if held else ("", [])
    old = privatetext.released(texts, {w for *_, windows in held for w in windows}) if tag else set()
    found = [asdict(Finding("text", path, line, f"8 words or more of {src}")) for path, line, src, windows in held
             if not old.issuperset(windows)]
    quoted = [f"{path}:{line} ({src})" for path, line, src, windows in held if old.issuperset(windows)]
    if quoted:
        data["notes"].append(f"private text: {len(quoted)} passage(s) of the rules or notes are in {tag} already, public "
                             f"since, and pass: {', '.join(quoted[:5])}{', ...' if len(quoted) > 5 else ''}")
    data["findings"] += found
    data["counts"]["text"] = len(found)
    data["notes"].append(f"private text: {len(idx)} window(s) of 8 words from {len(privatetext.sources(cfg))} rules "
                         "and notes file(s) compared")


def _misused(history: bool, engine: bool, text: bool, pr_body: str | None) -> str:
    """Why these options do not go together, '' when they do."""
    if pr_body is not None and (engine or not history):
        return "--pr-body goes with --history (the PR of the branch's commits)"
    return "--private-text reads a public repo's own files, not the engine side (--engine)" if text and engine else ""


def main(repo: Path, *, history: bool = False, remote: str = "", engine: bool = False, as_json: bool = False,
         text: bool = False, pr_body: str | None = None) -> int:
    wrong = _misused(history, engine, text, pr_body)
    if wrong:
        print(f"brain check --public: {wrong}")
        return 2
    try:
        data = check(repo, history=history, remote=remote, engine=engine, pr_body=pr_body)
    except PublicError as exc:
        print(f"brain check --public: {exc}")
        return 2
    cfg = config.load()
    if text:   # before a tag: the private text too, and no stamp from this run
        private_text(data, cfg)
        if as_json:
            print(json.dumps({**data, "stamp": None}, ensure_ascii=False, indent=1, sort_keys=True))
        else:
            print("\n".join(render(data, None, unranged(data, cfg))))
        return 1 if data["findings"] or data.get("gitleaks_failed") or unranged(data, cfg) else 0
    where = stamp(data, cfg) if is_public(data["slug"], cfg) else None
    if as_json:
        print(json.dumps({**data, "stamp": where.as_posix() if where else None}, ensure_ascii=False, indent=1,
                         sort_keys=True))
    else:
        print("\n".join(render(data, where, unranged(data, cfg))))
    return 1 if data["findings"] or data.get("gitleaks_failed") or unranged(data, cfg) else 0

"""The projects the brain command knows (``brain --project NAME``, ``brain <view> --all``, ``brain projects``): the
registry ``projects.yaml`` at the Brain repo's root, or the file ``$BRAIN_PROJECTS`` names (wi-brain-project-views,
spec 2026-10-30 §3.14).

One entry per project, its paths relative to the project's root (these are the defaults)::

  acme: {root: ../demo, stores: [notes/graph], journal: notes/journal.md, decisions: notes/decisions.md}

:data:`KEYS` documents every key an entry may hold (``brain projects --keys`` prints them) and :func:`check` refuses
another one (``brain check --all``); loading never fails on them, so a bad entry never stops another command.
``title`` says in one line what the project is. ``journal`` and ``decisions`` take a path or a list: the first is the
one ``brain journal add`` and ``brain adr new`` write, every one is read by the views. ``ledgers`` names the
project's other append-only ledgers (``{name: path}``), whose size and last write ``brain status`` shows.
``shared_ids`` waives an id that a store of this project shares with another store (``{id: reason}``): ids are unique
across every store of every project, checked by :func:`collisions`. ``plugin`` names the project's command plugin, whose
subcommands ``brain <project> ...`` runs: an entry point of the group brain.plugins or ``module:attr``
(brain.plugins). ``parent`` places the project in the scope tree (brain.scopes,
wi-brain-scope-tree): a container of scopes.yaml, another project, or global (the default). ``standards`` opts the
project in to the standards registry (brain.standards, docs/standards.md): its profiles and stage select the rows it
follows, ``include`` and ``exclude`` adjust them, ``catalogs`` names the brain's local catalogs (relative to the
registry's folder, as ``root`` is); a project without it follows none. ``formats`` registers the project's own
persisted formats (glob, repo, class, version, schema, fixtures, a ``check`` command in any language) and
``migrations`` the scout's glob check (a change of a ``when`` file adds a file of each ``add`` glob): their
declarations are checked here, the commands run only by ``brain formats check`` (brain.formats, PF-1).

``production`` lists the checkouts a service or a scheduled task runs from, relative to the root (no default): the
core plugin's guards refuse tool edits and git changes there (brain.guards). ``stacks`` declares the project's stacks,
inline or as a YAML file relative to the root, for ``brain up / down / health`` (brain.stacks). ``repos`` lists the
repos the project spans, for ``brain audit`` (brain.audit): a path relative to the root, or a mapping ``{path, name,
entry, roots, waive, item, lang, scout_limit}`` (default: the root, plus every production checkout not listed;
``waive``'s globs leave out a module, a script, and a test or a doc of doc.links and test.links, each with its reason);
``audit: {spec: <id>}`` names the spec the audit's debt items link to. They are read by :func:`repos_of`, which
raises RepoError on a bad entry (exit code 2), so another command never fails on them. ``code_index`` lists
the repos ``brain index`` has GitNexus index, relative to the root (brain.codeindex). ``notify`` declares the
notification channels and the project's routes per level, inline or as a YAML file relative to the root, for ``brain
notify`` (brain.notify). ``alerts`` declares where the project's alerts come from (scheduled tasks, stacks,
alert files, event folders) and their levels, inline or as a YAML file relative to the root, for ``brain alerts`` and
``brain status`` (brain.alerts). ``schedules`` declares the brain commands the machines' schedulers run (the alerts
pass, a daily canary), inline or as a YAML file relative to the root, for ``brain schedule`` and the installer's
schedule step (brain.schedule). ``schedules_owner`` names where the tasks its own installer registers (found in the
scheduler, not declared) change, ``{file, apply, floors}``, for ``brain schedule list`` (brain.schedview).

An entry with ``access: read`` is a project the brain **reads and never writes** (another repo's own sessions write
it): it holds ``title``, ``access``, ``parent`` (its place in the scope tree) and ``classes`` only, the shape of a
mount, so no root, store, ledger, guard or rendered rule reaches into it. :func:`load` never returns one, :func:`get`
refuses one (every ``--project``), :func:`readonly` lists them, and ``brain projects``, ``brain status --all`` and the registry's
check count them. ``access: write`` is the default, the brain writing the project by PR; any other value is an error,
and the entry is not loaded until it is one (the key narrows: a typo never opens a way in). A brain older than the one
that knows the key reads such an entry as a full project, so it lands in a registry only once every machine runs it.

**Projects that share a root.** The first project registered at a root owns it (a hosted entry, ``backlog:``, is never
loaded at a shared root, whichever comes first: brain.hosted); each next one gets
``Project.shares_root_with`` (the owner's name). It spans no repo by default, and the brain runs only its stores'
passes for it: the root's own (the records and their view, the decision queue, the rendered files, the links and
FEATURES.md, the public gate, the hygiene line) stay the owner's. It declares its own stores, journal and decision log
(the defaults are the owner's files), none of them held by a project registered at the root before it, its decision
logs inside the root; until it does, it is not loaded (:func:`get` says why, :func:`check` lists it), so no command
writes the owner's files through it. Each store's board and roadmap (and its module map) sit in its parent folder,
research_graph covering the project's decision logs from its first store only; the first store of a project that owns
its root keeps research_graph's defaults (notes/, notes/decisions.md), so nothing changes for it (:func:`views_dir`,
:func:`layout`). A store whose views folder an earlier store at its root uses is not synced (:func:`view_clashes`).
``--store`` names a store of the project that lists it (:func:`lister`), so it runs with that project's layout.

An entry with a ``status`` other than ``active`` is a **tombstone** (brain.projectids, spec-brain-project-ids ID-1,
ID-2): the entry of a project that ended (merged, split, became-process, archived), kept so that its id and aliases
are never reused and its records still resolve. It holds title, label, status, aliases, parent, classes and access
only; :func:`load` never returns it, :func:`get` says why, :func:`tombstones` lists them. The key **narrows**: a status
this engine does not know is never read as a live project. A project's key is its **id**, frozen at birth; ``aliases``
are the names it had (``--project`` resolves one with a notice) and ``label`` a short display name; brain.projectids
checks them.

An entry with a ``tenant`` key is a **mount**, not a project: an HMaaS tenant is another brain, with its own root,
registry and keys, mounted opaque in the operator's registry (wi-brain-hmaas-multitenant, spec-brain-hmaas §6;
SCOPE-6). It holds ``title``, ``tenant``, ``parent`` (its place in the scope tree) and ``classes`` only,
``{export: <path>}`` naming where the tenant drops its contract export (relative to ``$BRAIN_HOME``). :func:`load`
never returns a mount, so no command reads into it; :func:`get` refuses one; :func:`mounts` lists them, and
``brain status --all`` counts them without opening anything.

A relative root is read from the registry's folder, else from its main checkout's when the registry sits in a git
worktree (a worktree under a scratchpad has no ``../demo`` beside it). The registry is found through
``$BRAIN_PROJECTS``, else the places of :func:`brain.paths.bases`: ``$CLAUDE_BRAIN_DIR`` (a project's name for the
Brain checkout), ``$BRAIN_PERSONAL``, the repo acted on, the pointer ``<BRAIN_HOME>/personal.json`` (a hook's case:
the plugin runs from a cached copy), then a checkout that still holds this package.

A registry found outside a worktree (``$BRAIN_PROJECTS``, ``$BRAIN_PERSONAL``: the owner's brain) names its projects at
their main checkouts. The reads that follow :func:`seen_from` (the stores an edge names, brain.crossstore; the
registry of modules another store keeps, brain.modules) find the projects registered at that checkout, or in a folder
of it, at the worktree, at its commit (the one writer of the views runs in a worktree at origin's tip while the main
checkout lags, wi-brain-worktree-crossstore-read), except a store the worktree lacks and the main checkout holds
untracked (ignored, a repo of its own), read in the main checkout under the label it has there; every other read of
the registry keeps :func:`load`.
"""

from __future__ import annotations

import contextlib
import os
import re
import subprocess
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from . import graph, paths, projectids, schema

REGISTRY = "projects.yaml"
DEFAULTS = {"stores": ["notes/graph"], "journal": "notes/journal.md", "decisions": "notes/decisions.md"}
# Every key of a project's entry, with what it holds: brain projects --keys prints them, check() refuses another one.
KEYS = {
    "root": "the project's main checkout, relative to the registry's folder (default: .)",
    "kind": "knowledge: the owner's notes home (brain notes, brain.knowledge), an entry of title, kind, root, parent and classes "
            "only, never loaded as a project (no backlog, no journal, no store the brain writes); any other value "
            "is an error",
    "title": "one line saying what the project is, for the views",
    "stores": "its graph stores, relative to the root (default [notes/graph]); brain item writes the first",
    "backlog": "where its items live when another project's store holds them (a hosted project), {in: <project>[:"
               "<store>], where: <clause>}: the host (a registered project; a hosted one chains, at any depth) and "
               "the filter, {repo: NAME|[...]}, {module: ID|[...]} (an exact match on props.repo/repos, "
               "props.module), {any: [...]} or {all: [...]}; an unknown clause refuses the project (it narrows); "
               "not with stores: (brain.hosted)",
    "overlays": "other repos' graph stores read with its first store, read-only (research_graph's --overlay: their own "
                "schema.yaml, nodes, edges and external.yaml), relative to the root: a path or a list; brain impact "
                "walks them and the code map places their CodeRefs; never written",
    "journal": "its journals: a path or a list (default notes/journal.md); brain journal add writes the first",
    "decisions": "its decision logs (ADR, SDR): a path or a list (default notes/decisions.md); brain adr new writes "
                 "the first",
    "ledgers": "its other append-only ledgers, {name: path relative to the root}; brain status shows their size and "
               "last write",
    "production": "the checkouts a service or a scheduled task runs from, relative to the root; the core plugin's "
                  "guards refuse edits and git changes there (brain.guards)",
    "repos": "the repos it spans, for brain audit: a path or {path, name, entry, roots, waive, item, lang, "
             "scout_limit, tools} (default: the root and the production checkouts); tools: the report each of its "
             "own tools writes, {lint|typecheck|test|coverage|format: {report, format, tool}} (brain.langs)",
    "audit": "{spec: <id>, max_lines: N, complexity: N}: the spec brain audit's debt items link to; brain audit "
             "--diff's structure thresholds (default 1000 lines per code file, cyclomatic complexity 15)",
    "code_index": "the repos brain index has GitNexus index, relative to the root: a path or {path, branch}",
    "stacks": "what brain up / down / health start, stop and check: a mapping, or a YAML file relative to the root",
    "notify": "brain notify's channels and the project's routes per level: a mapping, or a YAML file relative to the "
              "root (brain.notify)",
    "alerts": "where brain alerts reads its alerts: scheduler folders, tasks and their cadences, stacks, alert files, "
              "event folders, levels; a mapping, or a YAML file relative to the root (brain.alerts)",
    "schedules": "the brain commands a machine's scheduler runs, {name: {command, every, at, at_logon, machines, "
                 "timeout, enabled}}: a mapping, or a YAML file relative to the root; installed by brain schedule "
                 "install --apply, the installer's schedule step (brain.schedule)",
    "schedules_owner": "where the scheduled tasks its own installer registers change (found under its alerts: "
                       "scheduler: folders, not declared in schedules:), {file, apply, floors: {task: cadence}}: the "
                       "settings file relative to the root, the command that applies it, a collector's slowest "
                       "cadence; brain schedule list shows them and flags a task below its floor (brain.schedview)",
    "shared_ids": "ids its stores may share with another store, {id: reason of 15 characters or more}; any other id "
                  "found in two stores fails brain check --all",
    "usage": "the usage governor's caps for this project, {sessions: N, brainstorms: N, warn: PCT, critical: PCT}: "
             "lower than config.json usage.guard's, never higher (brain.governor); with scopes.yaml at v: 2, for the "
             "projects under it too (brain.inherit)",
    "plugin": "its command plugin, whose subcommands brain <project> ... runs: an entry point name of the group "
              "brain.plugins, or module:attr (brain.plugins)",
    "tenant": "makes the entry a tenant mount: another brain, opaque, that no command reads into; {export: where the "
              "tenant drops its contract export, relative to BRAIN_HOME}; a mount holds title, tenant, parent and "
              "classes only",
    "access": "write (the default: the brain writes the project, by PR) or read (it reads the project and never "
              "writes it: an entry of title, access, parent and classes only, which no command loads, names or "
              "writes into)",
    "parent": "its place in the scope tree: a container of scopes.yaml, another project (a sub-project), or global "
              "(the default); brain scopes shows the tree, brain check --all checks it (brain.scopes)",
    "classes": "{floor: <class>}: the project's own class floor in the scope tree (DENY-1): its stores are at least "
               "that class (brain classes), and a floor of private or stricter puts its name and repos in "
               "public.deny.repos when public.deny_from_tree is on (brain.scopes)",
    "standards": "its standards opt-in, {profiles, stage, include, exclude: {id: reason}, catalogs, coverage: {id: "
                 "status}}: the rows it follows, how it meets them (brain standards; docs/standards.md); else none",
    "formats": "its persisted formats, a list of {id, glob, repo, class, version, schema, fixtures, check, timeout}: "
               "the declarations checked by brain check, the check: commands run only by brain formats check "
               "(brain.formats)",
    "lifecycle": "its lifecycle (spec-brain-product-lifecycle LC-1), {typologies, stage, shape, profile, since, "
                 "paused}: typologies (the typology catalog's ids, brain typologies) give its items' clauses of done "
                 "(brain item clauses, brain item close); stage (a catalog stage), shape (living, finite) and "
                 "profile (maker, client, startup, internal, open-source, research) are checked, an unknown value a "
                 "note (strict, under config.json projects.lifecycle_strict: an error); brain project add writes "
                 "typologies, stage, since and profile from its qualification; the rest is read by "
                 "wi-brain-lifecycle-stage",
    "migrations": "the scout's glob check, a list of {when, add, repo}: a change of a when file comes with a new file "
                  "of each add glob (a migration, a fixture), else brain audit --diff finds it (brain.formats)",
    "aliases": "the names it had or people type, a list of ids (kebab-case from a letter): --project and a scope "
               "reference resolve one to its id with a notice; unique across every id and alias of the registry and "
               "the scope tree, never reused (brain.projectids)",
    "label": "a short display name (title stays the one line saying what it is); its key is its id, frozen at "
             "birth: a rename changes the title or the label, never the key (brain.projectids)",
    "status": "active (the default), or the fate of a project that ended: merged, split, became-process, archived; "
              "an entry of another status is a tombstone of title, label, status, aliases, parent, classes, access, "
              "lineage and repos (read for their names only: the deny feed, its Project node) only, which no "
              "command loads, its id and aliases reserved for ever; --project on a merged one runs as the project "
              "it was merged into, with a notice (brain.projectids)",
    "lineage": "where the project went, a list of events, each one kind with its date and decision: {merged_into: "
               "<id>, at: YYYY-MM-DD, adr: <adr id>}, {split_into: [<id>, ...], ...}, {split_from: <id>, ...}, "
               "{became: <a process, procedure or schedule>, ...}; merged_into goes with status merged, became with "
               "became-process, split_into with active (the original keeps its id) or split, split_from on the new "
               "project; targets are registry ids, never aliases; brain sync's Project nodes (project-<id>) carry "
               "it as edges (brain.projectids, brain.projectnodes)",
    "perimeter": "whom the project mainly serves, one of life, career, enterprise, institution, gov, foundation "
                 "(foundation: what serves every perimeter); a project without one inherits the "
                 "nearest one along its scope chain (a container of scopes.yaml or a parent project), its own value "
                 "winning; an unknown value a note (strict, CI: an error), kept by readers; brain projects "
                 "--perimeter filters by it (brain.scopes.facets)",
    "distribution": "own (the owner's own use) or distributed (a product used by others); inherited and checked as "
                    "perimeter is",
    "owned": "the files nobody edits by hand, a list of {kind, paths, use, since}: kind generated (the views' one "
             "writer), frozen (nobody any more, since a date) or command (a command a session runs, which then commits "
             "the file); paths, globs from the root; use, what to do instead; brain check, brain views and the "
             "commit guard read it (brain.ownedpaths; docs/guards.md, Owned files)",
    "software": "the software pack's keys grouped (wi-brain-software-pack), {repos, audit, code_index, production}: each "
                "as at the top level, where it stays accepted as an alias; a key given in both places is an error",
}
# The software pack's keys (brain.typology_packs, the engine's software pack's registry: part): grouped under
# ``software:``, read at the top level too (their place before the packs, an alias for era 1).
SOFTWARE = "software"
SOFTWARE_KEYS = ("repos", "audit", "code_index", "production")
LIFECYCLE_KEYS = ("typologies", "stage", "shape", "profile", "since", "paused")   # LC-1; typologies read so far
# LC-1's profiles (the purpose and the audience, question 1 of the qualification, spec-brain-product-lifecycle 3.10)
LIFECYCLE_PROFILES = ("maker", "client", "startup", "internal", "open-source", "research")
ACCESS = ("write", "read")
# The facets of a project: whom it mainly serves, the perimeters of a life and of organisations (life, career,
# enterprise for a venture or an established company, institution with the associations, gov, and foundation: what
# serves every perimeter), and who uses it (own, distributed: a product used by others). Version 1 of the key: a later engine may add a value, which this one notes and
# keeps (facet_errors, brain.scopes.facets).
PERIMETER = "perimeter"
DISTRIBUTION = "distribution"
PERIMETERS = ("life", "career", "enterprise", "institution", "gov", "foundation")
DISTRIBUTIONS = ("own", "distributed")
FACETS = {PERIMETER: PERIMETERS, DISTRIBUTION: DISTRIBUTIONS}
# every entry may hold its names besides (brain.projectids.NAME_KEYS: aliases, label), whatever its kind
READ_ONLY_KEYS = {"title", "access", "parent", "classes", "lineage", *FACETS, *projectids.NAME_KEYS}
KNOWLEDGE = "knowledge"
KNOWLEDGE_KEYS = {"title", "kind", "root", "parent", "classes", *projectids.NAME_KEYS}   # a notes home: the folder brain notes reads
# the decision logs research_graph covers for a store given none (research_graph.validate.DEFAULT_DECISIONS; not
# imported: a guard reads this module on every call)
GRAPH_DECISIONS = ("notes/scientific_decisions.md", "notes/decisions.md")
# What a mount's tenant: mapping may hold (wi-brain-tenant-export reads the export; a mount only says where it lands).
TENANT_KEYS = {"export": "the file the tenant's contract export is dropped into: absolute, ~, or relative to BRAIN_HOME"}
MOUNT_KEYS = {"title", "tenant", "parent", "classes", *projectids.NAME_KEYS}
REPO_KEYS = {"path", "name", "entry", "roots", "waive", "item", "lang", "scout_limit", "tools"}
AUDIT_KEYS = {"spec", "max_lines", "complexity"}
REPO_NAME = re.compile(r"[a-z0-9][a-z0-9_.-]*")
WAIVE_REASON = 15


@dataclass
class Project:
    name: str
    root: Path
    stores: list[Path] = field(default_factory=list)
    journal: Path | None = None      # the journal brain journal add writes: journals[0]
    decisions: Path | None = None    # the log brain adr new writes: decision_logs[0]
    registered: bool = True
    production: list[Path] = field(default_factory=list)
    stacks: dict | str | None = None
    repos: list = field(default_factory=list)    # the repos: entries as declared; parsed by repos_of()
    audit: dict = field(default_factory=dict)
    code_index: list = field(default_factory=list)
    notify: dict | str | None = None
    alerts: dict | str | None = None
    schedules: dict | str | None = None
    schedules_owner: object = None   # where its own installer's tasks change, as declared (brain.schedview.owner)
    title: str = ""
    journals: list[Path] = field(default_factory=list)
    decision_logs: list[Path] = field(default_factory=list)
    ledgers: dict[str, Path] = field(default_factory=dict)
    shared_ids: dict = field(default_factory=dict)
    plugin: object = None            # its command plugin as declared (brain.plugins)
    shares_root_with: str = ""       # the project registered first at this root, which owns it ('': this one does);
    # a hosted entry (brain.hosted) is never loaded at a shared root, so it never owns one
    standards: object = None         # its standards: opt-in as declared (brain.standards.selection); None: none
    registry_dir: Path | None = None  # the registry's folder: where its standards.catalogs are read from
    formats: object = None           # its formats: as declared (brain.formats.formats_of)
    migrations: object = None        # its migrations: as declared (brain.formats.migrations_of)
    lifecycle: dict = field(default_factory=dict)   # its lifecycle: as declared (LC-1; typologies read)
    overlays: list[Path] = field(default_factory=list)   # other repos' stores, read-only over the first store
    backlog: dict | None = None      # its backlog: as declared, a slice of a host's store (brain.hosted)


@dataclass
class Repo:
    """A repo of a project, as brain audit reads it."""
    name: str
    path: Path
    production: bool = False
    entry: list[str] | None = None        # seeds of the production closure; None: the default (console scripts)
    roots: list[str] | None = None        # package roots; None: discovered
    waive: dict[str, str] = field(default_factory=dict)   # glob -> reason: units left out of the counts
    item: str = ""                        # the item that holds its debt (default wi-debt-<name>)
    lang: str = "py"                      # ts: module checks delegated to the repo's own checker
    scout_limit: int = 3
    folder: str = ""                      # its main checkout's folder name, case kept (a CodeRef's <repo> token)
    tools: dict = field(default_factory=dict)   # slot -> {report, format, tool}: its own tools' reports (brain.langs)


@dataclass
class ReadOnly:
    """A project the brain reads and never writes: its name and title; nothing else is declared."""
    name: str
    title: str = ""


@dataclass
class Mount:
    """A tenant mounted opaque: its name, its title and where its contract export lands; nothing else is known."""
    name: str
    title: str = ""
    export: Path | None = None


class RepoError(ValueError):
    """A bad repos: or audit: entry in the registry (brain audit exits 2)."""


def registry_file(root: Path | None = None) -> Path | None:
    env = os.environ.get("BRAIN_PROJECTS")
    if env:
        return Path(env).expanduser()
    for base in paths.bases(root):
        if (base / REGISTRY).is_file():
            return base / REGISTRY
    return None


def _paths(value) -> list[str]:
    """A path or a list of paths, as declared; anything else is left out (check() reports it)."""
    value = [value] if isinstance(value, str) else value
    return [v for v in value if isinstance(v, str) and v] if isinstance(value, list) else []


def _project(name: str, entry: dict, root: Path) -> Project:
    e = {**DEFAULTS, **lifted(entry if isinstance(entry, dict) else {})}
    journals = [root / j for j in _paths(e["journal"]) or [DEFAULTS["journal"]]]
    logs = [root / d for d in _paths(e["decisions"]) or [DEFAULTS["decisions"]]]
    ledgers = e.get("ledgers") if isinstance(e.get("ledgers"), dict) else {}
    return Project(name, root, [root / s for s in _paths(e["stores"])], journals[0], logs[0],
                   production=[Path(os.path.normpath(root / p)) for p in _paths(e.get("production"))],
                   stacks=e.get("stacks"), repos=e.get("repos") or [], audit=e.get("audit") or {},
                   code_index=list(e.get("code_index") or []), notify=e.get("notify"), alerts=e.get("alerts"),
                   schedules=e.get("schedules"), schedules_owner=e.get("schedules_owner"),
                   title=str(e.get("title") or ""), journals=journals, decision_logs=logs,
                   ledgers={str(k): root / v for k, v in ledgers.items() if isinstance(v, str) and v},
                   shared_ids=dict(e["shared_ids"]) if isinstance(e.get("shared_ids"), dict) else {},
                   overlays=[Path(os.path.normpath(root / s)) for s in _paths(e.get("overlays"))],
                   plugin=e.get("plugin"), standards=e.get("standards"), formats=e.get("formats"),
                   migrations=e.get("migrations"),
                   lifecycle=dict(e["lifecycle"]) if isinstance(e.get("lifecycle"), dict) else {},
                   backlog=e.get("backlog"))


def _resolve_root(rel: str, base: Path) -> Path:
    p = Path(os.path.expanduser(rel))
    if p.is_absolute():
        return p.resolve()
    here = (base / p).resolve()
    if here.exists():
        return here
    main = paths.main_checkout(base)
    return (main / p).resolve() if main else here


def raw(root: Path | None = None) -> dict:
    """The registry as declared ({} when there is none or it is not a mapping)."""
    f = registry_file(root)
    if not f or not f.is_file():
        return {}
    data = graph.load_yaml(f.read_text(encoding="utf-8")) or {}   # libyaml: a guard reads it on every call
    return data if isinstance(data, dict) else {}


def is_mount(entry) -> bool:
    """A tenant mount: an entry with a ``tenant`` key (another brain, never read into)."""
    return isinstance(entry, dict) and "tenant" in entry


def is_read_only(entry) -> bool:
    """A project the brain reads and never writes: ``access: read``, and only that value (a typo is
    :func:`bad_access`, never a deliberate read-only project); a tombstone is not one, whatever its access."""
    return isinstance(entry, dict) and entry.get("access") == "read" and not is_tombstone(entry)


def is_tombstone(entry) -> bool:
    """The entry of a project that ended (a ``status`` other than active, brain.projectids): never loaded."""
    return not is_mount(entry) and not is_knowledge(entry) and projectids.is_tombstone(entry)


def tombstones(root: Path | None = None) -> dict[str, str]:
    """{name: its status} of the tombstones, in the registry's order."""
    return {str(n): projectids.status(e) for n, e in raw(root).items() if is_tombstone(e)}


def is_knowledge(entry) -> bool:
    """The owner's notes home (``kind: knowledge``, brain.knowledge): never loaded as a project, listed by
    :func:`knowledge`. Another kind is an error (check()) and is not loaded either."""
    return isinstance(entry, dict) and "kind" in entry


def knowledge(root: Path | None = None) -> dict[str, Path]:
    """{name: its folder} of the notes homes (``kind: knowledge``), in the registry's order: the root relative to the
    registry's folder."""
    f = registry_file(root)
    out = {}
    for name, entry in raw(root).items():
        if is_knowledge(entry) and entry.get("kind") == KNOWLEDGE and f is not None:
            out[str(name)] = _resolve_root(str(entry.get("root") or "."), f.parent)
    return out


def bad_access(entry) -> bool:
    """An entry whose ``access`` is neither read nor write: invalid, reported as such (check(), :func:`unloaded`, the
    neutral source), never loaded (the key narrows: a typo never opens a way in) and never shown as read only."""
    return isinstance(entry, dict) and "access" in entry and entry["access"] not in ACCESS


def invalid_access(root: Path | None = None) -> dict[str, object]:
    """{name: its access value} of the entries whose access is neither read nor write, in the registry's order."""
    return {str(name): entry["access"] for name, entry in raw(root).items()
            if not is_mount(entry) and bad_access(entry)}


def _skipped(entry) -> bool:
    """An entry the registry's walk never loads: a tenant mount, a read-only project, an invalid access."""
    return (is_mount(entry) or is_tombstone(entry) or is_read_only(entry) or bad_access(entry)
            or is_knowledge(entry))


def load(root: Path | None = None) -> dict[str, Project]:
    """The registered projects; a tenant mount and a read-only project are not, so no command that walks them reads
    into the one or writes into the other. A project registered at a root another one holds (registered before it)
    shares it: ``shares_root_with`` names that owner; it is loaded only once it declares its own files
    (:func:`_claims`). An owner skipped for its access value still holds its root (:func:`_claimant`), unless it is
    hosted. A hosted entry (``backlog:``, brain.hosted) at a root another entry is registered at, a skipped one
    included, is never loaded, whichever comes first."""
    return _load(root)[0]


def refused(root: Path | None = None) -> dict[str, list[str]]:
    """{a project at a shared root that is not loaded: why (:func:`_claims`)}, in the registry's order."""
    return {name: why for name, (_, why) in _load(root)[1].items()}


#: The keys of an entry that name a local path a guard protects (its root, production checkouts and repos).
GUARDED_PATH_KEYS = ("root", "production", "repos")


def guarded(root: Path | None = None) -> list[Project]:
    """Every project a guard protects (brain.guards, brain.governor): the loaded ones, those at a shared root that
    are not loaded yet, and every entry the walk skips as read only (``access: read``) or as invalid (an access value
    check() refuses, :func:`bad_access`) that still names a local path. A refusal to load never lifts a guard: a typo
    in ``access``, or ``access: read`` added to a project that has a production checkout, keeps its checkouts refused
    to edits while brain check is red. A valid read-only entry (title, access, parent, classes) names no path."""
    loaded, refused = _load(root)
    out = list(loaded.values()) + [p for p, _ in refused.values()]
    f = registry_file(root)
    for name, entry in raw(root).items():
        # a tombstone's repos: are names, never paths (brain.projectids.TOMBSTONE_KEYS): only its root or production
        # (refused by check()) keep a guard on
        keys = GUARDED_PATH_KEYS[:2] if is_tombstone(entry) else GUARDED_PATH_KEYS
        if is_mount(entry) or not _skipped(entry) or not any(k in lifted(entry) for k in keys):
            continue
        try:
            out.append(_project(str(name), entry, _resolve_root(str(entry.get("root") or "."), f.parent)))
        except (TypeError, ValueError):   # a malformed path value: check() names it; the other entries stay guarded
            continue
    return out


def _load(root: Path | None = None) -> tuple[dict[str, Project], dict[str, tuple[Project, list[str]]]]:
    """(the projects loaded, {a project at a shared root not loaded: (it, why)}), in the registry's order."""
    f = registry_file(root)
    out: dict[str, Project] = {}
    refused: dict[str, tuple[Project, list[str]]] = {}
    owners: dict[str, str] = {}
    held: dict[str, dict[str, tuple[str, str]]] = {}   # root -> normalised path -> (the project that holds it, kind)
    walked, at = _walk(root, f)
    for entry, p in walked:
        skipped = _skipped(entry)
        entry = entry if isinstance(entry, dict) else {}
        p.registry_dir = f.parent
        why = _hosted_shared(p, at)   # brain.hosted: a root of its own, whatever the order
        if why:
            refused[p.name] = (p, why)
            continue
        owner = owners.setdefault(_norm(p.root), p.name)
        p.shares_root_with = "" if owner == p.name else owner
        files = held.setdefault(_norm(p.root), {})
        why = _claims(p, entry, files) if p.shares_root_with and not skipped else []
        if why:
            refused[p.name] = (p, why)
            continue
        for kind, paths_ in _files(p).items():
            for x in paths_:
                files.setdefault(_norm(x), (p.name, kind))
        if not skipped:
            out[p.name] = p
    return out, refused


def _walk(root: Path | None, f: Path | None) -> tuple[list[tuple[object, Project]], dict[str, list[str]]]:
    """(each entry :func:`_load` goes through, with its project; each root -> the entries registered there), in the
    registry's order. A hosted entry the walk skips is only in the second: it holds no root (:func:`_claimant`), yet
    another hosted entry at its root is refused (:func:`_hosted_shared`)."""
    walked = [(e, p) for n, e in raw(root).items() if (p := _walked(str(n), e, f.parent)) is not None]
    at = _at_roots([p for _, p in walked])
    return [(e, p) for e, p in walked if p.backlog is None or not _skipped(e)], at


def _at_roots(walked: list[Project]) -> dict[str, list[str]]:
    """Each root -> the entries registered there, in the registry's order."""
    at: dict[str, list[str]] = {}
    for p in walked:
        at.setdefault(_norm(p.root), []).append(p.name)
    return at


def _hosted_shared(p: Project, at: dict[str, list[str]]) -> list[str]:
    """Why a hosted entry (brain.hosted) is not loaded: another entry is registered at its root, one the walk skips
    included ([] otherwise)."""
    others = [n for n in at.get(_norm(p.root), ()) if n != p.name]
    return [_shared_hosted(p.name, others[0])] if p.backlog is not None and others else []


def _walked(name: str, entry, base: Path) -> Project | None:
    """The project an entry gives the registry's walk (:func:`_load`): its claimant for an entry the walk skips
    (:func:`_claimant`, None when it is registered at no root), else the project as declared."""
    if _skipped(entry):
        return _claimant(name, entry, base)
    entry = entry if isinstance(entry, dict) else {}
    return _project(name, entry, _resolve_root(str(entry.get("root") or "."), base))


def _claimant(name: str, entry, base: Path) -> Project | None:
    """An entry the walk skips that is still registered at a root: an invalid access (a typo), or ``access: read`` on
    an entry that still names its ``root`` (both refused by check()). It is never loaded, yet it keeps that root and
    the files it would write there, so the next project at that root stays a sharer and never becomes its owner (fail
    closed: a typo never hands another project the owner's views, records or rendered files). A hosted one
    (``backlog:``) keeps neither, its store being its host's: it is never taken for an owner (:func:`_walk`,
    :func:`holders`); it only counts as registered there (:func:`_hosted_shared`, :func:`lister`). None for a tenant
    mount, a notes home (its root is the notes repo's, never a project's), a valid read-only entry (no root of its
    own) or a malformed path."""
    if not isinstance(entry, dict) or is_mount(entry) or is_knowledge(entry):
        return None
    if not (bad_access(entry) or "root" in entry):
        return None
    try:
        return _project(name, entry, _resolve_root(str(entry.get("root") or "."), base))
    except (TypeError, ValueError):   # a malformed path value: check() names it
        return None


def _withheld(root: Path | None = None) -> list[Project]:
    """The entries the walk skips that are still registered at a root (:func:`_claimant`), in the registry's order: a
    hosted one too, whose store :func:`lister` refuses though it holds no file there (:func:`holders`)."""
    f = registry_file(root)
    found = ((str(n), e) for n, e in raw(root).items() if _skipped(e))
    return [p for p in (_claimant(n, e, f.parent) for n, e in found) if p is not None]


def holders(root: Path | None = None) -> list[Project]:
    """Every project that holds files at its root, in the registry's order: those loaded and the entries the walk
    skips for their access value that still hold their root (:func:`_withheld`; never a hosted one, which writes no file
    there), so that a typo in an owner's access never frees its views folder for the next project
    (:func:`view_clashes`)."""
    loaded = load(root)
    withheld = {p.name: p for p in _withheld(root) if p.backlog is None}
    return [loaded.get(n) or withheld[n] for n in map(str, raw(root)) if n in loaded or n in withheld]


def stores_of(p: Project) -> list[Path]:
    """The stores brain sync and check run for ``p``: those it lists, else its root's notes/graph (``stores: []``)."""
    return list(p.stores) or [p.root / "notes" / "graph"]


def declared(root: Path | None = None) -> dict[str, Project]:
    """Every entry of the registry with its place and its stores, the ones :func:`load` skips included (read only, ended,
    a notes home, an invalid access, refused at a shared root), for a read that must know whose a folder is and never
    walks into it. A tenant mount and a malformed entry have none (check() names the latter), nor has a read-only
    or an ended one that names no root: the default root is the registry's own folder, never its place (it is a notes
    home's)."""
    f, out = registry_file(root), {}
    for name, entry in raw(root).items():
        if f is None or is_mount(entry) or not (entry is None or isinstance(entry, dict)):
            continue
        if (is_read_only(entry) or is_tombstone(entry)) and "root" not in (entry or {}):
            continue
        try:
            out[str(name)] = _project(str(name), entry or {}, _resolve_root(str((entry or {}).get("root") or "."),
                                                                            f.parent))
        except (TypeError, ValueError):
            continue
    return out


def places(folder: Path) -> list[Path]:
    """Where ``folder`` is, then what it is in the main checkout of each linked worktree above it: a repository of its
    own may lie inside a worktree (a submodule, a clone), whose main checkout says whose it is."""
    here = folder.resolve()
    # os.path: before Python 3.14 Path.is_file raises in a folder this account cannot read
    mains = [(top, paths.linked_main(top)) for top in (here, *here.parents) if os.path.isfile(top / ".git")]
    return list(dict.fromkeys([here, *(main / here.relative_to(top) for top, main in mains if main is not None)]))


def nearest(folder: Path, among: Iterable[tuple[str, Path]]) -> list[set[str]]:
    """For each place of ``folder`` (:func:`places`): the names, ``among`` these (:func:`roots`), of the deepest root
    that holds it, several when they share that root, none when no root does."""
    among, out = list(among), []
    for place in places(folder):
        found = [(len(r.parts), n) for n, r in among if place.is_relative_to(r)]
        deepest = max(found, default=(0, ""))[0]
        out.append({n for depth, n in found if depth == deepest})
    return out


def roots(root: Path | None = None, withheld: Iterable[str] = (), here: str = "") -> list[tuple[str, Path]]:
    """(an entry of the registry, its root) for :func:`nearest`, resolved; when the registry read is a linked worktree's,
    an entry of that worktree has its root at each of its places (:func:`places`) too. Then the places of the other
    checkouts each of ``withheld`` names (:func:`_checkouts`), but of one an entry is registered at, and of one that
    ``here``, the project a session works in, names too or that lies in its root: a doubt hides a folder, and what a
    visible project names opens none that a hidden root holds."""
    f, reg = registry_file(root), declared(root)
    top = paths.worktree_top(f.parent) if f is not None else None
    top = top if paths.linked_main(top) is not None else None
    out = [(n, d.root.resolve()) for n, d in reg.items()]
    out += [(n, x) for n, r in out if top is not None and r.is_relative_to(top) for x in places(r)[1:]]
    names = set(withheld) & set(reg)
    names -= set(tombstones(root)) if names else set()   # their repos: are names (brain.projectids.TOMBSTONE_KEYS)
    own = {r for _, r in out} | {x for r in (_checkouts(reg[here]) if names and here in reg else ()) for x in places(r)}
    named = [(n, r) for n in sorted(names) for r in _checkouts(reg[n])]
    return out + [(n, x) for n, r in named if own.isdisjoint(places(r)) and here not in set().union(*nearest(r, out))
                  for x in places(r)]


def _checkouts(p: Project) -> list[Path]:
    """The checkouts ``p`` names beside its root, its ``repos:`` and its ``production:``, resolved as :func:`repos_of`
    does; a malformed one is passed over."""
    named = [e.get("path") if isinstance(e, dict) else e for e in (p.repos if isinstance(p.repos, list) else [])]
    for x in p.production:
        try:
            named.append(os.path.relpath(x, p.root))
        except ValueError:   # on another drive
            named.append(str(x))
    out = []
    for x in named:
        if isinstance(x, str) and x:
            with contextlib.suppress(OSError, ValueError, RuntimeError):   # a null character, links that loop
                out.append(_resolve_root(x, p.root))
    return out


def holder(p: Project, among: Iterable[tuple[str, Path]], withheld: Iterable[str] = ()) -> str:
    """The name ``p`` goes by for who may read it: the entry of the registry (``among``: :func:`roots`) whose root is its
    folder, or its folder's place in the main checkout, whatever name it is read under (a folder of a registered
    checkout has the checkout's: brain.resume ``project_for``); else the deepest one whose root holds it
    (:func:`nearest`); its own when none does. Of several (a root they share, a worktree inside another project's), its
    own at its root, else one of ``withheld`` (those the caller does not show): a doubt hides a folder and never shows
    it. A folder read as one of ``withheld`` is that one's whoever holds it: it has its name and its layout, so what is
    read of it would be too (a folder the registry does not name only bears its own name)."""
    among, withheld = list(among), frozenset(withheld)
    if p.registered and p.name in withheld:
        return p.name
    for place in places(p.root):
        found = {n for n, r in among if r == place}
        if found:
            return p.name if p.registered and p.name in found else max(found & withheld or found)
    found = set().union(*nearest(p.root, among))
    return max(found & withheld or found, default=p.name)


def lifecycle_for(p: Project, store: Path) -> dict | None:
    """``p``'s lifecycle when ``store`` is one of its own, else None: another project's items read their own props."""
    return p.lifecycle if store.resolve() in {s.resolve() for s in stores_of(p)} else None


def _files(p: Project) -> dict[str, list[Path]]:
    """The files a project writes at its root, by kind (:func:`stores_of`); its decision logs are those research_graph
    covers for its first store (its defaults when it gets no option: brain.projects.layout)."""
    stores = stores_of(p)
    logs = list(p.decision_logs)
    if uses_defaults(p, stores[0]):
        logs += [p.root / d for d in GRAPH_DECISIONS]
    return {"store": stores, "journal": list(p.journals), "decision log": logs}


def _claims(p: Project, entry: dict, held: dict[str, tuple[str, str]]) -> list[str]:
    """Why ``p``, at a root a project registered before it owns (a hosted entry aside: :func:`_load` refuses it at a
    shared root, never as its owner), cannot be loaded: a store, journal or decision log it does not declare (the
    defaults are the owner's), or a file a project registered there before it holds, of any kind (a journal that is
    the owner's decision log), or a decision log outside the root (a decision's anchor is a path inside it)."""
    owner = p.shares_root_with
    errors = []
    for key, kind in (("stores", "store"), ("journal", "journal"), ("decisions", "decision log")):
        if not _paths(entry.get(key)):
            errors.append(f"project {p.name}: shares its root with {owner}: it declares no {kind} of its own (the "
                          f"default is {owner}'s: give it {key}:)")
    if errors:
        return errors
    for key, kind in (("stores", "store"), ("journal", "journal"), ("decisions", "decision log")):
        for x in _files(p)[kind]:
            holder, theirs = held.get(_norm(x), ("", ""))
            if holder:
                what = "too" if theirs == kind else f"{theirs}"
                errors.append(f"project {p.name}: shares its root with {owner}: its {kind} {_rel(x, p.root)} is "
                              f"{holder}'s {what} (give it its own: {key}:)")
    errors += [f"project {p.name}: its decision log {_rel(d, p.root)} is outside its root (a decision's anchor is a "
               "path inside it)" for d in p.decision_logs if not _inside(d, p.root)]
    return errors


def _inside(path: Path, root: Path) -> bool:
    return Path(os.path.normpath(path)).is_relative_to(Path(os.path.normpath(root)))


def readonly(root: Path | None = None) -> dict[str, ReadOnly]:
    """The projects the brain reads and never writes, in the registry's order: each one's name and title. Only
    ``access: read``: another value is a typo that check() names, never a deliberate read-only project."""
    out = {}
    for name, entry in raw(root).items():
        if is_read_only(entry):
            title = entry.get("title")
            out[str(name)] = ReadOnly(str(name), title if isinstance(title, str) else "")
    return out


def _export_path(value) -> Path | None:
    if not isinstance(value, str) or not value:
        return None
    p = Path(os.path.expanduser(value))
    return p if p.is_absolute() else paths.brain_home() / p


def mounts(root: Path | None = None) -> dict[str, Mount]:
    """The tenant mounts, in the registry's order: each one's title and export file; nothing is read from them."""
    out = {}
    for name, entry in raw(root).items():
        if is_mount(entry):
            tenant = entry["tenant"] if isinstance(entry["tenant"], dict) else {}
            out[str(name)] = Mount(str(name), str(entry.get("title") or ""), _export_path(tenant.get("export")))
    return out


def unloaded(name: str, root: Path | None = None) -> str:
    """Why ``name``, an entry of the registry, is not a loaded project: a tenant mount, a project the brain reads only,
    a project at a shared root that does not declare its own files; '' for any other name. :func:`get` says it, and
    so do the commands that resolve --project themselves (brain audit, its --diff)."""
    entry = raw(root).get(name)
    if is_mount(entry):
        return (f"{name!r} is a tenant mount: another brain, opaque, that the operator does not read into (its state "
                "comes from its contract export)")
    if is_tombstone(entry):
        return projectids.why_unloaded(name, entry)
    if bad_access(entry):   # a typo, named as one: brain check --all refuses it the same way
        return f"{name!r} is not loaded: access is read or write, not {entry['access']!r}"
    if is_read_only(entry):
        return f"{name!r} is read only: the brain reads it and never writes it"
    if is_knowledge(entry):
        return f"{name!r} is a notes home (kind: {entry.get('kind')}): brain notes reads it, it is no project"
    refused = _load(root)[1].get(name)
    return f"{name!r} is not loaded: {'; '.join(refused[1])}" if refused else ""


def get(name: str, root: Path | None = None) -> Project:
    """A registered project; with ``root`` (``--root``, say a worktree), the same layout at that root. An alias
    (brain.projectids) names its project, with a notice."""
    name = projectids.canonical(name, root) or name
    reg = load(root)
    if name not in reg:
        why = unloaded(name, root)
        if why:
            raise SystemExit(f"brain: {why}")
        from . import scopes
        where = registry_file(root)
        try:
            tree = scopes.load(root)
        except (OSError, ValueError):   # a tree not read: an agent's session is told no name
            tree = None
        raise SystemExit(f"brain: unknown project {name!r} (registry {where or 'not found'}; known: "
                         f"{scopes.known(tree, reg)})")
    if root is None:
        return reg[name]
    return _moved(reg[name], raw(root).get(name), root)


def _moved(p: Project, entry, root: Path) -> Project:
    """``p``, registered as ``entry``, with the same layout at ``root`` (a worktree): its stores, journals and decision
    logs there; its overlays (another repo's stores, beside the main checkout, never a worktree), the owner it shares
    its root with and the registry's folder kept."""
    q = _project(p.name, entry if isinstance(entry, dict) else {}, root)
    q.overlays = list(p.overlays)
    q.shares_root_with = p.shares_root_with
    q.registry_dir = p.registry_dir
    return q


def seen_from(root: Path | None, at: Path | None = None) -> dict[str, Project]:
    """The registered projects (:func:`load` at ``root``) as a command reading ``at`` (a store, a folder; ``root``
    when None) sees them: when ``at`` is in a linked git worktree, each project registered at that worktree's main
    checkout, or in a folder of it that the worktree holds and that is no git repo of its own, is read in the
    worktree, at its commit (:func:`_moved`, as :func:`get` gives it at a root), in the registry's order; every other
    project as :func:`load` gives it. A store of a moved project that the worktree lacks is read in the main checkout
    when the main checkout holds it untracked (an ignored or untracked folder, a repo of its own: :func:`_tracked`),
    and labelled as the main checkout labels it (brain.crossstore._rel); one the main checkout tracks is not at the
    worktree's commit (deleted on its branch, added after it) and is not read. :func:`load` itself for a folder of a
    main checkout, one in no git repo, None, or when git cannot say the worktree's main checkout. What the stores an
    edge names (brain.crossstore) and the registry of modules another store keeps (brain.modules, brain.modulemap) are
    read from: the one writer of the views runs in a worktree at origin's tip while the main checkout lags
    (wi-brain-worktree-crossstore-read). Every other read of the registry keeps :func:`load`: the checks of this machine
    (a project absent here, brain.partial), the registry check and ``--all``, and the fail-closed reads of private ids
    (which take both, brain.commands.graph)."""
    reg = load(root)
    where = at if at is not None else root
    top = paths.worktree_top(where) if where is not None else None
    main = paths.linked_main(top)
    if main is None:
        return reg
    entries: dict | None = None
    out: dict[str, Project] = {}
    for name, p in reg.items():
        here = p.root.resolve()
        if here.is_relative_to(top) or not here.is_relative_to(main):   # already there, or not of this checkout
            out[name] = p
            continue
        there = top / here.relative_to(main)
        if here != main and (not there.is_dir() or _own_repo(here, main) or _own_repo(there, top)):
            out[name] = p   # a folder the worktree lacks (ignored, untracked) or a repo of its own (nested, vendored)
            continue
        if entries is None:
            entries = raw(root)
        q = _moved(p, entries.get(name), there)
        # a store the worktree lacks and the main checkout holds untracked (an ignored or untracked folder, a repo of
        # its own) is still read where it is; one the main checkout tracks is not at the worktree's commit: none
        mine, theirs = stores_of(q), stores_of(p)
        if len(mine) == len(theirs):
            picked = [t if not _has_store(m) and _has_store(t) and not _tracked(t, main) else m
                      for m, t in zip(mine, theirs, strict=True)]
            if picked != mine:
                q.stores = picked
        out[name] = q
    return out


def _has_store(store: Path) -> bool:
    return (store / "schema.yaml").is_file()


_TRACKED: dict[tuple[str, str], bool] = {}   # (main checkout, store) -> its schema.yaml is tracked there


def _tracked(store: Path, main: Path) -> bool:
    """Whether the main checkout ``main`` tracks ``store``'s schema.yaml (in its index): such a store, absent from a
    linked worktree, was deleted on the worktree's branch or added after its commit, and is not read from the main
    checkout's copy. False for a store outside ``main``, in a repo of its own there, untracked or ignored, and when
    git cannot say (the store is then read where it is, as before). One git run per store, kept for the process."""
    try:
        rel = store.relative_to(main).as_posix()
    except ValueError:
        return False
    key = (os.path.normcase(str(main)), rel)
    if key not in _TRACKED:
        try:
            done = subprocess.run(["git", "--literal-pathspecs", "-C", str(main), "ls-files", "--error-unmatch", "--",
                                   f"{rel}/schema.yaml"],
                                  capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return False
        _TRACKED[key] = done.returncode == 0
    return _TRACKED[key]


def _own_repo(folder: Path, top: Path) -> bool:
    """Whether ``folder``, under the checkout ``top``, is in a git repo of its own: a ``.git`` in it or in a folder
    between it and ``top`` (read from the file system, no git run)."""
    for d in (folder, *folder.parents):
        if _norm(d) == _norm(top):
            return False
        try:
            if (d / ".git").exists():
                return True
        except OSError:
            return True   # unreadable: never moved (it keeps load()'s place)
    return False


def at_root(root: Path) -> list[Project]:
    """The registered projects at ``root``, its owner first; a worktree of a registered checkout gets them at the
    worktree. [] when none is registered there."""
    root = root.resolve()
    reg = load(root)
    here = [p for p in reg.values() if _norm(p.root) == _norm(root)]
    if here:
        return here
    main = paths.main_checkout(root)
    if main and _norm(main.resolve()) != _norm(root):
        return [get(p.name, root) for p in reg.values() if _norm(p.root) == _norm(main.resolve())]
    return []


def lister(store: Path, root: Path) -> Project | None:
    """The project registered at ``root`` (at its main checkout, for a worktree) that lists ``store``, else None:
    ``--store`` naming the store of a project that shares the root runs as that project, with its layout. Fail
    closed at a root several projects share: the store of one that is not loaded (one at a shared root without its
    own files, or one skipped for its access value, hosted or not, :func:`_claimant`) is refused with the reason
    (:func:`unloaded`), and a store none lists is refused too, never run as the owner with its defaults (the board,
    roadmap and decision stubs of the owner would be written with another store's items)."""
    key = _norm(store)
    here = at_root(root)
    hit = next((p for p in here if any(_norm(s) == key for s in stores_of(p))), None)
    if hit:
        return hit
    base = root.resolve()
    main = paths.main_checkout(base)
    homes = {_norm(base)} | ({_norm(main.resolve())} if main else set())
    refused = [p for p in [p for p, _ in _load(root)[1].values()] + _withheld(root) if _norm(p.root) in homes]
    for p in refused:
        if any(_norm(s) == key for s in stores_of(p)):
            raise SystemExit(f"brain: {unloaded(p.name, root)}")
    if len(here) + len(refused) > 1:
        raise SystemExit(f"brain: --store {store}: no registered project lists it, at a root {len(here) + len(refused)} "
                         "projects share; name one with --project")
    return None


def cwd_worktree(project: Project, cwd: str | Path | None = None) -> Path | None:
    """The git worktree ``cwd`` is in, when it is a linked worktree of the repo ``project``'s root is in (same git
    common dir, not the project's own checkout), else None: a worktree of another repo (a code repo of the project,
    say) or a plain folder is never the project's root."""
    cwd = Path(cwd or os.getcwd())
    try:
        top = subprocess.run(["git", "-C", str(cwd), "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                             timeout=5, stdin=subprocess.DEVNULL).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    if not top:
        return None
    top = Path(top).resolve()
    if top == project.root.resolve():
        return None
    a, b = paths.main_checkout(top), paths.main_checkout(project.root)
    if a is None or b is None or os.path.normcase(str(a.resolve())) != os.path.normcase(str(b.resolve())):
        return None
    return top


def for_root(root: Path) -> Project:
    """The registered project whose root is ``root``, the first registered there when several share it (it owns the
    root; a hosted entry never does), else one with the default layout named after the folder."""
    root = root.resolve()
    for p in load(root).values():
        if p.root == root:
            return p
    p = _project(root.name, {}, root)
    p.registered = False
    return p


def _strings(value, where: str) -> list[str]:
    value = [value] if isinstance(value, str) else value
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise RepoError(f"{where}: a list of strings")
    return list(value)


def _norm(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _repo_folder(path: Path) -> str:
    """The folder name of the repo's main checkout (a worktree's repo keeps its name), its case kept."""
    main = paths.main_checkout(path) if (path / ".git").is_file() else None   # a linked worktree
    return (main or path).name


def _check_audit(p: Project) -> None:
    """audit: {spec, max_lines, complexity}, the thresholds whole numbers of 1 or more."""
    if not isinstance(p.audit, dict) or set(p.audit) - AUDIT_KEYS:
        raise RepoError(f"project {p.name}: audit is a mapping of {', '.join(sorted(AUDIT_KEYS))}")
    for key in ("max_lines", "complexity"):
        v = p.audit.get(key)
        if v is not None and (not isinstance(v, int) or isinstance(v, bool) or v < 1):
            raise RepoError(f"project {p.name}: audit {key} is a whole number of 1 or more")


def lifted(entry: dict) -> dict:
    """A registry entry with its ``software:`` keys read as top-level ones (the place each has before the packs); a
    key given in both places keeps the top level's (check() refuses it). Anything else as given."""
    soft = entry.get(SOFTWARE) if isinstance(entry, dict) else None
    if not isinstance(soft, dict):
        return entry
    return {**{k: v for k, v in soft.items() if k in SOFTWARE_KEYS}, **entry}


def software(p: Project) -> bool:
    """Whether the software pack's code duties (brain audit's default repo, the scout) apply to ``p`` by its kinds:
    no typology declared, or one the catalog does not know (the rule before the catalog, as the clauses of done), or
    a kind that meets the software pack's typologies (a sub-profile its entry's). A project that declares ``repos``
    opts in whatever its kinds."""
    from . import config, typologies, typology_packs
    kinds, _ = typologies.item_typologies({}, p.lifecycle)
    if not kinds:
        return True
    try:
        cat = typologies.load(config.load(p.registry_dir or p.root))
        named = typology_packs.engine().get(SOFTWARE, {}).get("typologies") or []
    except (typologies.CatalogError, typology_packs.PackError):
        return True
    return any(not cat.known(k) or cat.meets(k, named) for k in kinds)


def repos_of(p: Project, *, audit: bool = False) -> list[Repo]:
    """The repos ``p`` spans, for brain audit: its ``repos:`` entries, then each production checkout not listed (the
    root alone by default; none for a project that shares its root, whose repo is its owner's). A relative path is
    read from the root, else from its main checkout (a worktree). ``audit``: the root is the default only for a
    project the software pack's code duties apply to (:func:`software`); another kind's root is no code repo to
    audit unless it declares it in ``repos``."""
    if not isinstance(p.repos, list):
        raise RepoError(f"project {p.name}: repos is a list of paths or mappings")
    _check_audit(p)
    prod = {_norm(_resolve_root(os.path.relpath(x, p.root), p.root)) for x in p.production}
    default = not p.shares_root_with and (not audit or software(p))
    declared = p.repos or (["."] if default else [])
    decl = list(declared)
    decl += [os.path.relpath(x, p.root) for x in p.production]
    out: list[Repo] = []
    seen: set[str] = set()
    for i, entry in enumerate(decl):
        where = f"project {p.name}: repos[{i}]"
        entry = {"path": entry} if isinstance(entry, str) else entry
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            raise RepoError(f"{where}: a path, or a mapping with a path")
        unknown = set(entry) - REPO_KEYS
        if unknown:   # read mode: a newer brain's key is kept and passed over (projects.check notes it)
            for message in schema.tolerate(f"{where}: unknown key(s) {', '.join(sorted(unknown))} "
                                           f"(known: {', '.join(sorted(REPO_KEYS))})", notes=[]):
                raise RepoError(message)
        path = _resolve_root(entry["path"], p.root)
        if _norm(path) in seen:
            if i < len(declared):
                raise RepoError(f"{where}: {entry['path']} is listed twice")
            continue
        seen.add(_norm(path))
        folder = _repo_folder(path)
        name = str(entry.get("name") or folder).lower()
        if not REPO_NAME.fullmatch(name):
            raise RepoError(f"{where}: a name is lowercase letters, digits, '.', '_' and '-' ({name!r})")
        waive = entry.get("waive") or {}
        if not isinstance(waive, dict):
            raise RepoError(f"{where}: waive is a mapping of glob -> reason")
        for glob, reason in waive.items():
            if not isinstance(reason, str) or len(reason.strip()) < WAIVE_REASON:
                raise RepoError(f"{where}: waive {glob!r}: a reason of {WAIVE_REASON} characters at least")
        lang = str(entry.get("lang", "py"))
        if lang not in ("py", "ts"):
            raise RepoError(f"{where}: lang is py or ts")
        limit = entry.get("scout_limit", 3)
        if not isinstance(limit, int) or limit < 0:
            raise RepoError(f"{where}: scout_limit is a whole number")
        tools = _tools(where, entry.get("tools"))
        out.append(Repo(name, path, _norm(path) in prod,
                        _strings(entry["entry"], f"{where} entry") if entry.get("entry") is not None else None,
                        _strings(entry["roots"], f"{where} roots") if entry.get("roots") is not None else None,
                        {str(k): str(v) for k, v in waive.items()}, str(entry.get("item") or ""), lang, limit,
                        folder, tools))
    names = [r.name for r in out]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        raise RepoError(f"project {p.name}: repo name(s) used twice: {', '.join(dup)} (give a name:)")
    return out


# --- the registry checked, ids across stores, a project described ---

def _is_paths(value) -> bool:
    value = [value] if isinstance(value, str) else value
    return isinstance(value, list) and all(isinstance(v, str) and v for v in value)


def _check_mount(where: str, entry: dict) -> list[str]:
    """A mount holds title and tenant only: a root, a store or a ledger would be a way to read into another brain."""
    errors = []
    extra = sorted(set(map(str, entry)) - MOUNT_KEYS)
    if extra:
        errors.append(f"{where}: a tenant mount is opaque and holds title, tenant, parent and classes only, not "
                      f"{', '.join(extra)} (the operator never reads into another brain)")
    if "title" in entry and not isinstance(entry["title"], str):
        errors.append(f"{where}: title is a string")
    tenant = entry["tenant"]
    if not isinstance(tenant, dict):
        return errors + [f"{where}: tenant is a mapping ({{}} when nothing is declared)"]
    unknown = sorted(set(map(str, tenant)) - set(TENANT_KEYS))
    if unknown:
        errors.append(f"{where}: tenant: unknown key(s) {', '.join(unknown)} (known: {', '.join(TENANT_KEYS)})")
    if "export" in tenant and _export_path(tenant["export"]) is None:
        errors.append(f"{where}: tenant.export is a path")
    return errors


def _check_read_only(where: str, entry: dict) -> list[str]:
    """A read-only project holds title and access only (its place, class floor, names and facets besides): a root, a
    store, a ledger or a guard's list would be a way to write or read into it."""
    errors = []
    extra = sorted(set(map(str, entry)) - READ_ONLY_KEYS)
    if extra:
        errors.append(f"{where}: a read-only project holds title, access, parent and classes only, not "
                      f"{', '.join(extra)} (each is a way to write or read into it)")
    if "title" in entry and not isinstance(entry["title"], str):
        errors.append(f"{where}: title is a string")
    return errors + facet_errors(where, entry)


def facet_errors(where: str, entry: dict) -> list[str]:
    """A project's (or a container's) ``perimeter`` and ``distribution`` (:data:`FACETS`): absent is allowed; a value
    that is not a word is an error; a word this engine does not know is a note in read mode and an error in strict
    mode (CI), never dropped: a later engine's value, which readers keep as written (brain.scopes.facets)."""
    errors = []
    for key, known in FACETS.items():
        if key not in entry:
            continue
        value = entry[key]
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{where}: {key} is one of {', '.join(known)}")
        elif value not in known:
            errors += schema.tolerate(f"{where}: {key} {value!r} is not one of {', '.join(known)}")
    return errors


def _check_knowledge(where: str, entry: dict) -> list[str]:
    """A notes home holds title, kind, root, parent and classes only, and its kind is knowledge."""
    errors = []
    if entry.get("kind") != KNOWLEDGE:
        errors.append(f"{where}: kind is {KNOWLEDGE}, not {entry.get('kind')!r} (the only kind)")
    extra = sorted(set(map(str, entry)) - KNOWLEDGE_KEYS)
    if extra:
        errors.append(f"{where}: a notes home holds title, kind, root, parent and classes only, not {', '.join(extra)}")
    errors += [f"{where}: {k} is a string" for k in ("root", "title") if k in entry and not isinstance(entry[k], str)]
    return errors


def view_clashes(projs: list[Project]) -> dict[tuple[str, str], str]:
    """The stores whose views folder (:func:`views_dir`) a store registered before them at the same root uses: brain
    sync would write one's board over the other's. {(project, the store relative to its root): what to say}."""
    out = {}
    taken: dict[str, dict[str, tuple[str, Path]]] = {}
    for p in projs:
        views = taken.setdefault(_norm(p.root), {})
        for store in stores_of(p):
            folder = views_dir(p, store)
            other, theirs = views.setdefault(_norm(folder), (p.name, store))
            if (other, _norm(theirs)) != (p.name, _norm(store)):
                out[(p.name, _rel(store, p.root))] = (
                    f"project {p.name}: its store {_rel(store, p.root)} writes its views in {_rel(folder, p.root)}, "
                    f"as {other}'s store {_rel(theirs, p.root)} does (give each store a folder of its own)")
    return out


def _tools(where: str, value) -> dict:
    """A repo's tools: as brain.langs reads it; RepoError on a wrong shape (a newer engine's slot, key or format is a
    note in read mode, kept and passed over)."""
    if value is None:
        return {}
    from . import langs
    for message in langs.tools_errors(where, value):
        raise RepoError(message)
    return langs.declared(value)


def check(root: Path | None = None) -> list[str]:
    """What is wrong in the registry: an entry that is not a mapping, an unknown key, a value of the wrong shape, a bad
    repos: or audit: entry, a shared id without its reason, a tenant mount that holds more than its title and export,
    an access that is not read or write, a read-only project that holds more than its title, a store listed twice, a
    project at a shared root that is not loaded (:func:`_claims`), two stores that write their views in one folder.
    Stacks and code_index entries are checked by their own loaders (brain.stacks, brain.codeindex)."""
    from . import formats   # here: a guard reads this module on every call
    errors = []
    engine: list = []   # the engine's standards catalogs, read once for every project that opts in
    for name, entry in raw(root).items():
        where = f"project {name}"
        if entry is None:
            continue
        if not isinstance(entry, dict):
            errors.append(f"{where}: an entry is a mapping (brain projects --keys)")
            continue
        if is_mount(entry):
            errors += _check_mount(f"tenant {name}", entry)
            continue
        if is_tombstone(entry):
            errors += projectids.tombstone_errors(where, entry)
            if bad_access(entry):
                errors.append(f"{where}: access is read or write, not {entry['access']!r}")
            continue
        if bad_access(entry):
            errors.append(f"{where}: access is read or write, not {entry['access']!r}")   # not loaded until it is one
            continue
        if is_read_only(entry):
            errors += _check_read_only(where, entry)
            continue
        if is_knowledge(entry):
            errors += _check_knowledge(where, entry)
            continue
        from . import inherit   # here: it reads this module
        errors += inherit.project_errors(where, entry)
        unknown = sorted(set(map(str, entry)) - set(KEYS) - inherit.NODE_SETTINGS)
        if unknown:   # read mode: a newer brain's key, noted and kept; strict (CI): an error
            errors += schema.tolerate(f"{where}: unknown key(s) {', '.join(unknown)} (brain projects --keys lists them)")
        errors += _software_errors(where, entry)
        errors += facet_errors(where, entry)
        entry = lifted(entry)
        errors += [f"{where}: {k} is a string" for k in ("root", "title") if k in entry
                   and not isinstance(entry[k], str)]
        errors += [f"{where}: {k} is a path or a list of paths" for k in ("stores", "journal", "decisions",
                                                                         "production", "overlays") if k in entry
                   and not _is_paths(entry[k])]
        listed: set[str] = set()
        for s in _paths(entry.get("stores")):
            if _norm(Path(s)) in listed:
                errors.append(f"{where}: its store {s} is listed twice")
            listed.add(_norm(Path(s)))
        ledgers = entry.get("ledgers")
        if ledgers is not None and not (isinstance(ledgers, dict) and _is_paths(list(ledgers.values()))):
            errors.append(f"{where}: ledgers is a mapping of name -> path")
        shared = entry.get("shared_ids")
        if shared is not None and not isinstance(shared, dict):
            errors.append(f"{where}: shared_ids is a mapping of id -> reason")
        for nid, reason in (shared if isinstance(shared, dict) else {}).items():
            if not isinstance(reason, str) or len(reason.strip()) < WAIVE_REASON:
                errors.append(f"{where}: shared_ids {nid!r}: a reason of {WAIVE_REASON} characters at least")
        if not isinstance(entry.get("code_index") or [], list):
            errors.append(f"{where}: code_index is a list of paths or {{path, branch}}")
        errors += [f"{where}: {k} is a mapping or a file name" for k in ("stacks", "notify", "alerts", "schedules")
                   if not isinstance(entry.get(k) or {}, (dict, str))]
        from .governor import project_limits
        errors += [f"{where}: {e}" for e in project_limits(entry)[1]]
        if "standards" in entry:
            errors += _standards_errors(where, entry["standards"], registry_file(root), engine)
        if "lifecycle" in entry:
            errors += _lifecycle_errors(where, entry["lifecycle"], root)
        errors += formats.errors(where, entry)
        if "owned" in entry:
            from . import ownedpaths   # here: it imports the guards, which import this module
            errors += ownedpaths.errors(where, entry["owned"])
        errors += _backlog_errors(where, entry)
    f = registry_file(root)
    if f is not None and f.is_file():
        errors += [e for k in graph.repeated_keys(f.read_text(encoding="utf-8"))
                   for e in schema.tolerate(f"{f.name}: the key {k} is {schema.REPEATED}", hint="a note here;")]
    loaded, refused = _load(root)
    for _, why in refused.values():
        errors += why
    from . import hosted
    errors += hosted.chain_errors(loaded, root)
    for p in loaded.values():
        try:
            repos = repos_of(p)
        except RepoError as exc:
            errors.append(str(exc))
            continue
        if p.formats is not None or p.migrations is not None:   # its repos known: their names, then its checkouts
            errors += formats.check_project(f"project {p.name}", {"formats": p.formats, "migrations": p.migrations},
                                            {r.name: r.path for r in repos}, repos[0].name if repos else "")
    from . import inherit
    errors += inherit.entry_gate_errors(root, raw(root))
    return errors + list(view_clashes(holders(root)).values())


def _shared_hosted(name: str, other: str) -> str:
    return (f"project {name}: hosted (backlog:), it shares its root with {other}: a hosted project has a root of its "
            "own (its store would be the other's: brain.hosted)")


def _backlog_errors(where: str, entry: dict) -> list[str]:
    """``backlog:`` (brain.hosted): its keys and its clauses; an unknown clause a note in read mode as an unknown key
    is (a later engine's), which still refuses the project where it is resolved; never with ``stores:``."""
    if "backlog" not in entry:
        return []
    from . import hosted   # here: a guard reads this module on every call
    found = hosted.errors(where, entry["backlog"])
    out = [e for e in found if "unknown clause" not in e and "unknown key" not in e]
    out += [n for e in found if e not in out for n in schema.tolerate(e)]
    if "stores" in entry:
        out.append(f"{where}: stores and backlog: a hosted project's items live in its host's store: give it one of "
                   "them")
    return out


def _software_errors(where: str, entry: dict) -> list[str]:
    """``software:``: a mapping of the software pack's keys (an unknown one a note in read mode), none of them given
    at the top level too."""
    soft = entry.get(SOFTWARE)
    if soft is None:
        return []
    if not isinstance(soft, dict):
        return [f"{where}: software is a mapping of {', '.join(SOFTWARE_KEYS)}"]
    errors = []
    unknown = sorted(set(map(str, soft)) - set(SOFTWARE_KEYS))
    if unknown:
        errors += schema.tolerate(f"{where}: software: unknown key(s) {', '.join(unknown)} (known: "
                                  f"{', '.join(SOFTWARE_KEYS)})")
    both = [k for k in SOFTWARE_KEYS if k in soft and k in entry]
    errors += [f"{where}: {k} is given twice, at the top level and under software: keep one (software: is its place "
               "since the software pack; the top level an alias)" for k in both]
    return errors


def _lifecycle_errors(where: str, value, root: Path | None) -> list[str]:
    """A project's lifecycle: a mapping; its typologies a list of the typology catalog's ids (an unknown id a note in
    read mode, an error in strict mode: a later engine's); its stage one of the catalog's stages, its shape one of its
    shapes, its profile one of :data:`LIFECYCLE_PROFILES`, each unknown value a note, and an error in strict mode only
    under config.json ``projects.lifecycle_strict`` (:func:`option`, off by default: 0.5.1 refused none); an unknown
    key a note in read mode."""
    from . import config, typologies
    where = f"{where}: lifecycle"
    if not isinstance(value, dict):
        return [f"{where} is a mapping of {', '.join(LIFECYCLE_KEYS)}"]
    unknown = sorted(set(map(str, value)) - set(LIFECYCLE_KEYS))
    errors = schema.tolerate(f"{where}: unknown key(s) {', '.join(unknown)} (known: {', '.join(LIFECYCLE_KEYS)})"
                             ) if unknown else []
    cfg = config.load(root)
    found, cat = _lifecycle_values(where, value, cfg)
    errors += found
    typs = value.get("typologies")
    if typs is None:
        return errors
    if not (isinstance(typs, list) and all(isinstance(t, str) and t for t in typs)):
        return errors + [f"{where}: typologies is a list of typology ids (brain typologies)"]
    return errors + typologies.unknown(f"{where}.typologies", typs, cat or typologies.load(cfg))


def _lifecycle_values(where: str, value: dict, cfg) -> tuple[list[str], object]:
    """(the errors, the typology catalog when it was read) of a lifecycle's stage, shape and profile: an unknown value
    a note, an error in strict mode under config.json ``projects.lifecycle_strict`` only (off: a note even in strict
    mode, and a catalog that cannot be read leaves the stage unread, as 0.5.1 read none of them)."""
    from . import typologies
    strict = None if option(cfg.data, LIFECYCLE_STRICT) else False
    errors: list[str] = []
    cat = None
    for key, known in (("stage", None), ("shape", typologies.SHAPES), ("profile", LIFECYCLE_PROFILES)):
        got = value.get(key)
        if got is None:
            continue
        if key == "stage":
            try:
                cat = typologies.load(cfg)
            except typologies.CatalogError:
                if strict is None:
                    raise
                continue
            known = tuple(cat.stages)
        if got not in known:
            errors += schema.tolerate(f"{where}: {key} {got!r} is not one of {', '.join(known)}"
                                      + _standards_hint(key, got, cat), strict)
    return errors, cat


# config.json projects: the registry's optional checks, each off by default (the registry read as 0.5.1 read it)
LIFECYCLE_STRICT = "lifecycle_strict"   # an unknown lifecycle stage, shape or profile an error in strict mode
IDS_STRICT = "ids_strict"               # brain project add: 2 to 40 characters, never another node's alias


def option(data, key: str) -> bool:
    """config.json's ``projects.<key>`` (:data:`LIFECYCLE_STRICT`, :data:`IDS_STRICT`): true only when set to true;
    absent, another value or an unreadable config.json (which loads as no data): off."""
    section = data.get("projects") if isinstance(data, dict) else None
    return isinstance(section, dict) and section.get(key) is True


def _standards_hint(key: str, got, cat) -> str:
    """For a standards stage written as lifecycle.stage (mvp), the lifecycle stage it reads as (build), "" else."""
    mapped = cat.standards_stages.get(got) if key == "stage" and cat is not None and isinstance(got, str) else None
    return f" (a standards stage: write {mapped}, the lifecycle stage {got} reads as)" if mapped else ""


def _standards_errors(where: str, value, registry: Path | None, engine: list) -> list[str]:
    """What a project's standards: breaks (brain.standards.selection_errors), its ids looked up in the engine's
    catalogs (``engine``: filled on the first call, then reused) and the local ones it names; a catalog that cannot
    be read or breaks its schema is an error too. An empty value declares none, as without the key."""
    from . import standards
    if value is None:
        return []
    if not engine:
        try:
            engine += standards.engine_catalogs() or [None]
        except standards.StandardsError as exc:
            return [f"{where}: standards: {exc}"]
    engine = [c for c in engine if c is not None]
    local, errors = standards.local_catalogs(standards.selection(value), registry.parent if registry else None)
    errors = [f"{where}: {e}" for e in errors]
    for cat in local:
        errors += [f"{where}: standards catalog {e}" for e in cat.errors]
    errors += [f"{where}: {e}" for e in standards.duplicates(engine + local)]
    ids = {r.id for c in engine + local for r in c.rows}
    return errors + standards.selection_errors(where, value, ids if not errors else None)


def repo_tokens(root: Path | None = None) -> set[str]:
    """The ``<repo>`` tokens a CodeRef may name (``code:<repo>:<path>``), lowercased
    (wi-brain-audit-unregistered-coderef): every repo of every project the registry loads, cloned on this machine or
    not, by its name and its main checkout's folder; for a project whose ``repos:`` does not read (projects.check says
    it), its name and its declared paths' folders; and the name of each entry the walk skips (a read-only project, a
    tenant mount, a notes home), whose repos the brain never audits. ``root``: as :func:`load` takes it (a project's
    ``registry_dir`` names the registry it came from)."""
    out: set[str] = set()
    for p in load(root).values():
        try:
            rs = repos_of(p)
        except RepoError:
            declared = [e.get("path") if isinstance(e, dict) else e for e in (p.repos if isinstance(p.repos, list)
                                                                                else [])]
            out |= {p.name.lower(), p.root.name.lower()} | {Path(x).name.lower() for x in declared
                                                             if isinstance(x, str) and x}
            continue
        out |= {r.name.lower() for r in rs} | {r.folder.lower() for r in rs if r.folder}
    out |= {str(name).lower() for name, entry in raw(root).items() if _repo_only(entry)}
    return out


def _repo_only(entry) -> bool:
    """An entry the walk skips whose name is still a repo a CodeRef may name: a read-only project, a tenant mount, a
    notes home, a tombstone (an ended project's CodeRefs keep its name)."""
    return is_read_only(entry) or is_mount(entry) or is_knowledge(entry) or is_tombstone(entry)


def code_refs(store: Path) -> list[tuple[str, str]]:
    """(id, status) of each CodeRef node of a store, read from its node files."""
    out: list[tuple[str, str]] = []
    for f in graph.listing(store / "nodes", "*.yaml"):
        if "CodeRef" not in f.read_text(encoding="utf-8", errors="replace"):
            continue
        data = graph.load_yaml_file(f)
        for n in data if isinstance(data, list) else []:
            if isinstance(n, dict) and n.get("type") == "CodeRef" and n.get("id"):
                out.append((str(n["id"]), str(n.get("status", ""))))
    return out


def node_ids(store: Path) -> dict[str, str]:
    """The ids of a store's nodes, generated ones included, each with the name of the file that holds it."""
    out: dict[str, str] = {}
    for f in graph.listing(store / "nodes", "*.yaml"):
        data = graph.load_yaml_file(f)
        for n in data if isinstance(data, list) else []:
            if isinstance(n, dict) and n.get("id"):
                out.setdefault(str(n["id"]), f.name)
    return out


def collisions(projs: list[Project]) -> dict:
    """The ids found in more than one store of these projects (research_graph check sees one store at a time):
    {stores: the number read, collisions: [{id, where: [project:store/nodes/file], waived: reason or ''}], stale:
    [project: id waived but no longer shared]}. A store two entries name (a worktree's registry) is read once. While a
    project is not on this machine, no waiver is called stale: its store may be the one it speaks of."""
    seen: dict[str, list[tuple[str, str]]] = {}
    read: set[str] = set()
    for p in projs:
        for store in p.stores:
            key = _norm(store.resolve())
            if key in read or not (store / "nodes").is_dir():
                continue
            read.add(key)
            rel = store.relative_to(p.root).as_posix() if store.is_relative_to(p.root) else store.as_posix()
            for nid, fname in node_ids(store).items():
                seen.setdefault(nid, []).append((p.name, f"{p.name}:{rel}/nodes/{fname}"))
    shared = {nid: where for nid, where in seen.items() if len(where) > 1}
    out = []
    for nid, where in sorted(shared.items()):
        names = {n for n, _ in where}
        reason = next((f"{p.name}: {p.shared_ids[nid]}" for p in projs if p.name in names and nid in p.shared_ids), "")
        out.append({"id": nid, "where": [w for _, w in where], "waived": reason})
    away = any(p.stores and not p.root.is_dir() for p in projs)
    stale = [] if away else sorted(f"{p.name}: {nid}" for p in projs for nid in p.shared_ids if nid not in shared)
    return {"stores": len(read), "collisions": out, "stale": stale}


# --- where a store's generated views go, and research_graph's options for it ---

def _later(p: Project, store: Path) -> bool:
    """A store the project lists after its first (a store it does not list, given by --store, is not one; nor is its
    first listed again, which check() refuses)."""
    return bool(p.stores) and _norm(store) != _norm(p.stores[0]) and any(_norm(store) == _norm(s)
                                                                         for s in p.stores[1:])


def uses_defaults(p: Project, store: Path) -> bool:
    """Whether research_graph runs on ``store`` with its defaults (notes/ for the views, notes/decisions.md and
    notes/scientific_decisions.md for the logs): a store of a project that owns its root, but one it lists after its
    first."""
    return not p.shares_root_with and not _later(p, store)


def views_dir(p: Project, store: Path) -> Path:
    """The folder of a store's board and roadmap (and its module map): ``notes/`` when research_graph keeps its
    defaults (:func:`uses_defaults`); else the store's parent folder (``ops/graph`` -> ``ops``)."""
    return p.root / "notes" if uses_defaults(p, store) else store.parent


def layout(p: Project, store: Path) -> list[str]:
    """research_graph's options for a store of ``p``, given before its subcommand: none when it keeps its defaults
    (nothing changes for it); else ``--views`` (:func:`views_dir`) and the decision logs it covers: the project's own
    (a project that shares its root), none from a store listed after the first."""
    if uses_defaults(p, store):
        return []
    out = ["--views", _rel(views_dir(p, store), p.root)]
    if _later(p, store):
        return out + ["--no-decisions"]
    return out + [a for d in p.decision_logs for a in ("--decisions", _rel(d, p.root))]


def _rel(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix() if path.is_relative_to(root) else path.as_posix()


def _up(path: Path, root: Path) -> str:
    """``path`` relative to ``root``, ``..`` allowed (an overlay in a sibling repo); absolute on another drive."""
    try:
        return os.path.relpath(path, root).replace(os.sep, "/")
    except ValueError:
        return path.as_posix()


def describe(p: Project) -> dict:
    """A project's entry, resolved, with stable keys: what brain projects prints and the views read."""
    try:
        repos = [r.name for r in repos_of(p)]
    except ValueError as exc:   # RepoError, or a path on another Windows drive than the root's
        repos = [f"error: {exc}"]
    stacks = sorted(map(str, p.stacks)) if isinstance(p.stacks, dict) else ([p.stacks] if p.stacks else [])
    return {"name": p.name, "title": p.title, "root": str(p.root), "found": p.root.is_dir(),
            "stores": [_rel(s, p.root) for s in p.stores],
            "overlays": [_up(o, p.root) for o in p.overlays], "journals": [_rel(j, p.root) for j in p.journals],
            "decisions": [_rel(d, p.root) for d in p.decision_logs],
            "ledgers": {k: _rel(v, p.root) for k, v in p.ledgers.items()},
            "production": [_up(x, p.root) for x in p.production],
            "repos": repos,
            "code_index": [e if isinstance(e, str) else str((e or {}).get("path")) for e in p.code_index],
            "stacks": stacks, "shared_ids": sorted(map(str, p.shared_ids)), "plugin": p.plugin, "access": "write",
            "shares_root_with": p.shares_root_with, "status": projectids.ACTIVE, **_names(p.name, p.registry_dir)}


def _names(name: str, registry_dir: Path | None = None) -> dict:
    """An entry's aliases, label and lineage as declared (brain.projectids), for brain projects: ``lineage`` its
    events as written (a single mapping read as one), ``fate`` the line that says them."""
    entry = raw(registry_dir).get(name)
    return {"aliases": projectids.aliases(entry), "label": projectids.label(entry),
            "lineage": projectids.lineage(entry), "fate": projectids.fate(entry)}


def describe_read_only(r: ReadOnly, root: Path | None = None) -> dict:
    """A read-only project as brain projects prints it: nothing but its name, title, access and names."""
    return {"name": r.name, "title": r.title, "access": "read", "status": projectids.ACTIVE, **_names(r.name, root)}


def describe_tombstones(root: Path | None = None) -> list[dict]:
    """The tombstones as brain projects prints them: name, title, status and names; access ``none`` (never loaded)."""
    out = []
    for name, entry in raw(root).items():
        if is_tombstone(entry):
            title = entry.get("title")
            out.append({"name": str(name), "title": title if isinstance(title, str) else "", "access": "none",
                        "status": projectids.status(entry), **_names(str(name), root)})
    return out

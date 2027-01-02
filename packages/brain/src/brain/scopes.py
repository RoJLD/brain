"""The scope tree as data (wi-brain-scope-tree, spec-brain-scope-tree §3.1, §3.2, §3.13).

One kind of node, one parent each, Global at the root (the brain itself). A node with a root of its own (a project of
the registry) is a **project**; one without is a **container** (a sphere, an organisation, a unit, a folder). Where
each lives:

- a project's place is the ``parent:`` key of its entry in ``projects.yaml``; without it, it sits under Global;
- the containers are declared once in ``scopes.yaml``, beside the registry: ``$BRAIN_SCOPES`` names another file,
  else config.json's ``scopes`` (relative to it), else ``scopes.yaml`` beside config.json::

    v: 1
    scopes:
      pro:     {type: sphere, title: Professional}
      acme:    {type: company, title: ACME SA, parent: pro, classes: {floor: confidential}}
      finance: {type: unit, title: Finance, parent: acme, also_under: [ops]}

  ``type`` (required), ``title``, ``parent`` (default: global) and ``status`` (``active``, the default, or
  ``archived``); ``classes: {floor: <class>}`` (brain classes, brain vault read it); ``vault: {recipients}``
  (brain vault); ``lifecycle`` (spec-brain-product-lifecycle); ``perimeter`` and ``distribution``, the default its
  projects inherit (brain.projects.FACETS, :func:`facets`); ``also_under``: shortcuts shown under other nodes,
  for display only (SCOPE-5: they inherit nothing and count once); ``aliases``: the names it had, resolved by a scope
  reference with a notice (brain.projectids: an id is frozen, a rename changes the title). The settings the inheritance resolver will read
  (:data:`RESERVED`: rules, notify, quiet, capabilities, never, budgets, members, language) are accepted as declared
  and not read yet (wi-brain-scope-inheritance);
- the type catalogue is :data:`TYPES`, renamed or extended per brain by config.json's ``scope_types`` (SCOPE-4):
  ``{id: {en, fr, children}}``; ids are stable, labels are for display, filters use the ids.

With no ``scopes.yaml`` and no ``parent:``, every project sits flat under Global, as before: nothing changes
(:attr:`Tree.present` is False). :func:`check` (``brain check --all`` and a brain's own root) refuses an unknown
parent, a cycle, an id used twice across projects and containers, an unknown type or one its parent's type does not
accept, a class floor under an ancestor's (a guard only tightens) or not a class; it warns past :data:`DEPTH_WARN`
levels under Global; and, through brain.projectids, an alias that is another node's id or alias (ids and aliases are
one namespace, never reused). A project that ended is a tombstone node (kind ``tombstone``, shown archived). ``brain
scopes`` prints the tree; ``--scope <ref>`` on the views selects a node's subtree
(:func:`select`); ``brain sync`` writes the generated view ``notes/scopes_graph.md`` (:func:`write_view`).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

from . import config, graph, projectids, projects, schema

FILE = "scopes.yaml"
ENV = "BRAIN_SCOPES"
GLOBAL = "global"
VIEW = "notes/scopes_graph.md"
DEPTH_WARN = 6
STATUSES = ("active", "archived")
ID = re.compile(r"^[a-z0-9][a-z0-9-]*$")
TYPE_ID = re.compile(r"^[a-z][a-z0-9-]*$")
# a container's keys: its place and its own settings (spec 3.1, 3.5); RESERVED is read by wi-brain-scope-inheritance
NODE_KEYS = {"type", "title", "parent", "status", "classes", "vault", "lifecycle", "also_under", "aliases",
             *projects.FACETS}
RESERVED = {"rules", "notify", "quiet", "capabilities", "never", "budgets", "members", "language"}
TYPE_KEYS = {"en", "fr", "children"}
# The default catalogue (spec 3.2): id -> its labels; config.json scope_types renames or adds (SCOPE-4).
TYPES: dict[str, dict] = {
    "sphere": {"en": "Sphere", "fr": "Sphère"},
    "company": {"en": "Company", "fr": "Entreprise"},
    "institution": {"en": "Institution", "fr": "Institution"},
    "government": {"en": "Government", "fr": "Administration"},
    "association": {"en": "Association", "fr": "Association"},
    "unit": {"en": "Unit", "fr": "Service"},
    "office": {"en": "Office", "fr": "Bureau"},
    "team": {"en": "Team", "fr": "Équipe"},
    "folder": {"en": "Folder", "fr": "Dossier"},
    "project": {"en": "Project", "fr": "Projet"},
    "tenant": {"en": "Tenant", "fr": "Locataire"},
}
LANGS = ("en", "fr")
# The default spheres of a person (SCOPE-1, spec 3.3): what ``brain init --examples`` writes in scopes.yaml for an
# identity.kind person, none for a team (a team has no personal sphere); the ids stay, the titles change by an edit.
DEFAULT_SPHERES: dict[str, str] = {"pro": "Professional", "personal": "Personal", "academic": "Academic"}
KINDS = ("container", "project", "read", "mount", "knowledge", "tombstone")   # read: a read-only project; mount: a
# tenant (another brain); knowledge: the owner's notes home (kind: knowledge, brain.knowledge), never loaded as a
# project; tombstone: a project that ended (status merged, split, became-process, archived: brain.projectids)


class ScopeError(ValueError):
    """A reference that names no node (brain exits 2)."""


@dataclass
class Node:
    id: str
    type: str
    kind: str                       # container, project, read (a read-only project) or mount (a tenant)
    parent: str = GLOBAL
    title: str = ""
    status: str = "active"
    data: dict = field(default_factory=dict)   # the node's mapping as declared (a container's, or the registry entry)

    @property
    def is_project(self) -> bool:
        return self.kind != "container"


@dataclass
class Tree:
    nodes: dict[str, Node] = field(default_factory=dict)   # every node but Global, in declaration order
    types: dict[str, dict] = field(default_factory=dict)
    file: Path | None = None
    problems: list[str] = field(default_factory=list)      # what made the file unreadable (check() reports it)
    aliases: dict[str, str] = field(default_factory=dict)  # alias -> the node id it resolves to (brain.projectids)

    @property
    def present(self) -> bool:
        """A tree is declared: a scopes.yaml, a parent: or a project's own classes: in the registry. Without one,
        every project is flat."""
        return self.file is not None or any(n.parent != GLOBAL or "classes" in n.data for n in self.nodes.values())

    def chain(self, nid: str) -> list[str]:
        """The ancestors of ``nid``, nearest first, up to (not including) Global; a cycle or an unknown parent ends
        it (check() reports both)."""
        out: list[str] = []
        node = self.nodes.get(nid)
        while node is not None and node.parent != GLOBAL and node.parent not in out and node.parent != nid:
            out.append(node.parent)
            node = self.nodes.get(node.parent)
        return out

    def canonical(self, ref: str) -> str:
        """The node id ``ref`` names: itself, or the id its alias resolves to (brain.projectids); silent, for a
        reference a file holds (a store's project:), never a typed one."""
        return ref if ref in self.nodes else self.aliases.get(ref, ref)

    def depth(self, nid: str) -> int:
        return 0 if nid == GLOBAL else len(self.chain(nid)) + 1

    def children(self, nid: str, archived: bool = True) -> list[str]:
        """The direct children of ``nid`` (Global's: every node whose parent is global or unknown), containers
        first, in declaration order."""
        def under(n: Node) -> bool:
            if nid == GLOBAL:
                return n.parent == GLOBAL or n.parent not in self.nodes or self._cyclic(n.id)
            return n.parent == nid and not self._cyclic(n.id)
        kids = [n for n in self.nodes.values() if under(n) and (archived or n.status != "archived")]
        return [n.id for n in sorted(kids, key=lambda n: n.is_project)]

    def _cyclic(self, nid: str) -> bool:
        seen = {nid}
        node = self.nodes.get(nid)
        while node is not None and node.parent != GLOBAL:
            if node.parent in seen:
                return True
            seen.add(node.parent)
            node = self.nodes.get(node.parent)
        return False

    def subtree(self, nid: str, archived: bool = True) -> list[str]:
        """``nid`` and every node under it, depth first (Global itself is not a node)."""
        out = [] if nid == GLOBAL else [nid]
        for kid in self.children(nid, archived):
            out += self.subtree(kid, archived)
        return out

    def path(self, nid: str) -> str:
        """The node's path of ids from Global (``pro/acme/finance``): for display; commands keep the id."""
        return GLOBAL if nid == GLOBAL else "/".join([*reversed(self.chain(nid)), nid])

    def label(self, type_id: str, lang: str = "en") -> str:
        t = self.types.get(type_id) or {}
        return str(t.get(lang) or t.get("en") or type_id)

    def projects_under(self, nid: str, archived: bool = True) -> list[str]:
        """The projects in the subtree of ``nid`` (itself when it is one), depth first; shortcuts are not followed;
        ``archived`` False leaves the archived subtrees out."""
        return [x for x in self.subtree(nid, archived) if self.nodes[x].is_project]


def scopes_file(cfg: config.Config) -> Path | None:
    """$BRAIN_SCOPES, else config.json's scopes, else scopes.yaml beside config.json; None when there is none."""
    env = os.environ.get(ENV)
    if env:
        f = Path(env).expanduser()
    elif isinstance(cfg.data.get("scopes"), str) and cfg.data["scopes"]:
        f = cfg.root / cfg.data["scopes"]
    else:
        f = cfg.root / FILE
    return f if f.is_file() else None


def raw(cfg: config.Config) -> tuple[dict, Path | None, list[str]]:
    """(scopes.yaml as declared, its file, why it cannot be read); ({}, None, []) without one."""
    f = scopes_file(cfg)
    if not f:
        return {}, None, []
    try:
        data = graph.load_yaml_file(f)
    except Exception as exc:  # noqa: BLE001 - a broken file is reported, never raised: another command still runs
        return {}, f, [f"{f.name}: not readable YAML ({exc})"]
    data = {} if data is None else data
    if not isinstance(data, dict):
        return {}, f, [f"{f.name}: a mapping with v and scopes, got {type(data).__name__}"]
    return data, f, []


def nodes_of(cfg: config.Config) -> dict[str, dict]:
    """{container id: its mapping} from scopes.yaml, {} without one (brain classes and brain vault read it)."""
    data, _, _ = raw(cfg)
    nodes = data.get("scopes")
    return {str(k): (v if isinstance(v, dict) else {}) for k, v in nodes.items()} if isinstance(nodes, dict) else {}


def types_of(cfg: config.Config) -> dict[str, dict]:
    """The type catalogue: :data:`TYPES`, each entry of config.json scope_types merged over it (a rename keeps the
    id), new ids added."""
    out = {k: dict(v) for k, v in TYPES.items()}
    given = cfg.data.get("scope_types")
    for tid, spec in (given.items() if isinstance(given, dict) else []):
        if isinstance(spec, dict):
            out[str(tid)] = {**out.get(str(tid), {}), **spec}
    return out


def load(root: Path | None = None, cfg: config.Config | None = None) -> Tree:
    """The tree: the registry's entries as projects (a tenant mount and a read-only project are nodes too: they
    have a place, never a store the brain reads), then scopes.yaml's containers. Loading never fails."""
    cfg = cfg or config.load(root)
    data, f, problems = raw(cfg)
    tree = Tree(types=types_of(cfg), file=f, problems=problems)
    tree.nodes.update(_registry_nodes(root if root is not None else cfg.root))
    declared = data.get("scopes")
    for nid, spec in (declared.items() if isinstance(declared, dict) else []):
        nid = str(nid)
        if nid not in tree.nodes and nid != GLOBAL:   # an id used twice: check() reports it, the project keeps it
            tree.nodes[nid] = _container(nid, spec if isinstance(spec, dict) else {})
    tree.aliases = projectids.alias_map(*_by_kind(tree))
    tree.aliases.pop(GLOBAL, None)
    return tree


def _text(value, default: str = "") -> str:
    """A non-empty string as declared, else ``default`` (check() reports a value of another shape)."""
    return value if isinstance(value, str) and value else default


def _registry_nodes(root: Path) -> dict[str, Node]:
    """The registry's entries as nodes: a project, a read-only project (read), a tenant mount (mount), a notes home
    (knowledge)."""
    try:
        reg = projects.raw(root)
    except Exception:  # noqa: BLE001 - a registry that cannot be read is projects.check's to report, never raised here
        reg = {}
    out = {}
    for name, entry in reg.items():
        if (entry is not None and not isinstance(entry, dict)) or str(name) == GLOBAL:
            continue   # global is the root, never a node: check() refuses a project of that name
        entry = entry or {}
        kind = ("mount" if projects.is_mount(entry) else "tombstone" if projects.is_tombstone(entry)
                else "read" if projects.is_read_only(entry) else "knowledge" if projects.is_knowledge(entry)
                else "project")
        out[str(name)] = Node(str(name), "tenant" if kind == "mount" else "project", kind,
                              _text(entry.get("parent"), GLOBAL), _text(entry.get("title")),
                              "archived" if kind == "tombstone" else "active", data=entry)
    return out


def _container(nid: str, spec: dict) -> Node:
    status = spec.get("status")
    return Node(nid, _text(spec.get("type")), "container", _text(spec.get("parent"), GLOBAL), _text(spec.get("title")),
                status if status in STATUSES else "active", spec)


# --- the check (brain check --all, a brain's own root) ---

def check(root: Path | None = None, cfg: config.Config | None = None) -> tuple[list[str], list[str]]:
    """(errors, warnings) of the scope tree; ([], []) for a brain without one (flat under Global)."""
    cfg = cfg or config.load(root)
    tree = load(root, cfg)
    errors = list(tree.problems)
    warnings: list[str] = []
    errors += _types_errors(cfg, tree)
    data, f, _ = raw(cfg)
    named = os.environ.get(ENV) or cfg.data.get("scopes")
    if f is None and isinstance(named, str) and named:   # read as no tree: every floor it declares is lost
        by = ENV if os.environ.get(ENV) else config.FILE
        errors.append(f"the scope tree {named!r}, named by {by}, is no file here")
    if f is not None and not tree.problems:
        errors += _file_errors(data, f, tree)
        errors += [e for k in graph.repeated_keys(f.read_text(encoding="utf-8"))
                   for e in schema.tolerate(f"{f.name}: the key {k} is {schema.REPEATED}", hint="a note here;")]
    try:
        named_global = GLOBAL in projects.raw(root if root is not None else cfg.root)
    except Exception:  # noqa: BLE001 - as in _registry_nodes: projects.check reports a registry it cannot read
        named_global = False
    if named_global:
        errors.append(f"project {GLOBAL}: global is the root of the scope tree, the brain itself: rename the project")
    for n in tree.nodes.values():
        errors += _place_errors(tree, n)
        warnings += _place_warnings(tree, n)
    errors += _floor_errors(tree)
    errors += _typology_errors(tree, cfg)
    ids_errors, ids_warnings = projectids.check(*_by_kind(tree))
    return errors + ids_errors, warnings + ids_warnings


def _by_kind(tree: Tree) -> tuple[dict, dict]:
    """({registry entry: its mapping}, {container: its mapping}) of the tree's nodes, for brain.projectids: every
    alias unique across the ids and the other aliases, an id not kebab-case warned."""
    return ({n: x.data for n, x in tree.nodes.items() if x.kind != "container"},
            {n: x.data for n, x in tree.nodes.items() if x.kind == "container"})


def _typology_errors(tree: Tree, cfg: config.Config) -> list[str]:
    """A container's ``lifecycle.typologies`` (spec-brain-product-lifecycle LC-1), read against the typology catalog
    (brain.typologies): an id it does not know is a note in read mode, an error in strict mode (CI); the rest of the
    key waits on wi-brain-lifecycle-stage."""
    from . import typologies
    cat = None
    errors = []
    for n in tree.nodes.values():
        lc = n.data.get("lifecycle") if n.kind == "container" else None
        typs = lc.get("typologies") if isinstance(lc, dict) else None
        if typs is None:
            continue
        if not (isinstance(typs, list) and all(isinstance(t, str) for t in typs)):
            errors.append(f"{_where(n)}: lifecycle.typologies is a list of typology ids (brain typologies)")
            continue
        cat = cat or typologies.load(cfg)
        errors += typologies.unknown(f"{_where(n)}: lifecycle.typologies", typs, cat)
    return errors


def _where(n: Node) -> str:
    return f"scope {n.id}" if n.kind == "container" else f"project {n.id}"


def _place_errors(tree: Tree, n: Node) -> list[str]:
    """A node's parent: a node id that exists, no loop, a type its parent's type accepts."""
    where = _where(n)
    errors = []
    if n.kind != "container" and "parent" in n.data and not _text(n.data["parent"]):
        errors.append(f"{where}: parent is a node id (a container of {FILE} or a project), or global")
    if n.parent == GLOBAL:
        return errors
    if n.parent not in tree.nodes:
        alias = (f": it is an alias of {tree.aliases[n.parent]}, and parent: names an id"
                 if n.parent in tree.aliases else "")
        return errors + [f"{where}: its parent {n.parent!r} is no node (a container of {FILE}, a project, or "
                         f"global){alias}"]
    if tree._cyclic(n.id):
        return errors + [f"{where}: its parents loop back to it ({' -> '.join([n.id, *tree.chain(n.id), n.id])})"]
    return errors + _accepts(tree, n, where)


def _place_warnings(tree: Tree, n: Node) -> list[str]:
    out = []
    depth = tree.depth(n.id)
    if depth > DEPTH_WARN and not tree._cyclic(n.id):
        out.append(f"{_where(n)} is {depth} levels under global (more than {DEPTH_WARN}): each level that carries "
                   "rules costs every session of its subtree")
    if n.status == "active" and n.parent in tree.nodes and tree.nodes[n.parent].status == "archived":
        out.append(f"{_where(n)} is active under the archived {n.parent}")
    return out


def _types_errors(cfg: config.Config, tree: Tree) -> list[str]:
    given = cfg.data.get("scope_types")
    if given is None:
        return []
    if not isinstance(given, dict):
        return [f"{config.FILE}: scope_types is a mapping of type id -> {{en, fr, children}}"]
    errors = []
    for tid, spec in given.items():
        where = f"{config.FILE}: scope_types {tid}"
        if not TYPE_ID.match(str(tid)):
            errors.append(f"{where}: a type id is lowercase letters, digits and '-', starting with a letter")
        errors += _type_errors(where, spec, tree) if isinstance(spec, dict) else [
            f"{where}: a mapping of {', '.join(sorted(TYPE_KEYS))}"]
    return errors


def _type_errors(where: str, spec: dict, tree: Tree) -> list[str]:
    errors = [f"{where}: {lang} is a label" for lang in LANGS if lang in spec and not _text(spec[lang]).strip()]
    kids = spec.get("children")
    if kids is not None and not (isinstance(kids, list) and all(isinstance(k, str) for k in kids)):
        errors.append(f"{where}: children is a list of type ids")
    else:
        errors += [f"{where}: children names the unknown type {k!r}" for k in kids or [] if k not in tree.types]
    unknown = sorted(set(map(str, spec)) - TYPE_KEYS)
    if unknown:
        errors += schema.tolerate(f"{where}: unknown key(s) {', '.join(unknown)} (known: "
                                  f"{', '.join(sorted(TYPE_KEYS))})")
    return errors


def _file_errors(data: dict, f: Path, tree: Tree) -> list[str]:
    errors = _version_errors(data, f)
    declared = data.get("scopes")
    if declared is None:
        return errors
    if not isinstance(declared, dict):
        return errors + [f"{f.name}: scopes is a mapping of id -> {{type, title, parent, status, ...}}"]
    for nid, spec in declared.items():
        errors += _container_errors(str(nid), spec, tree)
    return errors


def _version_errors(data: dict, f: Path) -> list[str]:
    v = data.get("v")
    if v is not None and (isinstance(v, bool) or not isinstance(v, int)):
        errors = [f"{f.name}: v is a whole number"]
    else:
        errors = [e for e in [schema.newer(f.name, v, 1)] if e]
    unknown = sorted(set(map(str, data)) - {"v", "scopes"})
    if unknown:
        errors += schema.tolerate(f"{f.name}: unknown key(s) {', '.join(unknown)} (known: v, scopes)")
    return errors


def _container_errors(nid: str, spec, tree: Tree) -> list[str]:
    where = f"scope {nid}"
    if nid == GLOBAL:
        return [f"{where}: global is the root, the brain itself: it is never declared"]
    errors = [] if ID.match(nid) else [f"{where}: an id is lowercase letters, digits and '-' (kebab-case)"]
    node = tree.nodes.get(nid)
    if node is not None and node.kind != "container":
        return errors + [f"{where}: {nid} is a project of the registry too: an id is unique across projects and "
                         "containers (a project is never declared in scopes.yaml; give it parent: in projects.yaml)"]
    if not isinstance(spec, dict):
        return errors + [f"{where}: a mapping with type, title, parent, status"]
    unknown = sorted(set(map(str, spec)) - NODE_KEYS - RESERVED)
    if unknown:
        errors += schema.tolerate(f"{where}: unknown key(s) {', '.join(unknown)} (known: "
                                  f"{', '.join(sorted(NODE_KEYS | RESERVED))})")
    errors += _container_type(where, spec.get("type"), tree)
    errors += [f"{where}: {key} is a string" for key in ("title", "parent") if key in spec and not _text(spec[key])]
    if "status" in spec and spec["status"] not in STATUSES:
        errors.append(f"{where}: status is active or archived, not {spec['status']!r}")
    return errors + projects.facet_errors(where, spec) + _also_errors(where, nid, spec, tree)


def _container_type(where: str, t, tree: Tree) -> list[str]:
    if not _text(t):
        return [f"{where}: a container declares its type (brain scopes --types lists them)"]
    if t not in tree.types:
        return [f"{where}: unknown type {t!r} (known: {', '.join(tree.types)}; config.json scope_types adds one)"]
    if t == "tenant":
        return [f"{where}: a tenant is another brain, mounted by a tenant: entry of projects.yaml, never a container"]
    return []


def _also_errors(where: str, nid: str, spec: dict, tree: Tree) -> list[str]:
    """also_under: shortcuts to other nodes, for display only (SCOPE-5)."""
    also = spec.get("also_under")
    if also is None:
        return []
    if not (isinstance(also, list) and all(isinstance(a, str) for a in also)):
        return [f"{where}: also_under is a list of node ids (shortcuts, for display only)"]
    errors = []
    for a in also:
        if a in (nid, _text(spec.get("parent"), GLOBAL)):
            errors.append(f"{where}: also_under {a!r} is the node itself or its parent")
        elif a != GLOBAL and a not in tree.nodes:
            errors.append(f"{where}: also_under names {a!r}, no node")
    return errors


def _accepts(tree: Tree, n: Node, where: str) -> list[str]:
    """The parent's type accepts ``n``'s type when the catalogue constrains its children."""
    parent = tree.nodes[n.parent]
    kids = (tree.types.get(parent.type) or {}).get("children")
    if isinstance(kids, list) and n.type and n.type in tree.types and n.type not in kids:
        return [f"{where}: a {n.type} under {parent.id}, whose type {parent.type} accepts {', '.join(kids) or 'none'} "
                "(config.json scope_types children)"]
    return []


def floors(tree: Tree, nid: str) -> list[tuple[str, str]]:
    """(node, class) of every class floor along ``nid``'s chain, ``nid`` first then up."""
    out = []
    for x in [nid, *tree.chain(nid)]:
        node = tree.nodes.get(x)
        classes = node.data.get("classes") if node is not None else None
        if isinstance(classes, dict) and "floor" in classes:
            out.append((x, classes["floor"]))
    return out


def floor(tree: Tree, nid: str) -> tuple[str, str]:
    """(the strictest class floor along ``nid``'s chain, itself included, and the node that sets it), ('', '')."""
    from .classes import CLASSES, RANK
    best, where = "", ""
    for x, cls in floors(tree, nid):
        if cls in CLASSES and (not best or RANK[cls] > RANK[best]):
            best, where = cls, x
    return best, where


# The kinds of node that carry the facets (brain.projects.FACETS): a project, a read-only one and a container; a
# tenant mount, a notes home and a tombstone (an ended project serves no perimeter) hold none, as brain check says.
FACET_KINDS = ("project", "read", "container")


def facet(tree: Tree, nid: str, key: str) -> tuple[str | None, str | None]:
    """(the value of the facet ``key`` (brain.projects.FACETS: perimeter, distribution) that ``nid`` carries, the node
    that sets it): its own, else the nearest along its chain, a container's default or a parent project's own value;
    (None, None) when none declares one, and for a node of a kind that holds none (:data:`FACET_KINDS`), whose own
    value is passed over along a chain too. A value this engine does not know is kept as written (a later engine's);
    one that is not a word (brain check refuses it) is passed over."""
    node = tree.nodes.get(nid)
    if node is None or node.kind not in FACET_KINDS:
        return None, None
    for x in [nid, *tree.chain(nid)]:
        node = tree.nodes.get(x)
        value = node.data.get(key) if node is not None and node.kind in FACET_KINDS else None
        if isinstance(value, str) and value.strip():
            return value, x
    return None, None


def facets(tree: Tree, nid: str) -> dict:
    """A node's facets with stable keys, as brain projects --json and brain scopes --json print them: for each of
    brain.projects.FACETS, ``<key>`` its own value as declared (None without one), ``<key>_effective`` and
    ``<key>_from`` the value it carries and the node that sets it (:func:`facet`; None without one)."""
    node = tree.nodes.get(nid)
    out: dict = {}
    for key in projects.FACETS:
        own = node.data.get(key) if node is not None and node.kind in FACET_KINDS else None
        value, source = facet(tree, nid, key)
        out[key] = own if isinstance(own, str) and own.strip() else None
        out[f"{key}_effective"] = value
        out[f"{key}_from"] = source
    return out


def _stray_floors(data: dict) -> list[str]:
    """The keys of a node, other than ``classes``, that hold a class floor: one indented under ``rules`` or ``vault``,
    say, which nothing reads."""
    from .classes import CLASSES

    def floor_in(value) -> bool:
        seen, todo = set(), [value]
        while todo:
            x = todo.pop()
            if not isinstance(x, (dict, list)) or id(x) in seen:   # an alias may hold itself
                continue
            seen.add(id(x))
            if isinstance(x, dict):
                inner = x.get("classes")
                if isinstance(x.get("floor"), str) and x["floor"] in CLASSES:
                    return True
                if isinstance(inner, dict) and "floor" in inner:   # a mistyped class too
                    return True
            todo += x.values() if isinstance(x, dict) else x
        return False
    return [str(k) for k, x in data.items() if k != "classes" and floor_in(x)]


def _floor_errors(tree: Tree) -> list[str]:
    from .classes import CLASSES, RANK
    errors = []
    for n in tree.nodes.values():   # a container's floor (scopes.yaml), or a project's own (projects.yaml, DENY-1)
        errors += [e for key in _stray_floors(n.data) for e in schema.tolerate(
            f"{_where(n)}: a class floor under {key}: is not read (it goes beside it: classes: {{floor: <class>}})",
            hint="a note here;")]
        cls = n.data.get("classes")
        if cls is None:
            if "classes" in n.data:
                errors += schema.tolerate(f"{_where(n)}: classes: is empty, it sets no floor (classes is {{floor: "
                                          "<class>}, or no key at all)", hint="a note here;")
            continue
        if not isinstance(cls, dict) or set(map(str, cls)) - {"floor"}:
            errors.append(f"{_where(n)}: classes is {{floor: <class>}}")
            continue
        mine = cls.get("floor")
        if mine not in CLASSES:
            errors.append(f"{_where(n)}: classes.floor is one of {', '.join(CLASSES)}, not {mine!r}")
            continue
        above = [(x, c) for x, c in floors(tree, n.id)[1:] if c in CLASSES and RANK[c] > RANK[mine]]
        if above:
            x, c = above[0]
            errors.append(f"{_where(n)}: its class floor {mine} is under {c}, the floor {x} sets above it: a guard "
                          "only tightens going down (remove it, or raise it)")
    return errors


# --- a reference resolved, the projects it selects ---

def resolve(tree: Tree, ref: str, here: str = "") -> str:
    """The node id ``ref`` names: an id, a path of ids (``pro/acme``), ``global`` (or ``/``), ``.`` (``here``, the
    project of the folder) or ``..`` (its parent). ScopeError when it names none."""
    ref = (ref or "").strip()
    if ref in (GLOBAL, "/", ""):
        return GLOBAL
    if ref in (".", ".."):
        if not here or here not in tree.nodes:
            raise ScopeError(f"--scope {ref}: no registered project here (run it from a project's checkout, or name "
                             "a node)")
        node = here if ref == "." else tree.nodes[here].parent
        if node != GLOBAL and (node not in tree.nodes or tree._cyclic(node)):
            raise ScopeError(f"--scope {ref}: the parent of {here}, {node!r}, is no node of the tree (brain check "
                             "--all says why)")
        return node
    if "/" in ref:
        return _by_path(tree, ref)
    ref = _alias(tree, ref)
    if ref not in tree.nodes:
        raise ScopeError(f"--scope {ref}: no node of that id (brain scopes shows the tree; known: "
                         f"{known(tree, sorted(tree.nodes))})")
    return ref


def _by_path(tree: Tree, ref: str) -> str:
    """The node a path of ids names, each a child of the one before (``global/`` first or not)."""
    parts = [p for p in ref.strip("/").split("/") if p]
    node = GLOBAL
    for part in parts[1:] if parts and parts[0] == GLOBAL else parts:
        part = _alias(tree, part)
        if part not in tree.children(node):
            raise ScopeError(f"--scope {ref}: {part!r} is not a child of {node} (brain scopes shows the tree)")
        node = part
    return node


def _alias(tree: Tree, ref: str) -> str:
    """The id an alias names (brain.projectids), with a notice on stderr; any other reference as given."""
    if ref in tree.nodes or ref not in tree.aliases:
        return ref
    nid = tree.aliases[ref]
    import sys
    print(projectids.notice(ref, nid, "--scope"), file=sys.stderr)
    return nid


def select(ref: str, root: Path | None = None, here: str = "") -> tuple[str, list[str]]:
    """(the node ``ref`` names, the registered projects of its subtree that the brain loads, depth first): what
    ``--scope`` hands a view. A read-only project and a tenant mount are left out (no command reads into them)."""
    tree = load(root)
    nid = resolve(tree, ref, here)
    loaded = projects.load(root)
    if nid == GLOBAL:
        return nid, list(loaded)
    return nid, [x for x in tree.projects_under(nid) if x in loaded]


# --- the views: brain scopes, notes/scopes_graph.md ---

def describe(tree: Tree, lang: str = "en", archived: bool = False, top: str = GLOBAL) -> dict:
    """The tree with stable keys, from ``top``: what brain scopes --json prints. Each node carries its class floor
    (wi-brain-scopes-json-floor): ``floor``, its own ``classes.floor`` as declared (None without one), and
    ``floor_effective`` / ``floor_from``, the strictest class floor along its chain, itself included, and the node
    that sets it (what brain classes resolves; None without one); ``classes`` lists the classes weakest first. Each
    node carries its facets too (:func:`facets`: perimeter, perimeter_effective, perimeter_from, distribution,
    distribution_effective, distribution_from)."""
    from .classes import CLASSES

    def one(nid: str) -> dict:
        n = tree.nodes[nid]
        own = n.data.get("classes")
        effective, source = floor(tree, nid)
        return {"id": nid, "kind": n.kind, "type": n.type, "label": tree.label(n.type, lang), "title": n.title,
                "parent": n.parent, "path": tree.path(nid), "depth": tree.depth(nid), "status": n.status,
                "children": tree.children(nid, archived),
                "projects": len([x for x in tree.projects_under(nid, archived) if x != nid]),
                "also_under": list(n.data.get("also_under") or []) if n.kind == "container" else [],
                "floor": _own_floor(own), "floor_effective": effective or None, "floor_from": source or None,
                **facets(tree, nid)}
    ids = tree.subtree(top, archived)
    return {"present": tree.present, "file": str(tree.file) if tree.file else None, "classes": list(CLASSES),
            "global": {"children": tree.children(GLOBAL, archived),
                       "projects": len(tree.projects_under(GLOBAL, archived))},
            "nodes": [one(x) for x in ids],
            "types": {k: {lang_: v.get(lang_, "") for lang_ in LANGS} for k, v in tree.types.items()}}


def _own_floor(classes) -> str | None:
    """A node's own ``classes.floor`` as declared, as text (None without one). A value that is no class (which brain
    check refuses) is given as written: floor_effective ignores it, so a reader that fails closed ranks a floor it does
    not know above every class."""
    if not isinstance(classes, dict) or classes.get("floor") is None:
        return None
    return str(classes["floor"])


def render(tree: Tree, lang: str = "en", archived: bool = False, depth: int | None = None,
           top: str = GLOBAL) -> list[str]:
    """The tree in text from ``top`` (Global by default): each node's id, title, type label and the projects under
    it, ``depth`` levels down; a shortcut (also_under) is shown with an arrow, for display only."""
    if top == GLOBAL:
        count = len(tree.projects_under(GLOBAL, archived))
        out = [f"Global ({count} project{'s' if count != 1 else ''})"]
    else:
        out = [f"{tree.path(top)}: " + _line(tree, top, lang, False, archived)]
    shortcuts: dict[str, list[str]] = {}
    for n in tree.nodes.values():
        for a in (n.data.get("also_under") or []) if n.kind == "container" else []:
            if isinstance(a, str):
                shortcuts.setdefault(a, []).append(n.id)

    def walk(nid: str, prefix: str, level: int) -> None:
        kids = tree.children(nid, archived)
        links = [x for x in shortcuts.get(nid, []) if x in tree.nodes]
        rows = [(k, False) for k in kids] + [(x, True) for x in links]
        for i, (kid, link) in enumerate(rows):
            last = i == len(rows) - 1
            out.append(prefix + ("└─ " if last else "├─ ") + _line(tree, kid, lang, link, archived))
            if not link and (depth is None or level < depth):
                walk(kid, prefix + ("   " if last else "│  "), level + 1)

    if depth is None or depth > 0:
        walk(top, "", 1)
    if not tree.present:
        out.append(f"(no scope tree: every project sits under Global; {FILE} declares the containers, parent: in "
                   "projects.yaml places a project)")
    return out


def _line(tree: Tree, nid: str, lang: str, link: bool, archived: bool = True) -> str:
    n = tree.nodes[nid]
    bits = [nid]
    if n.kind == "container" and n.title and n.title != nid:
        bits.append(f"« {n.title} »")
    what = tree.label(n.type, lang) if n.type else "?"
    what += {"read": ", read only", "mount": ", mount", "knowledge": ", notes home"}.get(n.kind, "")
    if n.kind == "tombstone":
        went = projectids.fate(n.data)
        what += f", ended: {projectids.status(n.data)}" + (f", {went}" if went else "")
    bits.append(f"({what})")
    under = len([x for x in tree.projects_under(nid, archived) if x != nid])
    if under:
        bits.append(f"{under} project{'s' if under != 1 else ''}")
    if n.status == "archived":
        bits.append("archived")
    if link:
        bits = ["↪", nid, f"(shortcut; its place is {tree.path(nid)})"]
    return " ".join(bits)


def view_text(tree: Tree, lang: str = "en") -> str:
    """notes/scopes_graph.md: the tree and the types in use, generated by brain sync, never edited by hand."""
    used = sorted({n.type for n in tree.nodes.values() if n.type})
    lines = ["# Scope tree", "",
             f"Generated by `brain sync` from `{tree.file.name if tree.file else FILE}` and the registry's `parent:` "
             "keys; do not edit. `brain scopes` prints it, `--scope <id>` selects a subtree.",
             "", "```text", *render(tree, lang, archived=True), "```", "",
             "| Type | Label (en) | Label (fr) | Nodes |", "|---|---|---|---|"]
    for t in used:
        spec = tree.types.get(t) or {}
        lines.append(f"| `{t}` | {spec.get('en', '')} | {spec.get('fr', '')} | "
                     f"{sum(1 for n in tree.nodes.values() if n.type == t)} |")
    return "\n".join(lines) + "\n"


def view_file(cfg: config.Config) -> Path:
    return cfg.root / VIEW


def default_spheres_text(spheres=None) -> str:
    """scopes.yaml with the default spheres of a person (SCOPE-1), as ``brain init --examples`` writes it: those of
    ``spheres`` (ids of :data:`DEFAULT_SPHERES`), all of them by default."""
    keep = [s for s in DEFAULT_SPHERES if spheres is None or s in spheres]
    lines = ["# The scope tree's containers (brain scopes): the default spheres of a person (brain init --examples).",
             "# A project goes under one by its parent: in projects.yaml (brain project add NAME --parent pro ...);",
             "# rename a title here, never an id; brain check --all checks the tree.", "v: 1", "scopes:"]
    width = max((len(s) for s in keep), default=0) + 1
    lines += [f"  {sid + ':':<{width}} {{type: sphere, title: {DEFAULT_SPHERES[sid]}}}" for sid in keep]
    return "\n".join(lines) + "\n"


def view_applies(root: Path, cfg: config.Config | None = None) -> bool:
    """brain sync keeps notes/scopes_graph.md at a brain's own root (its config.json's folder), once a tree is
    declared: a brain without one gets no view."""
    cfg = cfg or config.here(root)
    if cfg.file is None or os.path.normcase(str(cfg.root.resolve())) != os.path.normcase(str(Path(root).resolve())):
        return False
    return load(root, cfg).present


def write_view(root: Path, cfg: config.Config | None = None) -> bool:
    """Write notes/scopes_graph.md; True when it changed."""
    cfg = cfg or config.here(root)
    f = view_file(cfg)
    text = view_text(load(root, cfg))
    if f.is_file() and f.read_text(encoding="utf-8").replace("\r\n", "\n") == text:
        return False
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8", newline="\n")
    return True


def view_stale(root: Path, cfg: config.Config | None = None) -> bool:
    cfg = cfg or config.here(root)
    f = view_file(cfg)
    return not f.is_file() or f.read_text(encoding="utf-8").replace("\r\n", "\n") != view_text(load(root, cfg))


# --- public.deny.repos generated from the tree (wi-brain-deny-from-tree) ---

# --- the personal sphere (FE-3): what brain serve, brain graphs --all and brain graph export leave out ----------------

PERSONAL_SPHERE = "personal"   # the sphere of a person's own life (DEFAULT_SPHERES)
CONFIDENTIAL = "confidential"  # a class floor this strict or stricter counts like the personal sphere


def personal(tree: Tree, name: str) -> bool:
    """Whether project ``name`` belongs to the personal sphere: under the tree's sphere ``personal``, or with a class
    floor (its own or inherited) of confidential or stricter. The one rule of every read that crosses projects or
    leaves the owner's terminal. A doubt is taken for a yes (fail closed): a floor that is no class (mistyped, or a
    later engine's), or a place that is unknown, the chain ending at a node nothing declares (scopes.yaml missing or
    not read, a parent mistyped) or turning in a cycle."""
    return PERSONAL_SPHERE in (name, *tree.chain(name)) or withheld(tree, name)


def unplaced(tree: Tree, name: str) -> bool:
    """Whether the place of ``name`` is unknown: its chain ends at a node nothing declares or turns in a cycle."""
    chain = tree.chain(name)
    top = tree.nodes.get(chain[-1]) if chain else None
    return bool(chain) and (top is None or top.parent != GLOBAL)


def in_personal(tree: Tree, name: str) -> bool:
    """Whether ``name`` is under the declared sphere ``personal`` for certain, for a read that this grants:
    :func:`personal` answers yes to a doubt, and to a confidential floor in any sphere, because it hides."""
    return PERSONAL_SPHERE in tree.chain(name) and not tree.problems and not unplaced(tree, name)


def withheld(tree: Tree, name: str) -> bool:
    """Whether what ``name`` holds never leaves the brain in clear: a class floor of confidential or stricter anywhere
    along its chain, a floor that is no class, a place that is unknown. A declaration of another shape is passed over
    when the tree is read: a caller that writes asks :func:`check` first."""
    from .classes import CLASSES, RANK
    return unplaced(tree, name) or any(c not in CLASSES or RANK[c] >= RANK[CONFIDENTIAL]
                                       for _, c in floors(tree, name))


def known(tree: Tree | None, names) -> str:
    """The ids an error lists for a name it does not find. In an agent's session those of the personal sphere are
    counted, never named (LIFE-3); without a tree none is named there."""
    from . import gestures
    names = list(names)
    told = names if not gestures.agent_session() else [n for n in names if tree and not personal(tree, n)]
    rest = [f"{len(names) - len(told)} of the personal sphere"] if len(told) < len(names) else []
    return ", ".join([*told, *rest]) or "none"


GRAM = 6   # characters of an id looked up in a text before the id itself is


class Ids(frozenset):
    """Nodes' ids, and whether a text names one (:meth:`named_in`). ``shared``: the ids of the nodes that may be
    shown, which a longer word of a text may be. ``unread``: the projects whose ids could not all be read, so that a
    text these ids do not match may still name one of theirs."""

    def __new__(cls, ids=(), unread=(), shared=()):
        self = super().__new__(cls, ids)
        self.unread, self._grams = tuple(unread), None
        self.shared = frozenset(str(x).casefold() for x in shared)
        return self

    @classmethod
    def of(cls, ids) -> Ids:
        return ids if isinstance(ids, cls) else cls(ids)

    def _index(self) -> dict[int, dict[str, list[str]]]:
        """{length: {the last characters of an id, that many: the ids that end so}}: a text is cut once per length,
        whatever the number of ids."""
        if self._grams is None:
            out: dict[int, dict[str, list[str]]] = {}
            for nid in filter(None, map(str.casefold, self)):
                n = min(GRAM, len(nid))
                out.setdefault(n, {}).setdefault(nid[-n:], []).append(nid)
            self._grams = out
        return self._grams

    def named_in(self, text: str) -> bool:
        """Whether ``text`` holds one of the ids, whatever its case, percent-encoded or not, glued to other words or
        not (:meth:`_stands`)."""
        if not self or not text:
            return False
        forms = {text.casefold()}
        for _ in range(3 if "%" in text else 0):   # encoded more than once: a URL within a URL
            text = unquote(text)
            forms.add(text.casefold())
        return any(self._in(t) for t in forms)

    def _in(self, text: str) -> bool:
        for n, by in self._index().items():
            for gram in {text[i:i + n] for i in range(len(text) - n + 1)} & by.keys():
                if any(nid in text and self._stands(text, nid) for nid in by[gram]):
                    return True
        return False

    def _stands(self, text: str, nid: str) -> bool:
        """Whether ``nid`` is named somewhere in ``text``: wherever it stands, unless the word around it (letters,
        digits, hyphens) is the id of a shared node that only starts alike (``wi-a`` in ``wi-a-b``). An id of one word
        is a word of the language too (``health``): it is not looked for inside another word, and any shared id may
        hold it."""
        one = nid.isalnum()
        i = text.find(nid)
        while i >= 0:
            a = b = i
            b += len(nid)
            glued = (a > 0 and text[a - 1].isalnum()) or (b < len(text) and text[b].isalnum())
            while a > 0 and (text[a - 1].isalnum() or text[a - 1] == "-"):
                a -= 1
            while b < len(text) and (text[b].isalnum() or text[b] == "-"):
                b += 1
            word = text[a:b].strip("-")
            other = word != nid and word in self.shared and (one or word.startswith(nid))
            if not other and not (one and glued):
                return True
            i = text.find(nid, i + 1)
        return False


def personal_ids(reg: dict, tree: Tree) -> Ids:
    """The ids the stores of the personal sphere's projects (``reg``: the registry's) hold: never in an answer, even
    as another store's foreign node (a cross-store edge) or an alias. Its ``unread``: the projects with a root or a
    store that is not on this machine, or a file that does not read; what does read is still given, with the ids the
    shared stores' edges name and no readable store holds: a node of theirs, as far as this machine can tell. Its
    ``shared``: the ids the other projects' stores hold."""
    from . import crossstore
    ids, unread = set(), []
    for name, p in reg.items():
        if not personal(tree, name):
            continue
        whole = os.path.isdir(p.root)
        for s in p.stores:
            whole &= os.path.isdir(s / "nodes")
            for f in graph.listing(s / "nodes", "*.yaml"):
                try:
                    data = graph.load_yaml_file(f)
                except graph.unreadable():
                    data = False
                whole &= data is None or isinstance(data, list)
                ids.update(str(n["id"]) for n in data or [] if isinstance(n, dict) and n.get("id"))
        if not whole:
            unread.append(name)
    open_ = {crossstore._key(s): s for n, p in reg.items() if not personal(tree, n) for s in p.stores}.values()
    shared = {nid for s in open_ for nid in crossstore._ids(s)} - ids
    if unread:
        ids |= {nid for s in open_ for nid in crossstore.outside(s, shared)} - ids
    return Ids(ids, unread, shared)


@dataclass(frozen=True)
class Sphere:
    """The personal sphere's projects (the read-only ones too) and their stores, for a read that leaves them out:
    :func:`personal_sphere`'s; empty, it leaves out nothing. ``here``: the project the session that reads works in
    (brain.agenda ``unseen``), '' for none."""
    names: frozenset[str] = frozenset()
    stores: frozenset[str] = frozenset()
    here: str = ""

    def holds(self, store: Path) -> bool:
        """Whether a project of the sphere lists ``store`` as its own (another project may share or overlay it)."""
        return bool(self.stores) and projects._norm(Path(store).resolve()) in self.stores


NO_SPHERE = Sphere()


def personal_sphere(root: Path | None, reg: dict | None = None, tree: Tree | None = None) -> Sphere:
    """The personal sphere of the brain at ``root`` (``reg``: its registry, ``tree``: its scope tree, when already
    read)."""
    tree = load(root) if tree is None else tree
    reg = projects.load(root) if reg is None else reg
    names = frozenset(n for n, node in tree.nodes.items() if node.is_project and personal(tree, n))
    return Sphere(names, frozenset(projects._norm(Path(s).resolve()) for n in names & set(reg)
                                   for s in projects.stores_of(reg[n])))


def _names(value, ids: set[str]) -> bool:
    """Whether ``value`` is one of ``ids``, or a mapping whose own values name one (a row, an edge, a neighbour)."""
    if isinstance(value, str):
        return value in ids
    return isinstance(value, dict) and any(isinstance(v, str) and v in ids for v in value.values())


def scrub(obj, ids: set[str] | frozenset[str]):
    """``obj`` without what names a node of ``ids``: a list loses such an element, a mapping such a value (None in its
    place) or key, at every depth. The personal sphere's nodes reach a graph as another store's foreign nodes."""
    if not ids:
        return obj
    if isinstance(obj, list):
        return [scrub(v, ids) for v in obj if not _names(v, ids)]
    if isinstance(obj, dict):
        return {k: None if isinstance(v, str) and v in ids else scrub(v, ids) for k, v in obj.items() if k not in ids}
    return obj


PRIVATE = "private"   # a floor at this class or stricter marks its subtree private


def private_nodes(tree: Tree) -> list[str]:
    """The projects (read-only ones and mounts too) whose class floor along their chain, themselves included, is
    private or stricter: those whose names must never reach a public repo."""
    from .classes import RANK
    return [x for x, n in tree.nodes.items() if n.is_project and floor(tree, x)[0]
            and RANK[floor(tree, x)[0]] >= RANK[PRIVATE]]


def private_terms(cfg: config.Config) -> list[str]:
    """The terms config.json public.deny.repos gains when ``public.deny_from_tree`` is on: the name of every private
    project (:func:`private_nodes`; a tombstone's too), its aliases and label (brain.projectids: as private as its
    key), and the name of each of its repos (those of an entry the walk skips too, a tombstone or an access typo that
    still names them: a typo never shrinks the list) (brain audit's names and their folders), sorted, once
    each whatever its case; a term that names a repo of public.repos is left out (that repo is public), as is one
    shorter than two characters. A project whose repos cannot be resolved keeps its own name (brain check --all says
    why)."""
    tree = load(cfg.root, cfg)
    every = {p.name: p for p in projects.guarded(cfg.root)}   # a skipped entry that still names a repo keeps it
    pub = cfg.data.get("public") if isinstance(cfg.data.get("public"), dict) else {}
    public = {str(r).rsplit("/", 1)[-1].lower() for r in pub.get("repos") or [] if isinstance(r, str)}
    terms: dict[str, str] = {}
    for name in private_nodes(tree):
        node = tree.nodes[name]
        kept = projectids.tombstone_repo_names(node.data, folders=True) if node.kind == "tombstone" else []   # names, never paths
        for t in [name, *projectids.other_names(node.data), *_repo_terms(every.get(name)), *kept]:
            terms.setdefault(t.lower(), t)
    return sorted((t for k, t in terms.items() if len(t) >= 2 and k not in public), key=str.lower)


def _repo_terms(p: projects.Project | None) -> list[str]:
    """The names and folders of ``p``'s repos; [] when it has none or they cannot be resolved (RepoError, a path on
    another drive: its own name is still denied)."""
    try:
        return [t for r in (projects.repos_of(p) if p is not None else []) for t in (r.name, r.folder) if t]
    except (ValueError, OSError):
        return []


def named_file(cfg: config.Config) -> Path | None:
    """The scope tree's file as $BRAIN_SCOPES or config.json scopes names it, found or not; None when neither names
    one (the default scopes.yaml beside config.json)."""
    env = os.environ.get(ENV)
    if env:
        return Path(env).expanduser()
    if isinstance(cfg.data.get("scopes"), str) and cfg.data["scopes"]:
        return cfg.root / cfg.data["scopes"]
    return None


def deny_unexpected(cfg: config.Config) -> str:
    """Why the generated deny list cannot be trusted while public.deny_from_tree is on (the public and secrets guards
    then refuse, COMPAT-4), '' otherwise: a tree file named but missing, or not readable; no tree at all; a registry
    that is not a readable mapping; an error of the tree's check (an unknown parent, a floor that is no class: a node
    the list would miss); the generation itself failing."""
    why = ": public.deny_from_tree cannot generate the deny list: fix it (brain check --all), or turn it off"
    named = named_file(cfg)
    if named is not None and not named.is_file():
        return f"the scope tree's file {named} does not exist{why}"
    _, _, problems = raw(cfg)
    if problems:
        return problems[0] + why
    try:
        reg = projects.registry_file(cfg.root)
        data = graph.load_yaml_file(reg) if reg is not None and reg.is_file() else {}
        if data is not None and not isinstance(data, dict):
            return f"{projects.REGISTRY} is a {type(data).__name__}, not a mapping{why}"
        tree = load(cfg.root, cfg)
        if not tree.present:
            return f"no scope tree ({FILE} or a parent: in {projects.REGISTRY}){why}"
        errors, _ = check(cfg.root, cfg)
        if errors:
            return f"the scope tree has {len(errors)} error(s), the first: {errors[0]}{why}"
        private_terms(cfg)
    except Exception as exc:  # noqa: BLE001 - any failure to build the list is a reason to refuse, said as one
        return f"the deny list could not be generated ({type(exc).__name__}: {exc}){why}"
    return ""

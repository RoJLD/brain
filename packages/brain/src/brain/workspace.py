"""The workspace resolver (wi-brain-workspace-explain; spec-brain-workspaces 4.2, WS-1, WS-2): what a session gets,
computed from what the brain already declares, never written by hand.

``resolve(root, project, item, machine, agent)`` composes, for one node of the registry (a project) and optionally the
item a session works on, every part of a workspace with where it came from (its **provenance**)::

    typologies   the item's props.typology (it narrows the node, WS-2), else the node's lifecycle.typologies
    stage        the node's lifecycle.stage; none declared reads as build (today's behaviour)
    profile      the node's lifecycle.profile
    packs        the packs of the brain's neutral source (source/packs.yaml) that apply: the core pack, a pack for
                 every project, a pack that names the project and, for a typology pack, whose typologies the
                 effective kinds meet (an item of another kind narrows a typology pack away; TYPO-4: a pack the
                 brain has not taken is never active, only noted)
    rules        the active packs' rules files (the core's are injected by inject-rules.sh; the others are the deltas)
    guards, procedures, mcp   the active packs' parts
    views        the active packs' views: the cockpit's tabs and saved views shown first
    gates        the active packs' gates at the stage
    standards    the project's standards opt-in (profiles, stage) and the active packs' catalogs and profiles
    done         the definition of done: the generic sentence and the clauses of the effective kinds (brain item clauses)
    class_floor, review   the task class floor and the review depth: no source declares them in this cut (null)
    data_class   the node's own classes.floor (DENY-1), when it declares one
    folder       the project's root
    machine      $BRAIN_MACHINE, else the host name (brain.machine.name)
    agent        claude (the default) or --agent's; it picks the renderer, never the content

**The first cut** (the owner's decision of 2026-11-16, props.first_cut of the item): the node's own axes only; the ancestors' merge
(the scope chain, SCOPE-3's tighten, stack and nearest) comes with wi-brain-scope-inheritance after 1.0, as do a
node's ``workspace:`` block and the packs' ``stages:`` overlay (class floor, review lens, views). An undeclared project
(a folder outside the registry) resolves to today's session: the core pack and the packs for every project, stage
build. ``cut`` in the document says which resolution made it (``node``: this one).

**The document** (``workspace/v1``, schemas/workspace.schema.json) is a public contract: ``brain workspace explain
--json`` prints it and the cache holds it, read by the SessionStart hook and, later, the guards, the MCP server and the
cockpit. A scalar part is ``{"value": X, "from": WHY}``; a list part a list of ``{"id": X, "from": WHY}`` (a gate's
``text`` instead of ``id``). A reader ignores a key it does not know; an additive key keeps ``v``; a rename, a removal
or a retype bumps it. A reader that meets a ``v`` above its own reads nothing (the hook injects nothing rather than a
wrong workspace: an engine behind or ahead of the pin).

**The cache**: ``<BRAIN_HOME>/cache/workspace/<project>[--<item>].json``, the document with ``inputs_hash``, the sha256
of its inputs (the registry entry, the packs file, the engine's catalogs, the config's typologies, the item's props,
the machine, the agent and the engine's version). :func:`cached` returns it when the hash still matches, else
resolves and writes it again; a cache is rebuilt at will and never edited by hand.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from . import __version__, config, graph, neutral, paths, projects, typologies, typology_packs
from . import machine as machine_mod

V = 1
CUT = "node"   # the first cut: the node's own axes (the ancestors' merge: wi-brain-scope-inheritance)
DEFAULT_STAGE = "build"
DEFAULT_AGENT = "claude"
AGENTS = {"claude": "the SessionStart hook (inject-rules.sh, workspace.sh)",
          "cursor": "AGENTS.md and .agents/ (brain render --target agents)",
          "grok": "AGENTS.md (brain render --target agents)"}
CACHE = "workspace"   # <BRAIN_HOME>/cache/workspace/
LIST_PARTS = ("packs", "rules", "guards", "procedures", "mcp", "views", "gates", "standards", "done")
SCALAR_PARTS = ("typologies", "stage", "profile", "class_floor", "review", "data_class", "folder", "machine", "agent")
SAFE = re.compile(r"[^a-z0-9._-]+")


class WorkspaceError(ValueError):
    """What cannot be resolved: an item no store of the project holds."""


def _part(value, why: str) -> dict:
    return {"value": value, "from": why}


def _entry(key: str, value: str, why: str) -> dict:
    return {key: value, "from": why}


# --- the inputs -----------------------------------------------------------------------------------------------------

def _item_props(project: projects.Project | None, item: str) -> dict:
    """The props of ``item`` in one of the project's stores (an alias read as its id); WorkspaceError when none holds
    it."""
    for store in projects.stores_of(project) if project else []:
        if not (store / "schema.yaml").is_file():
            continue
        index = graph.node_index(store)
        found = index.get(item)
        if found is None:
            found = next((n for n in index.values() if item in _aliases(n[1])), None)
        if found is not None:
            props = found[1].get("props")
            return dict(props) if isinstance(props, dict) else {}
    raise WorkspaceError(f"{item}: no store of {project.name if project else 'this folder'} holds it")


def _aliases(node: dict) -> list[str]:
    a = (node.get("props") or {}).get("aliases") if isinstance(node.get("props"), dict) else None
    return [str(x) for x in a] if isinstance(a, list) else []


def _sha(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def inputs(root: Path, project: projects.Project | None, entry: dict, item: str, props: dict, mach: str,
           agent: str, packs_file: Path | None) -> dict:
    """What the resolution reads, as one mapping: its sha256 is the cache's key (:func:`inputs_hash`)."""
    cfg = config.load(root)
    return {"engine": __version__, "cut": CUT, "project": project.name if project else "",
            "registered": bool(project and project.registered), "entry": entry,
            "packs": _sha(packs_file) if packs_file else "",
            "catalogs": [_sha(typologies.FILE), _sha(typology_packs.FILE)],
            "config_typologies": cfg.data.get(typologies.KEY) if isinstance(cfg.data, dict) else None,
            "item": item, "props": props, "machine": mach, "agent": agent}


def inputs_hash(data: dict) -> str:
    text = json.dumps(data, sort_keys=True, ensure_ascii=True, default=str)
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- the resolution -------------------------------------------------------------------------------------------------

def _machine(given: str | None) -> dict:
    if given:
        return _part(given, "--machine")
    if os.environ.get("BRAIN_MACHINE"):
        return _part(machine_mod.name(), "$BRAIN_MACHINE")
    return _part(machine_mod.name(), "the host name")


def _agent(given: str | None) -> dict:
    agent = given or DEFAULT_AGENT
    renderer = AGENTS.get(agent, "none known: a parity gap (brain render --target agents is the extension point)")
    return _part(agent, f"{'--agent' if given else 'the default'}; rendered by {renderer}")


def _typologies(props: dict, lifecycle: dict, item: str) -> dict:
    typs, source = typologies.item_typologies(props, lifecycle)
    if source == "props.typology":
        return _part(typs, f"props.typology of {item} (the item narrows the node, WS-2)")
    if source:
        return _part(typs, "projects.yaml lifecycle.typologies")
    return _part([], "none declared: the core only")


def _lifecycle_value(lifecycle: dict, key: str, default):
    value = lifecycle.get(key)
    if isinstance(value, str) and value.strip():
        return _part(value.strip(), f"projects.yaml lifecycle.{key}")
    if default is None:
        return _part(None, f"no lifecycle.{key} declared")
    return _part(default, f"no lifecycle.{key} declared: reads as {default} (today's behaviour)")


def _active(src: neutral.Source | None, name: str, kinds: list[str], cat: typologies.Catalog,
            ) -> tuple[list[tuple[neutral.Pack, str]], list[str]]:
    """([(an active pack, why)], notes): the packs of the brain's source that apply to project ``name`` whose
    effective kinds are ``kinds``; the notes name the typology packs that the kinds meet but the brain has not taken
    for it, and those an item of another kind narrows away."""
    out: list[tuple[neutral.Pack, str]] = []
    notes: list[str] = []
    for p in src.packs if src else []:
        why, note = _pack(p, name, kinds, cat)
        if why:
            out.append((p, why))
        if note:
            notes.append(note)
    mine = {p.id for p in src.packs} if src else set()
    for pid, spec in _engine_packs().items():
        typs = [str(t) for t in spec.get("typologies") or []]
        if pid not in mine and any(cat.meets(k, typs) for k in kinds):
            notes.append(_not_taken(f"typology pack {pid}", kinds, name))
    return out, notes


def _not_taken(what: str, kinds, name: str) -> str:
    return (f"{what} meets {', '.join(kinds)} but is not taken for {name or 'this folder'}: brain typologies "
            f"propose {name or 'PROJECT'} (TYPO-4: nothing turns on by itself)")


def _pack(p: neutral.Pack, name: str, kinds: list[str], cat: typologies.Catalog) -> tuple[str, str]:
    """(why the pack is active, "" when it is not; a note, "" when none) for project ``name`` of kinds ``kinds``."""
    if p.core:
        return "packs.yaml core: true (every session)", ""
    typs = p.items("typologies")
    meets = [t for t in typs if any(cat.meets(k, [t]) for k in kinds)]
    if not typs:
        if p.projects is None:
            return "packs.yaml: no projects (every project)", ""
        return (f"packs.yaml projects [{name}]", "") if name in p.projects else ("", "")
    if p.projects is not None and name not in p.projects:
        return "", _not_taken(f"pack {p.id}", meets, name) if meets else ""
    if meets:
        whom = f"projects [{name}]" if p.projects is not None else "every project"
        return f"packs.yaml {whom}, typologies {', '.join(meets)}", ""
    if not kinds:   # a workspace of no kind takes no typology pack: nothing to say about each one
        return "", ""
    return "", (f"pack {p.id} is taken for {name or 'this folder'} but its typologies ({', '.join(typs)}) are not "
                f"this workspace's ({', '.join(kinds)}): left out")


def _unknown_kinds(cat: typologies.Catalog, typs) -> list[str]:
    unknown = [t for t in typs if not cat.known(t)]
    return [f"{', '.join(unknown)} not in the typology catalog: no pack follows it (brain typologies)"] if unknown else []


def _engine_packs() -> dict[str, dict]:
    try:
        return typology_packs.engine()
    except typology_packs.PackError:
        return {}


def _lists(active: list[tuple[neutral.Pack, str]], src: neutral.Source | None, stage: str,
           cat: typologies.Catalog) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {k: [] for k in ("rules", "guards", "procedures", "mcp", "views", "gates")}
    for p, _ in active:
        why = f"pack {p.id}"
        for rel in p.items("rules"):
            e = _entry("id", rel, why)
            if src is not None:
                e["path"] = (src.folder / rel).as_posix()
            e["core"] = p.core
            out["rules"].append(e)
        for key in ("guards", "procedures", "mcp", "views"):
            for x in p.items(key):
                if not any(d["id"] == x for d in out[key]):
                    out[key].append(_entry("id", x, why))
        for s, gates in typology_packs.gates(p.spec).items():
            if cat.stage(s) == stage:
                out["gates"] += [_entry("text", g, f"{why}, stage {s}") for g in gates]
    return out


def _standards(project: projects.Project | None, active: list[tuple[neutral.Pack, str]]) -> list[dict]:
    out: list[dict] = []
    given = project.standards if project is not None and isinstance(project.standards, dict) else {}
    for prof in given.get("profiles") or []:
        out.append(_entry("id", f"profile:{prof}", "projects.yaml standards.profiles"))
    if isinstance(given.get("stage"), str):
        out.append(_entry("id", f"stage:{given['stage']}", "projects.yaml standards.stage"))
    for p, _ in active:
        std = p.spec.get("standards") if isinstance(p.spec.get("standards"), dict) else {}
        for part in ("catalogs", "profiles"):
            for x in std.get(part) or []:
                key = f"{part[:-1]}:{x}"
                if not any(d["id"] == key for d in out):
                    out.append(_entry("id", key, f"pack {p.id}"))
    return out


def _done(cat: typologies.Catalog, typs: list[str]) -> list[dict]:
    kinds, why = typologies.effective(cat, typs)
    out = []
    for c in cat.done_clauses(kinds):
        src = f"pack {c.typology}" if c.typology else "the generic sentence"
        out.append(_entry("id", c.id, f"{src} ({why})" if why and c.typology else src))
    return out


def _data_class(entry: dict) -> dict:
    classes = entry.get("classes") if isinstance(entry.get("classes"), dict) else {}
    floor = classes.get("floor")
    if isinstance(floor, str) and floor:
        return _part(floor, "projects.yaml classes.floor (the node's own; its ancestors' floors: after 1.0)")
    return _part(None, "no classes.floor on the node (its ancestors' floors are merged after 1.0)")


class _Ctx:
    """What one resolution reads, gathered once: its inputs' hash decides whether the cache still holds."""

    def __init__(self, root: Path, project, item, machine, agent):
        self.root, self.project, self.item = root, project, item
        self.registered = bool(project and project.registered)
        self.name = project.name if project else ""
        entry = projects.raw(root).get(self.name) if self.registered else None
        self.entry = entry if isinstance(entry, dict) else {}
        self.lifecycle = project.lifecycle if self.registered else {}
        self.props = _item_props(project, item) if item else {}
        self.machine, self.agent = _machine(machine), _agent(agent)
        brain = neutral.brain_root(root)
        self.brain = brain if neutral.applies(brain) else None
        self.packs_file = neutral.folder(brain) / neutral.PACKS if self.brain else None
        self.data = inputs(root, project, self.entry, item or "", self.props, self.machine["value"],
                           self.agent["value"], self.packs_file)
        self.data["root"] = project.root.as_posix() if project else ""
        # where the source is: a rules entry's path is built from it, so a moved source resolves again
        self.data["source"] = self.packs_file.parent.as_posix() if self.packs_file else ""
        self.hash = inputs_hash(self.data)


def resolve(root: Path, project: projects.Project | None = None, item: str | None = None,
            machine: str | None = None, agent: str | None = None) -> dict:
    """The workspace of ``project`` (None or unregistered: today's session) for ``item`` on ``machine`` for
    ``agent``: the ``workspace/v1`` document with its inputs' hash."""
    return _resolve(_Ctx(root, project, item, machine, agent))


def _resolve(ctx: _Ctx) -> dict:
    root, project, item, name, registered = ctx.root, ctx.project, ctx.item, ctx.name, ctx.registered
    lifecycle, props, entry, mach, ag = ctx.lifecycle, ctx.props, ctx.entry, ctx.machine, ctx.agent
    src = neutral.load(ctx.brain) if ctx.brain else None
    cat = typologies.load(config.load(root))

    typs = _typologies(props, lifecycle, item or "")
    stage = _lifecycle_value(lifecycle, "stage", DEFAULT_STAGE)
    # the packs follow the declared kinds the catalog knows; the rule before the catalog (software for an unknown or
    # missing kind) is the definition of done's alone (_done), never a pack turned on by a misspelling
    kinds = [t for t in typs["value"] if cat.known(t)]
    active, notes = _active(src, name, kinds, cat)
    notes += _unknown_kinds(cat, typs["value"])
    if src is None:
        notes.append("no neutral source (source/packs.yaml): no pack is active")
    if not registered:
        notes.append(f"{name or 'this folder'} is not in the registry: today's session (the core, stage build)")
    lists = _lists(active, src, cat.stage(stage["value"]), cat)
    return {
        "v": V,
        "cut": CUT,
        "project": name,
        "registered": registered,
        "item": item or None,
        "engine": __version__,
        "inputs_hash": ctx.hash,
        "typologies": typs,
        "stage": stage,
        "profile": _lifecycle_value(lifecycle, "profile", None),
        "packs": [_entry("id", p.id, why) for p, why in active],
        **lists,
        "standards": _standards(project if registered else None, active),
        "done": _done(cat, typs["value"]),
        "class_floor": _part(None, "no source declares one in the first cut (the packs' stages: overlay, later)"),
        "review": _part(None, "no pack declares a review lens in the first cut (the packs' stages: overlay, later)"),
        "data_class": _data_class(entry),
        "folder": _part(project.root.as_posix() if project else None,
                        "projects.yaml root" if registered else "the session's folder"),
        "machine": mach,
        "agent": ag,
        "notes": notes,
    }


# --- the cache ------------------------------------------------------------------------------------------------------

def cache_dir() -> Path:
    return paths.brain_home() / "cache" / CACHE


def cache_file(project: str, item: str | None = None) -> Path:
    """<BRAIN_HOME>/cache/workspace/<project>[--<item>].json, each name made safe for a file name."""
    stem = SAFE.sub("-", (project or "_unregistered").lower()) or "_unregistered"
    if item:
        stem += "--" + (SAFE.sub("-", item.lower()) or "item")
    return cache_dir() / f"{stem}.json"


def read_cache(f: Path) -> dict | None:
    """The cached document, or None: missing, unreadable, not a mapping, or of another ``v`` (an engine ahead of or
    behind the one that wrote it reads nothing rather than a wrong workspace)."""
    if paths.other_brain():   # one's own, found by name alone: nothing of it is the other brain's
        return None
    try:
        doc = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) and doc.get("v") == V else None


def write_cache(f: Path, doc: dict) -> bool:
    """Write the document atomically (a temp file renamed); False when the folder cannot be written."""
    tmp = f.with_name(f"{f.name}.{os.getpid()}.tmp")
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, f)
        return True
    except OSError:
        try:
            tmp.unlink(missing_ok=True)   # a reader holding the target (Windows): no stray file left
        except OSError:
            pass
        return False


def cached(root: Path, project: projects.Project | None = None, item: str | None = None,
           machine: str | None = None, agent: str | None = None, refresh: bool = False,
           keep: bool = True) -> tuple[dict, str]:
    """(the workspace, where it came from: ``cache``, ``resolved`` or ``resolved, not cached``): the cache when its
    inputs' hash matches the inputs read now, else a resolution, written to the cache unless
    ``keep`` is False (a view that only reads)."""
    ctx = _Ctx(root, project, item, machine, agent)
    f = cache_file(ctx.name, item)
    old = None if refresh else read_cache(f)
    if old is not None and old.get("inputs_hash") == ctx.hash:
        return old, "cache"
    doc = _resolve(ctx)
    return doc, "resolved" if keep and write_cache(f, doc) else "resolved, not cached"


# --- the text -------------------------------------------------------------------------------------------------------

def banner(doc: dict) -> str:
    """One line for a human (spec 4.3): the project, its typologies, stage, class floor and review depth."""
    parts = [f"workspace: {doc.get('project') or 'this folder'}"]
    if doc.get("item"):
        parts[0] += f" ({doc['item']})"
    typs = _value(doc, "typologies") or []
    parts.append("+".join(typs) if typs else "core only")
    parts.append(str(_value(doc, "stage") or DEFAULT_STAGE))
    packs = [p.get("id") for p in doc.get("packs") or [] if isinstance(p, dict)]
    if packs:
        parts.append("packs " + ", ".join(map(str, packs)))
    if _value(doc, "class_floor"):
        parts.append(f"class floor {_value(doc, 'class_floor')}")
    if _value(doc, "review"):
        parts.append(f"review {_value(doc, 'review')}")
    return " · ".join(parts)


def _value(doc: dict, key: str):
    part = doc.get(key)
    return part.get("value") if isinstance(part, dict) else None


def explain_lines(doc: dict) -> list[str]:
    """``brain workspace explain``'s text: the banner, then each part with where it came from."""
    out = [banner(doc), f"(cut {doc.get('cut')}: the node's own axes; the ancestors' merge comes after 1.0)"]
    for key in SCALAR_PARTS:
        part = doc.get(key)
        if isinstance(part, dict):
            value = part.get("value")
            shown = ", ".join(map(str, value)) if isinstance(value, list) else ("-" if value is None else value)
            out.append(f"{key}: {shown or '-'}  <- {part.get('from')}")
    for key in LIST_PARTS:
        rows = doc.get(key) or []
        out.append(f"{key}: {'-' if not rows else ''}".rstrip())
        for r in rows:
            if isinstance(r, dict):
                out.append(f"  {r.get('id', r.get('text'))}  <- {r.get('from')}")
    for n in doc.get("notes") or []:
        out.append(f"note: {n}")
    return out


# --- at session start (wi-brain-workspace-session-start, spec-brain-workspaces 4.3) ---------------------------------

PACK_RULE_LINES = 40   # a pack's rules injected at session start, lines at most (brain lint rules counts them)
HOOK_EVENTS = ("SessionStart", "SubagentStart")


def session_project(cwd: str | Path) -> projects.Project | None:
    """The registered project a session in ``cwd`` works on: the deepest whose root, or one of its repos, holds
    ``cwd``, or what ``cwd`` is in the main checkout of the worktree it lies in; None outside every one (today's session: nothing to
    add)."""
    here = Path(cwd).resolve()
    main, twin = paths.main_checkout(here), paths.main_twin(here)
    places = [here, twin] + ([main.resolve()] if main else [])
    best, depth = None, -1
    for p in projects.load().values():
        roots = [p.root]
        try:
            roots += [r.path for r in projects.repos_of(p)]
        except (projects.RepoError, ValueError, OSError):
            pass
        for r in roots:
            r = Path(os.path.normpath(r))
            if len(r.parts) > depth and any(f == r or r in f.parents for f in places):
                best, depth = p, len(r.parts)
    return best


def pack_rules(doc: dict, budget: int = PACK_RULE_LINES) -> list[dict]:
    """The active packs' rule deltas (the rules entries that are not the core's), one row per pack in the document's
    order: {pack, files, missing, count (the text's lines), text (what is injected: at most ``budget`` lines),
    budget, over}. A file that cannot be read adds nothing and is named in ``missing``; a file two packs name is
    injected once, under the first."""
    rows: dict[str, dict] = {}
    seen: set[str] = set()
    for r in doc.get("rules") or []:
        if not isinstance(r, dict) or r.get("core") or not isinstance(r.get("path"), str):
            continue
        key = os.path.normcase(os.path.normpath(r["path"]))
        if key in seen:
            continue
        seen.add(key)
        why = str(r.get("from") or "")
        pack = why[len("pack "):] if why.startswith("pack ") else why or "?"
        row = rows.setdefault(pack, {"pack": pack, "files": [], "missing": [], "lines": [], "budget": budget})
        try:
            text = Path(r["path"]).read_text(encoding="utf-8").replace("\r", "").replace("\t", " ")
        except (OSError, UnicodeDecodeError):
            row["missing"].append(str(r.get("id")))
            continue
        row["files"].append(str(r.get("id")))
        row["lines"] += text.rstrip("\n").split("\n") if text.strip() else []
    out = []
    for row in rows.values():
        lines = row.pop("lines")
        row.update(count=len(lines), over=len(lines) > budget, text="\n".join(lines[:budget]))
        out.append(row)
    return out


def session_text(cwd: str | Path) -> str:
    """What the SessionStart hook injects for a session in ``cwd``: one banner line, then each active pack's rule
    delta within its line budget; "" outside every registered project (today's session is unchanged)."""
    project = session_project(cwd)
    if project is None:
        return ""
    doc, _ = cached(project.root, project)
    lines = [f"{banner(doc)} (brain workspace explain says where each part comes from)"]
    stage = _value(doc, "stage") or DEFAULT_STAGE
    for row in pack_rules(doc):
        if not row["text"]:
            continue
        lines += ["", f"## Rules of the pack {row['pack']} (stage {stage})", row["text"]]
        if row["over"]:
            lines.append(f"(+{row['count'] - row['budget']} lines past the pack's budget of {row['budget']}: "
                         "brain lint rules)")
    return capped("\n".join(lines))


HOOK_CAP = 10_000   # characters Claude Code keeps of a hook's additionalContext (brain.lint.HOOK_CAP)
CUT_NOTE = "\n(the workspace's rules are cut here, at the hook's {cap:,}-character cap: brain lint rules)"


def capped(text: str, cap: int = HOOK_CAP) -> str:
    """``text`` within the hook's cap: cut at the last whole line that leaves room for a note that says so."""
    if len(text) <= cap:
        return text
    note = CUT_NOTE.format(cap=cap)
    head = text[:cap - len(note)]
    head = head[:head.rfind("\n")] if "\n" in head else head
    return head + note


def hook_main(argv: list[str], stdin=None) -> int:
    """SessionStart and SubagentStart hook (hooks/workspace.sh): the session's workspace as additionalContext. Never
    fails: an error goes to <BRAIN_HOME>/ledger/errors.log and the session starts as today."""
    try:
        from . import midsession
        data = midsession.read_payload(stdin)
        text = session_text(data.get("cwd") or ".")
        if text:
            event = argv[0] if argv and argv[0] in HOOK_EVENTS else "SessionStart"
            print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}},
                             ensure_ascii=True))
    except BaseException as exc:  # noqa: BLE001 - a hook never breaks a session start, SystemExit included
        try:
            from .capture import _log_error
            _log_error("workspace-start", exc)
        except Exception:  # noqa: BLE001
            pass
    return 0

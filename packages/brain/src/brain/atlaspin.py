"""A read project's graph and lens registries, pinned at a commit and read as atlas entries
(spec-brain-graph-atlas, GA-4; docs/graphs.md, « A read project's registries »).

A project the brain only reads (``access: read`` in the registry) may keep its own atlas: a **graph registry** (a YAML
mapping whose ``graphs`` list holds one entry per graph: ``id``, ``name``, ``path``, ``backend``, ``criticality``,
``freshness``, …) and a **lens registry** (a YAML mapping whose ``lenses`` list holds one entry per lens: ``name``,
``family``, ``graph_type``, ``source_path``, ``backend``, ``color``, ``meaning``, …).

- **The pin.** ``brain graphs pin <project> --from <a clone> --ref <commit|tag> [--graphs PATH] [--lenses PATH]``
  reads each registry from a local clone with ``git show <commit>:<path>`` (the docgraph pin's pattern: never a
  checkout, never a write there), checks its shape and writes one machine-local copy,
  ``$BRAIN_HOME/atlas/<project>.json``: ``{v: 1, project, pinned: {ref, at}, graphs: {file, doc} | null,
  lenses: {file, doc} | null}`` (atomic: a temporary file, then a rename; nothing is written on an error). The
  registries stay the read project's: no graph's content is read, only what its registry says of it.
- **The entries.** ``brain graphs --atlas --all`` reads the copy (:func:`entries`): each graph of the registry an entry
  of kind ``registry`` (``graph:<project>/registry/<id>``), each lens an entry of kind ``lens``
  (``graph:<project>/lens/<name>``, its meaning and colour dimension under ``lens``), both ``import``-ed, their
  freshness ``unknown`` as pinned (the read project's head is not read here). A lens ``projects`` the graph whose
  ``path`` is its ``source_path``; a graph whose freshness names ``derived_from_graph`` is ``derives``-d from it; a
  graph takes the ``family`` its lenses agree on.
"""

from __future__ import annotations

import json
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path

from . import atlas, docjoin, paths, projects

DIR = "atlas"   # under $BRAIN_HOME: one pinned copy per read project
V = 1
KINDS = ("registry", "lens")
LISTS = {"graphs": ("graphs", "id"), "lenses": ("lenses", "name")}   # registry: (its list's key, an entry's key)
BACKENDS = {"kuzudb": "kuzu"}   # a registry's backend word, as the atlas names it (brain.atlas.CODE_STORAGE's word)
GRAPH_TYPOLOGY = {"kuzu": "property-multigraph"}   # a registry graph's typology by its backend; else other
LENS_TYPOLOGY = {"meta": "graph-of-graphs", "code": "code-property-graph"}   # a lens's by its graph_type; else other
WRITER = "its own repo (read only here)"
READER = "brain graphs --atlas"


class PinError(Exception):
    """A pin refused: nothing was written."""


def pin_file(project: str) -> Path:
    return paths.brain_home() / DIR / f"{project}.json"


# --- pinning ----------------------------------------------------------------------------------------------------------

def _refused(root: Path, project: str, checkout: Path, ref: str, files: dict[str, str]) -> str:
    """Why a pin is refused before git runs: "" when it may run."""
    if project not in projects.readonly(root):
        return f"{project!r} is not an access: read project of the registry (brain projects lists them)"
    if not docjoin.NAME_RE.match(project):
        return f"{project!r}: a pinned copy is named after its project: lower-case letters, digits, - and _"
    if not any(files.values()):
        return "give --graphs PATH, --lenses PATH or both: the registries' paths in the repository"
    if not ref or ref.startswith("-") or any(f.startswith("-") for f in files.values()):
        return f"--ref {ref!r}: a commit or a tag; a path does not start with -"
    if not Path(checkout).is_dir():
        return f"{checkout}: no such folder (give a local clone of {project})"
    return ""


def _plain(value):
    """A parsed YAML value as JSON holds it: a date or a time as its ISO text, a key as text."""
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def _shape(doc, which: str, where: str) -> list[str]:
    """Why ``doc`` is not a registry of ``which``: a mapping whose list holds mappings, each with its key as text,
    none twice."""
    key, ident = LISTS[which]
    if not isinstance(doc, dict) or not isinstance(doc.get(key), list):
        return [f"{where}: not a {which} registry (a mapping with a {key!r} list)"]
    errors, seen = [], set()
    for n, e in enumerate(doc[key], 1):
        name = e.get(ident) if isinstance(e, dict) else None
        if not isinstance(name, str) or not name.strip():
            errors.append(f"{where}: {key}[{n}] has no {ident!r} (text)")
        elif len(name.split()) != 1 or name != name.strip():
            errors.append(f"{where}: {ident} {name!r} holds a space (an atlas id holds none)")
        elif name in seen:
            errors.append(f"{where}: {ident} {name!r} given twice")
        seen.add(name)
    return errors


def _git(checkout: Path, *args: str) -> subprocess.CompletedProcess:
    return docjoin._git(checkout, *args)


def _read(checkout: Path, sha: str, file: str, which: str) -> tuple[dict | None, list[str]]:
    import yaml
    where = f"{file} at {sha[:12]}"
    shown = _git(checkout, "show", f"{sha}:{file}")
    if shown.returncode:
        return None, [f"{checkout}: no {file} at {sha[:12]}"]
    try:
        doc = _plain(yaml.safe_load(shown.stdout.decode("utf-8-sig")))
    except (yaml.YAMLError, UnicodeDecodeError, RecursionError) as exc:
        return None, [f"{where}: not a YAML document ({str(exc).splitlines()[0] if str(exc) else exc})"]
    errors = _shape(doc, which, where)
    return (None if errors else doc), errors


def pin(root: Path, project: str, checkout: Path, ref: str, graphs: str = "", lenses: str = "",
        now: datetime | None = None) -> tuple[Path | None, list[str]]:
    """Read the registries at ``ref`` from the clone ``checkout`` of the read project ``project`` and write the
    pinned copy: (its path or None, the errors). Only git's read commands run in the clone (rev-parse, show)."""
    files = {k: v.replace("\\", "/").lstrip("/") for k, v in (("graphs", graphs), ("lenses", lenses))}
    refused = _refused(root, project, checkout, ref, files)
    if refused:
        return None, [refused]
    try:
        rev = _git(checkout, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
        sha = rev.stdout.decode("ascii", "replace").strip()
        if rev.returncode or not sha:
            return None, [f"{checkout}: {ref!r} is not a commit of this clone (git fetch it first)"]
        read = {k: _read(checkout, sha, f, k) if f else (None, []) for k, f in files.items()}
    except (OSError, subprocess.SubprocessError) as exc:
        return None, [f"{checkout}: git could not read it ({exc})"]
    errors = [e for _, errs in read.values() for e in errs]
    if errors:
        return None, errors
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    body = {"v": V, "project": project, "pinned": {"ref": sha, "at": stamp},
            **{k: ({"file": files[k], "doc": read[k][0]} if files[k] else None) for k in LISTS}}
    out = pin_file(project)
    out.parent.mkdir(parents=True, exist_ok=True)
    from . import stateio
    stateio.write_atomic(out, json.dumps(body, indent=1, ensure_ascii=False, sort_keys=True) + "\n")
    return out, []


def load(project: str) -> tuple[dict | None, str]:
    """The pinned copy of ``project`` (None and "" when there is none; None and why when it cannot be read)."""
    f = pin_file(project)
    if not f.is_file():
        return None, ""
    try:
        doc = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        return None, f"$BRAIN_HOME/{DIR}/{f.name}: not readable ({exc})"
    if not isinstance(doc, dict) or not isinstance(doc.get("pinned"), dict) or not doc["pinned"].get("ref"):
        return None, f"$BRAIN_HOME/{DIR}/{f.name}: not a pinned copy (no pinned.ref)"
    if not isinstance(doc.get("v"), int) or doc["v"] > V:
        return None, (f"$BRAIN_HOME/{DIR}/{f.name}: written at v {doc.get('v')!r}, this engine reads v {V} "
                      "(brain update, or pin it again)")
    return doc, ""


# --- the entries ------------------------------------------------------------------------------------------------------

def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _list(doc: dict, which: str) -> list[dict]:
    """The entries of one registry of the copy, those that hold to its shape only."""
    part = doc.get(which) if isinstance(doc.get(which), dict) else {}
    reg = part.get("doc") if isinstance(part.get("doc"), dict) else {}
    key, ident = LISTS[which]
    return [e for e in reg.get(key) or [] if isinstance(e, dict) and _text(e.get(ident))]


def _fresh(sha: str, day: str | None, declared: dict | None) -> dict:
    said = ""
    if isinstance(declared, dict) and _text(declared.get("cadence")):
        said = f"; its registry declares the cadence {_text(declared['cadence'])}"
    return atlas._fresh("unknown", f"pinned at {sha[:12]} (brain graphs pin){said}; the read project's head is not "
                                   "read here", sha, day)


def entries(project: str) -> tuple[list[dict], list[dict]]:
    """The atlas entries and relations the pinned copy of ``project`` gives: ([], []) without a copy; one entry of
    state ``unreadable`` (its reason why) when the copy cannot be read."""
    doc, error = load(project)
    if doc is None:
        return ([atlas._entry(project, "registry", "registry", role="import", source=f"$BRAIN_HOME/{DIR}",
                              freshness=atlas._fresh("unreadable", error), writer=[WRITER], readers=[READER])]
                if error else []), []
    sha = str(doc["pinned"]["ref"])
    day = str(doc["pinned"].get("at") or "")[:10] or None
    lenses = _list(doc, "lenses")
    graphs = _list(doc, "graphs")
    by_path = {_text(g.get("path")): atlas.graph_id(project, f"registry/{_text(g['id'])}")
               for g in graphs if _text(g.get("path"))}
    out_lenses, rels = [], []
    families: dict[str, set[str]] = {}
    for la in lenses:
        lid = f"lens/{_text(la['name'])}"
        source = _text(la.get("source_path"))
        colour = la.get("color") if isinstance(la.get("color"), dict) else {}
        out_lenses.append(atlas._entry(
            project, lid, "lens", name=_text(la.get("title")) or _text(la["name"]),
            typology=LENS_TYPOLOGY.get(_text(la.get("graph_type")), "other"), role="view",
            family=_text(la.get("family")) or None, backend=BACKENDS.get(_text(la.get("backend")),
                                                                         _text(la.get("backend"))),
            source=source, freshness=_fresh(sha, day, la.get("freshness")), writer=[WRITER], readers=[READER],
            lens={"meaning": _text(la.get("meaning")), "colour_by": _text(colour.get("by")) or None,
                  "scale": _text(colour.get("scale")) or None}))
        if source in by_path:
            rels.append(atlas._relation("projects", by_path[source], atlas.graph_id(project, lid),
                                        "the lens registry's source_path"))
            if _text(la.get("family")):
                families.setdefault(by_path[source], set()).add(_text(la["family"]))
    out_graphs = []
    ids = {_text(g["id"]) for g in graphs}
    for g in graphs:
        gid = atlas.graph_id(project, f"registry/{_text(g['id'])}")
        backend = BACKENDS.get(_text(g.get("backend")), _text(g.get("backend")))
        fam = families.get(gid, set())
        out_graphs.append(atlas._entry(
            project, f"registry/{_text(g['id'])}", "registry", name=_text(g.get("name")) or _text(g["id"]),
            typology=GRAPH_TYPOLOGY.get(backend, "other"), role="import",
            family=next(iter(fam)) if len(fam) == 1 else None, criticality=_text(g.get("criticality")) or None,
            backend=backend, source=_text(g.get("path")), freshness=_fresh(sha, day, g.get("freshness")),
            writer=[WRITER], readers=[READER]))
        parent = _text((g.get("freshness") or {}).get("derived_from_graph")) if isinstance(g.get("freshness"),
                                                                                        dict) else ""
        if parent in ids and parent != _text(g["id"]):
            rels.append(atlas._relation("derives", atlas.graph_id(project, f"registry/{parent}"), gid,
                                        "the graph registry's freshness.derived_from_graph"))
    return out_graphs + out_lenses, rels

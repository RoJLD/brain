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

The read itself (:func:`refused`, :func:`commit_of`, :func:`yaml_at`) is the one door to a YAML file of a read project
at a commit: brain.machines, which pins the machines such a project declares, goes through it too.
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
MAX_BYTES = 4 * 1024 * 1024   # a registry's blob, refused past it before git show reads it (a real one: ~50 KB)
MAX_NODES = 200_000           # the values a registry may hold once its aliases are copied (a real one: ~5,000)
WRITER = "its own repo (read only here)"
READER = "brain graphs --atlas"


class PinError(Exception):
    """A pin refused: nothing was written."""


def pin_file(project: str) -> Path:
    return paths.brain_home() / DIR / f"{project}.json"


# --- pinning ----------------------------------------------------------------------------------------------------------

def refused(root: Path, project: str, checkout: Path, ref: str, files: dict[str, str]) -> str:
    """Why a pin is refused before git runs: "" when it may run."""
    if project not in projects.readonly(root):
        return f"{project!r} is not an access: read project of the registry (brain projects lists them)"
    if not any(files.values()):
        return "give --graphs PATH, --lenses PATH or both: the registries' paths in the repository"
    if not ref or ref.startswith("-") or any(f.startswith("-") for f in files.values()):
        return f"--ref {ref!r}: a commit or a tag; a path does not start with -"
    if not Path(checkout).is_dir():
        return f"{checkout}: no such folder (give a local clone of {project})"
    return ""


def _plain(value, budget: list[int] | None = None):
    """A parsed YAML value as JSON holds it: a date or a time as its ISO text, a key as text, a set as a sorted list,
    any other value JSON lacks (bytes, a tagged object) as its text. Each alias is copied where it is used, so a few
    anchors can stand for billions of nodes: past :data:`MAX_NODES` copied, :class:`PinError` (``budget``: the nodes
    still allowed, shared by the whole walk)."""
    budget = budget if budget is not None else [MAX_NODES]
    budget[0] -= 1
    if budget[0] < 0:
        raise PinError(f"more than {MAX_NODES} values once its aliases are expanded")
    if isinstance(value, dict):
        return {str(k): _plain(v, budget) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v, budget) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted((_plain(v, budget) for v in value), key=str)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    return str(value)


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


def commit_of(checkout: Path, ref: str) -> tuple[str, str]:
    """(the commit ``ref`` names in the clone ``checkout``, ""), or ("", why it names none)."""
    rev = _git(checkout, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
    sha = rev.stdout.decode("ascii", "replace").strip()
    if rev.returncode or not sha:
        return "", f"{checkout}: {ref!r} is not a commit of this clone (git fetch it first)"
    return sha, ""


def yaml_at(checkout: Path, sha: str, file: str, what: str = "registry", load=None,
            quote: bool = True) -> tuple[object, str]:
    """(the YAML document at ``file`` in the commit ``sha``, as JSON holds it, ""), or (None, why it cannot be read):
    past :data:`MAX_BYTES` it is refused before its bytes are read, past :data:`MAX_NODES` once its aliases are
    copied. Only git's read commands run in the clone. ``what`` names the file in a refusal; ``load`` replaces
    brain.graph.load_yaml; without ``quote`` a refusal gives the error's name only, since a parser's message may hold
    a piece of the file."""
    import yaml

    from . import graph
    where = f"{file} at {sha[:12]}"
    size = _git(checkout, "cat-file", "-s", f"{sha}:{file}")   # the blob's size, before its bytes are read
    if size.returncode:
        return None, f"{checkout}: no {file} at {sha[:12]}"
    if int(size.stdout.decode("ascii", "replace").strip() or 0) > MAX_BYTES:
        return None, (f"{where}: {size.stdout.decode('ascii', 'replace').strip()} bytes, past the {MAX_BYTES} a "
                      f"{what} may hold (not a {what}?)")
    shown = _git(checkout, "show", f"{sha}:{file}")
    if shown.returncode:
        return None, f"{checkout}: no {file} at {sha[:12]}"
    try:
        return _plain((load or graph.load_yaml)(shown.stdout.decode("utf-8-sig"))), ""
    except PinError as exc:
        return None, f"{where}: {exc} (an alias bomb, or not a {what})"
    except (yaml.YAMLError, RecursionError, ValueError, TypeError, LookupError, AttributeError, ArithmeticError) as exc:
        # ValueError: a scalar the resolver takes for a date that is none (2024-13-45), or bytes that are no UTF-8;
        # LookupError, AttributeError: a scalar tagged as what it is not (!!bool maybe, !!timestamp x);
        # ArithmeticError: a number past what a float holds
        said = str(exc).splitlines()[0] if quote and str(exc) else type(exc).__name__
        return None, f"{where}: not a YAML document ({said})"


def _read(checkout: Path, sha: str, file: str, which: str) -> tuple[dict | None, list[str]]:
    doc, error = yaml_at(checkout, sha, file)
    if error:
        return None, [error]
    errors = _shape(doc, which, f"{file} at {sha[:12]}")
    return (None if errors else doc), errors


def pin(root: Path, project: str, checkout: Path, ref: str, graphs: str = "", lenses: str = "",
        now: datetime | None = None) -> tuple[Path | None, list[str]]:
    """Read the registries at ``ref`` from the clone ``checkout`` of the read project ``project`` and write the
    pinned copy: (its path or None, the errors). Only git's read commands run in the clone (rev-parse, show)."""
    files = {k: v.replace("\\", "/").lstrip("/") for k, v in (("graphs", graphs), ("lenses", lenses))}
    why = refused(root, project, checkout, ref, files)
    if not why and not docjoin.NAME_RE.match(project):
        why = f"{project!r}: a pinned copy is named after its project: lower-case letters, digits, - and _"
    if why:
        return None, [why]
    try:
        sha, why = commit_of(checkout, ref)
        if why:
            return None, [why]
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
    """The entries of one registry of the copy, those that hold to its shape only (a copy edited by hand: an id with
    a space left out, an id given twice kept once, the first)."""
    part = doc.get(which) if isinstance(doc.get(which), dict) else {}
    reg = part.get("doc") if isinstance(part.get("doc"), dict) else {}
    key, ident = LISTS[which]
    out, seen = [], set()
    for e in reg.get(key) if isinstance(reg.get(key), list) else []:
        name = _text(e.get(ident)) if isinstance(e, dict) else ""
        if name and len(name.split()) == 1 and name not in seen:
            seen.add(name)
            out.append(e)
    return out


def _path(value) -> str:
    """A path of the read repo as one text: forward slashes, no leading ./ or /."""
    p = _text(value).replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    return p.lstrip("/")


def _fresh(sha: str, day: str | None, declared: dict | None) -> dict:
    said = ""
    if isinstance(declared, dict) and _text(declared.get("cadence")):
        said = f"; its registry declares the cadence {_text(declared['cadence'])}"
    return atlas._fresh("unknown", f"pinned at {sha[:12]} (brain graphs pin){said}; the read project's head is not "
                                   "read here", sha, day)


def _backend(entry: dict) -> str:
    word = _text(entry.get("backend"))
    return BACKENDS.get(word, word)


def _lens_entry(project: str, la: dict, sha: str, day: str | None) -> dict:
    colour = la.get("color") if isinstance(la.get("color"), dict) else {}
    return atlas._entry(
        project, f"lens/{_text(la['name'])}", "lens", name=_text(la.get("title")) or _text(la["name"]),
        typology=LENS_TYPOLOGY.get(_text(la.get("graph_type")), "other"), role="view",
        family=_text(la.get("family")) or None, backend=_backend(la), source=_text(la.get("source_path")),
        freshness=_fresh(sha, day, la.get("freshness")), writer=[WRITER], readers=[READER],
        lens={"meaning": _text(la.get("meaning")), "colour_by": _text(colour.get("by")) or None,
              "scale": _text(colour.get("scale")) or None})


def _graph_entry(project: str, g: dict, sha: str, day: str | None, families: set[str]) -> dict:
    """A registered graph's entry; ``families``: those its lenses name (its own when they agree on one)."""
    backend = _backend(g)
    return atlas._entry(
        project, f"registry/{_text(g['id'])}", "registry", name=_text(g.get("name")) or _text(g["id"]),
        typology=GRAPH_TYPOLOGY.get(backend, "other"), role="import",
        family=next(iter(families)) if len(families) == 1 else None,
        criticality=_text(g.get("criticality")) or None, backend=backend, source=_text(g.get("path")),
        freshness=_fresh(sha, day, g.get("freshness")), writer=[WRITER], readers=[READER])


def _projections(project: str, graphs: list[dict], lenses: list[dict]) -> tuple[list[dict], dict[str, set[str]]]:
    """Each lens ``projects`` the graph whose ``path`` is its ``source_path``: the relations, and the families the
    lenses of each graph name (by the graph's id)."""
    by_path: dict[str, str] = {}   # two graphs at one path: the first registered takes its lenses
    for g in graphs:
        if _path(g.get("path")):
            by_path.setdefault(_path(g.get("path")), atlas.graph_id(project, f"registry/{_text(g['id'])}"))
    rels, families = [], {}
    for la in lenses:
        gid = by_path.get(_path(la.get("source_path")))
        if not gid:
            continue
        rels.append(atlas._relation("projects", gid, atlas.graph_id(project, f"lens/{_text(la['name'])}"),
                                    "the lens registry's source_path"))
        families.setdefault(gid, set()).update({_text(la.get("family"))} - {""})
    return rels, families


def _derivations(project: str, graphs: list[dict]) -> list[dict]:
    """A graph whose freshness names another registered graph as ``derived_from_graph`` is ``derives``-d from it."""
    ids = {_text(g["id"]) for g in graphs}
    out = []
    for g in graphs:
        fresh = g.get("freshness") if isinstance(g.get("freshness"), dict) else {}
        parent = _text(fresh.get("derived_from_graph"))
        if parent in ids and parent != _text(g["id"]):
            out.append(atlas._relation("derives", atlas.graph_id(project, f"registry/{parent}"),
                                       atlas.graph_id(project, f"registry/{_text(g['id'])}"),
                                       "the graph registry's freshness.derived_from_graph"))
    return out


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
    graphs, lenses = _list(doc, "graphs"), _list(doc, "lenses")
    projected, families = _projections(project, graphs, lenses)
    found = [_graph_entry(project, g, sha, day, families.get(atlas.graph_id(project, f"registry/{_text(g['id'])}"),
                                                             set())) for g in graphs]
    found += [_lens_entry(project, la, sha, day) for la in lenses]
    return found, projected + _derivations(project, graphs)

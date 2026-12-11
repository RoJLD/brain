"""The public-contract registry (wi-brain-contract-registry; docs/formats.md, « The contract registry »): every
contract a program or an older engine relies on, declared once here with its version, and the check that a change to
one carries that version and an ADR.

A **contract** is what a reader outside the change reads and keeps reading across an upgrade or a rollback:

- ``format``: a persisted format (a record, config.json, a machine-local state file of ``brain.migrations``, a store's
  ``schema.yaml``, ``projects.yaml``, a template's ``template.yaml``);
- ``output``: a document a command prints for a program (``brain queue --json``, ``brain doctor --json``), declared
  by its schema; every other ``--json`` output is the engine's own and may change (its flag is in the CLI surface);
- ``interface``: the CLI surface (each command leaf, its positionals and its flags) and the hook files that bash
  reads (docs/formats.md, « The hook contract »).

Each contract's **version** comes from its one source, never retyped here: a schema's ``properties.v.const`` (or the
``<name>/v<N>`` id of a contract versioned by its id), a format's ``known_v`` in ``brain.migrations``, a hook file's
format line. A contract without one (``projects.yaml``, the CLI surface) has ``None``: its surface is its version.

**The lock** (``contracts.lock.json`` beside this module, written by ``brain contracts --write`` and never by hand)
holds each contract's version and the digest of its surface: the schema with its prose left out (``description``,
``title``, ``$comment``, ``examples``), the keys a loader knows, the CLI's leaves and flags. ``tests/test_contracts.py``
refuses a lock that the code no longer matches, so a change to a contract shows in a PR as a change of the lock.

**The check** (:func:`check`, ``brain contracts check --against REF``) compares the lock at ``REF`` with the lock of
the working tree: every contract added, changed or removed needs a **Contract: line**, in the PR's body or a commit
message since ``REF``, that names it, the version it now carries and the ADR that decides it::

  Contract: queue v2 adr-2026-12-01-queue-v2          a contract with a version: the one it carries after the change
  Contract: cli adr-2026-12-01-brain-x-renamed        a contract without one (cli, projects, template): its ADR alone

A line whose version is not the contract's in the tree, or whose ADR is no ``adr-...`` id, resolves nothing; a
version that goes down is refused whatever the line. Whether the change also needs a new ``v``, a migration or a
major is the schema diff's and the version policy's (``brain schema diff``, docs/release.md « After 1.0 »): this
check holds every change to a public contract to a stated version and a decision. A ``REF`` with no lock (before the
registry) has nothing to compare: the check passes and says so.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

LOCK = Path(__file__).resolve().parent / "contracts.lock.json"
LOCK_PATH = "packages/brain/src/brain/contracts.lock.json"   # its path in the engine's repo, where the check reads it
LOCK_V = 1
KINDS = ("format", "output", "interface")
PROSE = frozenset({"description", "title", "$comment", "examples"})   # a schema's annotations: not its contract
CONTRACT = re.compile(r"^[ \t>*-]*Contract:[ \t]*([a-z0-9][\w.-]*)[ \t]+(?:v(\d+)[ \t]+)?(\S+)[ \t]*$",
                      re.IGNORECASE | re.MULTILINE)
ADR_ID = re.compile(r"^adr-[\w.-]+$", re.IGNORECASE)
ID_V = re.compile(r"/v(\d+)$")


@dataclass(frozen=True)
class Contract:
    """One public contract: its id, kind, where a reader finds it, its version (``None``: unversioned, its surface is
    its version) and its surface (what the lock digests)."""
    id: str
    kind: str
    where: str
    version: Callable[[], int | None]
    surface: Callable[[], object]
    schema: str = ""   # the engine file that defines it, relative to the brain package, when there is one

    def row(self) -> dict:
        """Its lock entry; a contract with no schema file shows its surface too, so a PR's diff of the lock names
        the flag or the key that moved (a schema's own diff shows a schema's)."""
        surface = self.surface()
        out = {"kind": self.kind, "where": self.where, "v": self.version(), "schema": self.schema,
               "digest": digest(surface)}
        if not self.schema:
            out["surface"] = shown(surface)
        return out


def shown(surface):
    """A surface as the lock shows it: a mapping of lists as one line per key (``queue``: ``--all --json``)."""
    if isinstance(surface, dict):
        return {k: " ".join(map(str, v)) if isinstance(v, list) else v for k, v in surface.items()}
    return surface


def digest(surface) -> str:
    text = json.dumps(surface, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _prose_free(node):
    """A schema without its annotations: a prose change changes no reader."""
    if isinstance(node, dict):
        return {k: _prose_free(v) for k, v in node.items() if k not in PROSE}
    if isinstance(node, list):
        return [_prose_free(v) for v in node]
    return node


# --- the sources ---------------------------------------------------------------------------------------------------

def _schema_v(name: str) -> int | None:
    from . import schema
    data = schema.load(name)
    v = ((data.get("properties") or {}).get("v") or {}).get("const")
    if isinstance(v, int) and not isinstance(v, bool):
        return v
    return None


def _id_v(module: str) -> Callable[[], int]:
    def v() -> int:
        import importlib
        return int(ID_V.search(importlib.import_module(f"brain.{module}").ID).group(1))
    return v


def _const_v(module: str, name: str) -> Callable[[], int]:
    def v() -> int:
        import importlib
        return int(ID_V.search(getattr(importlib.import_module(f"brain.{module}"), name)).group(1))
    return v


def _schema_surface(name: str) -> Callable[[], object]:
    def s():
        from . import schema
        return _prose_free(schema.load(name))
    return s


def _store_schema():
    """The store schema brain init writes, read as the schema diff reads it (its placeholders left out)."""
    from . import schemadiff
    path = Path(__file__).resolve().parent / "templates" / "schemas" / "default.yaml"
    return schemadiff._load(path.name, path.read_text(encoding="utf-8"))


def _keys(module: str, *names: str) -> Callable[[], object]:
    def s():
        import importlib
        mod = importlib.import_module(f"brain.{module}")
        return {n: sorted(getattr(mod, n)) for n in names}
    return s


def _migrated(fmt: str) -> Callable[[], int]:
    def v() -> int:
        from . import migrations
        return migrations.BY_ID[fmt].known()
    return v


def _walk(parser: argparse.ArgumentParser) -> dict[str, list[str]]:
    """Each leaf of ``parser`` (``queue order``), its positionals (``<name>``) and its option strings; ``""`` for the
    top level. Help, defaults and choices are left out: the names are what a script types."""
    out: dict[str, list[str]] = {}

    def walk(p: argparse.ArgumentParser, path: str) -> None:
        names: list[str] = []
        for a in p._actions:
            if isinstance(a, argparse._SubParsersAction):
                for name, sp in a.choices.items():
                    walk(sp, f"{path} {name}".strip())
            elif isinstance(a, argparse._HelpAction):
                continue
            elif a.option_strings:
                names.extend(a.option_strings)
            else:
                names.append(f"<{a.dest}>")
        out[path] = sorted(names)

    walk(parser, "")
    return out


def cli_surface() -> dict[str, list[str]]:
    """``brain``'s commands, positionals and flags."""
    from . import cli
    return _walk(cli.build_parser())


class _Parsed(Exception):
    """Raised in place of parsing: the parser research_graph's main built, caught before it runs anything."""


def research_graph_surface() -> dict[str, list[str]]:
    """``research_graph``'s commands, positionals and flags: its main builds its parser inline, so the parser is
    taken at its ``parse_args`` call, before any command runs."""
    from research_graph import cli as rg
    got: list[argparse.ArgumentParser] = []
    parse = argparse.ArgumentParser.parse_args

    def take(self, *args, **kwargs):
        got.append(self)
        raise _Parsed

    argparse.ArgumentParser.parse_args = take
    try:
        rg.main([])
    except _Parsed:
        pass
    finally:
        argparse.ArgumentParser.parse_args = parse
    return _walk(got[0])


def graph_layers() -> dict[str, str]:
    """research_graph's layer catalogue: each layer's version and the digest of its file, so a layer changed without
    its version moving shows too."""
    from research_graph import layers, yamlio
    out = {}
    for name, layer in layers.catalogue().items():
        data = yamlio.loads((layers.LAYERS / f"{name}.yaml").read_text(encoding="utf-8"))
        out[name] = f"v{layer.version} {digest(data)}"
    return out


def _jsonld_v() -> int:
    from . import jsonld
    return jsonld.V


def _jsonld_surface() -> dict:
    """What a brain-graph-jsonld reader keeps reading (brain.jsonld): the format's name, its prefixes, fields, header
    type and the standard IRIs its types and edges take; a store's own types, edges and props are its data."""
    from . import jsonld
    return {"format": jsonld.FORMAT, "prefixes": jsonld.PREFIXES, "fields": jsonld.FIELDS, "aliases": jsonld.ALIASES,
            "header": jsonld.HEADER, "type_classes": jsonld.TYPE_CLASSES, "edge_iris": jsonld.EDGE_IRIS}


def _leftovers_surface() -> dict:
    """What a note's writer and a check's reader keep (brain.leftovers): the sections read, the id prefixes an unknown
    id is an error with, the points' kinds and the report's keys."""
    from . import leftovers
    return {"format": leftovers.FORMAT, "sections": list(leftovers.SECTIONS), "id_prefixes": list(leftovers.ID_PREFIXES),
            "kinds": list(leftovers.KINDS), "report": list(leftovers.REPORT_KEYS), "point": list(leftovers.POINT_KEYS)}


def _atlas_v() -> int:
    from . import atlas
    return atlas.ATLAS


def _atlas_surface() -> dict:
    """What a reader of brain graphs --atlas --json keeps reading (brain.atlas): its keys by object and its closed
    vocabularies, the layer files' included (research_graph.layers); a graph's own counts and names are its data."""
    from research_graph import layers

    from . import atlas
    return {**{k: list(v) for k, v in atlas.KEYS.items()}, "prefix": atlas.PREFIX,
            "typologies": list(layers.TYPOLOGIES), "roles": list(layers.ROLES),
            "specialities": list(layers.SPECIALITIES)}


def _lens_v() -> int:
    from . import lensgraph
    return lensgraph.V


def _lens_surface() -> dict:
    """What a brain-graph-lens reader keeps reading (brain.lensgraph): the format's name, the node label, the backend,
    the properties a node's fields become, the names a prop steps aside for, and the freshness' source; a store's own
    types, edges and props are its data."""
    from . import lensgraph
    return {"format": lensgraph.FORMAT, "label": lensgraph.LABEL, "backend": lensgraph.BACKEND,
            "fields": lensgraph.FIELDS, "reserved": sorted(lensgraph.RESERVED),
            "freshness_source": lensgraph.FRESHNESS_SOURCE}


def _log_fragment_v() -> int:
    from research_graph import fragments
    return fragments.FORMAT


def _log_fragment_surface() -> dict:
    """What a log fragment's reader keeps reading (research_graph.fragments): its front matter's keys, its kinds, the
    rule for an unknown key or a newer format, and its id's form."""
    from research_graph import fragments
    return {"keys": list(fragments.KEYS), "kinds": list(fragments.KINDS), "advisory": list(fragments.ADVISORY),
            "name": fragments.NAME_RE.pattern}


def _none() -> None:
    return None


def _schema_contract(name: str, kind: str, where: str) -> Contract:
    return Contract(name, kind, where, lambda: _schema_v(name), _schema_surface(name), f"schemas/{name}.schema.json")


def _registry() -> tuple[Contract, ...]:
    from . import migrations
    out = [
        _schema_contract("ddr", "format", "records/ddr/<id>.yaml"),
        _schema_contract("sr", "format", "records/sr/<yyyy-mm>/<id>.yaml"),
        _schema_contract("ar", "format", "records/ar/<yyyy-mm>.jsonl"),
        _schema_contract("event", "format", "the ledger's event lines"),
        _schema_contract("config", "format", "config.json"),
        _schema_contract("members", "format", "members.yaml"),
        _schema_contract("readme", "format", "readme.yaml"),
        _schema_contract("standards", "format", "a standards catalog"),
        _schema_contract("modules", "format", "modules.yaml"),
        _schema_contract("permissions", "format", "permissions.yaml"),
        _schema_contract("reference", "format", "docs/reference.yaml"),
        _schema_contract("notes", "format", "a note's front matter"),
        _schema_contract("personas", "format", "personas.yaml"),
        _schema_contract("focus", "format", "<BRAIN_HOME>/ledger/focus/<yyyy-mm>.jsonl"),
        _schema_contract("sample", "format", "brain sample's lines (--out FILE)"),
        _schema_contract("msg", "format", "a message line, streams/msg/<writer>.jsonl on a machine's branch "
                         "machines/<machine> (brain.msg/v1)"),
        Contract("docgraph", "format", "a documentation graph (docgraph/v<N>)", _id_v("docgraph"),
                 _schema_surface("docgraph"), "schemas/docgraph.schema.json"),
        Contract("catalogue", "format", "a module catalogue (catalogue/v<N>)", _id_v("catalogue"),
                 _schema_surface("catalogue"), "schemas/catalogue.schema.json"),
        _schema_contract("queue", "output", "brain queue --json"),
        Contract("brain-api", "interface", "brain serve's HTTP read API: its paths, envelope and error (brain-api/v<N>)",
                 _const_v("readapi", "API"), _schema_surface("brain-api"), "schemas/brain-api.schema.json"),
        _schema_contract("workspace", "format", "<BRAIN_HOME>/cache/workspace/<project>[--<item>].json and brain "
                         "workspace explain --json"),
        Contract("status", "output", "brain doctor --json (brain.status/v<N>)", _const_v("probe", "SCHEMA"),
                 _schema_surface("status"), "schemas/status.schema.json"),
        Contract("store-schema", "format", "a graph store's schema.yaml (as brain init writes it)", _none,
                 _store_schema, "templates/schemas/default.yaml"),
        Contract("projects", "format", "projects.yaml", _none, _keys("projects", "KEYS", "REPO_KEYS")),
        Contract("template", "format", "a template's template.yaml", _none, _keys("init", "TEMPLATE_KEYS")),
        Contract("hook-budget-mark", "interface", "<BRAIN_HOME>/budget/<session>.mark", _const_v("budget", "MARK_FORMAT"),
                 lambda: _const_line("budget", "MARK_FORMAT")),
        Contract("hook-announce-mark", "interface", "<BRAIN_HOME>/announce/<session>.mark",
                 _const_v("midsession", "MARK_FORMAT"), lambda: _const_line("midsession", "MARK_FORMAT")),
        Contract("hook-node-clis", "interface", "<BRAIN_HOME>/cache/node-clis.txt",
                 _const_v("guards", "NODE_CLI_FORMAT"), lambda: _const_line("guards", "NODE_CLI_FORMAT")),
        Contract("hook-contract", "interface", "plugins/<plugin>/hooks/contract.txt",
                 _const_v("render", "HOOK_CONTRACT_FORMAT"), lambda: _const_line("render", "HOOK_CONTRACT_FORMAT")),
        Contract("cli", "interface", "brain's commands, their positionals and flags", _none, cli_surface),
        Contract("research-graph-cli", "interface", "research_graph's commands, their positionals and flags", _none,
                 research_graph_surface),
        Contract("graph-layers", "format", "research_graph's layer catalogue (templates/layers/<name>.yaml, each "
                 "with its version)", _none, graph_layers),
        Contract("graph-jsonld", "format", "brain graph export --format jsonld's document (brain-graph-jsonld, its "
                 "header's brain:v)", _jsonld_v, _jsonld_surface),
        Contract("leftovers", "format", "a note's left sections (## Left, Not done, Follow-up, For whoever continues) "
                 "and brain leftovers check --json (leftovers/v<N>)", _const_v("leftovers", "FORMAT"),
                 _leftovers_surface),
        Contract("graph-lens", "format", "brain graph export --format lens's document (brain-graph-lens, its meta.v)",
                 _lens_v, _lens_surface),
        Contract("log-fragment", "format", "a journal's or a decision log's fragment, notes/<log>/<id>.md (its front "
                 "matter's format)", _log_fragment_v, _log_fragment_surface),
        Contract("graphs-atlas", "output", "brain graphs --atlas --json: the atlas's keys beside brain graphs --json "
                 "v 1's (its atlas key)", _atlas_v, _atlas_surface),
    ]
    for f in migrations.FORMATS:
        if f.id != "config":   # config.json is the config schema's contract above
            out.append(Contract(f"state-{f.id}", "format", f.where(), _migrated(f.id),
                                lambda f=f: {"path": f.path, "reads": sorted(f.reads)}))
    return tuple(out)


def _const_line(module: str, name: str) -> str:
    import importlib
    return getattr(importlib.import_module(f"brain.{module}"), name)


_CACHE: list[tuple[Contract, ...]] = []


def registry() -> tuple[Contract, ...]:
    """Every public contract, in a stable order (built once: its sources import the engine's modules)."""
    if not _CACHE:
        _CACHE.append(_registry())
    return _CACHE[0]


def by_id() -> dict[str, Contract]:
    return {c.id: c for c in registry()}


# --- the lock -------------------------------------------------------------------------------------------------------

def lock() -> dict:
    """The lock as this engine's code gives it: each contract's kind, where, version, schema and digest."""
    return {"v": LOCK_V, "contracts": {c.id: c.row() for c in registry()}}


def lock_text(data: dict | None = None) -> str:
    return json.dumps(lock() if data is None else data, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def read_lock(text: str | None) -> dict | None:
    """A lock's text as a dict; None for no lock (a tree before the registry) or one that does not parse."""
    if not text:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return data if isinstance(data, dict) and isinstance(data.get("contracts"), dict) else None


def stale(path: Path = LOCK) -> list[str]:
    """The contracts whose lock entry the code no longer matches (``brain contracts --write`` rewrites it)."""
    have = (read_lock(path.read_text(encoding="utf-8")) if path.is_file() else None) or {"contracts": {}}
    want = lock()["contracts"]
    ids = sorted(set(have["contracts"]) | set(want))
    return [i for i in ids if have["contracts"].get(i) != want.get(i)]


# --- the check ------------------------------------------------------------------------------------------------------

@dataclass
class Change:
    id: str
    change: str                    # added, changed, removed
    v: tuple[int | None, int | None]
    resolved: str = ""
    need: str = ""
    detail: list[str] = field(default_factory=list)

    def row(self) -> dict:
        return {"id": self.id, "change": self.change, "v": list(self.v), "resolved": self.resolved,
                "need": self.need, "detail": self.detail}


def detail(a: dict | None, b: dict | None) -> list[str]:
    """What moved in a changed contract: the keys of its shown surface removed, added or changed; its schema file."""
    a, b = a or {}, b or {}
    if a.get("schema") or b.get("schema"):
        return [f"{b.get('schema') or a.get('schema')} changed: brain schema diff says what it narrows"]
    sa, sb = a.get("surface"), b.get("surface")
    if isinstance(sa, dict) and isinstance(sb, dict):
        out = [f"removed {k!r}" for k in sorted(set(sa) - set(sb))]
        out += [f"added {k!r}" for k in sorted(set(sb) - set(sa))]
        return out + [f"changed {k!r}: {sa[k]} -> {sb[k]}" for k in sorted(set(sa) & set(sb)) if sa[k] != sb[k]]
    return [f"{sa!r} -> {sb!r}"] if sa != sb else []


def lines(body: str) -> dict[str, list[tuple[int | None, str]]]:
    """The Contract: lines of a PR body and commit messages: {contract id: [(the version it names, its ADR)]}."""
    out: dict[str, list[tuple[int | None, str]]] = {}
    for m in CONTRACT.finditer(body or ""):
        out.setdefault(m.group(1).lower(), []).append((int(m.group(2)) if m.group(2) else None, m.group(3)))
    return out


def _version(entry: dict | None) -> int | None:
    v = (entry or {}).get("v")
    return v if isinstance(v, int) and not isinstance(v, bool) else None


JUDGED = ("kind", "v", "schema", "digest")


def _judged(entry: dict | None) -> tuple | None:
    return None if entry is None else tuple(entry.get(k) for k in JUDGED)


def check(before: dict | None, after: dict | None, body: str) -> list[Change]:
    """Each contract the change adds, changes or removes between two locks, resolved or not by its Contract: line
    (module docstring). ``before`` None (no lock at the base): nothing to judge."""
    if before is None or after is None:
        return []
    old, new = before.get("contracts") or {}, after.get("contracts") or {}
    said = lines(body)
    out = []
    for cid in sorted(set(old) | set(new)):
        a, b = old.get(cid), new.get(cid)
        if _judged(a) == _judged(b):   # where is prose: rewording it changes no reader
            continue
        c = Change(cid, "added" if a is None else "removed" if b is None else "changed", (_version(a), _version(b)),
                   detail=detail(a, b) if a and b else [])
        if None not in c.v and c.v[1] < c.v[0]:
            c.need = f"v{c.v[0]} -> v{c.v[1]}: a contract's version never goes down"
            out.append(c)
            continue
        want = c.v[1]
        for v, adr in said.get(cid, []):
            if ADR_ID.match(adr) and v == want:
                c.resolved = f"Contract: {cid}{f' v{v}' if v is not None else ''} {adr}"
                break
        if not c.resolved:
            c.need = (f"needs a 'Contract: {cid} v{want} adr-<id>' line" if want is not None
                      else f"needs a 'Contract: {cid} adr-<id>' line")
        out.append(c)
    return out

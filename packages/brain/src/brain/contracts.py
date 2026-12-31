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

**The lock** (the folder ``contracts.lock/`` beside this module, written by ``brain contracts --write`` and never by
hand; lock v2, wi-brain-engine-hot-files) holds one file per contract, ``<id>.json``: its kind, where, version and
schema file, and, for a contract with no schema file, its surface (the keys a loader knows, a format's line); a split
surface (the CLIs') lives in ``<id>/<part>.json``, one file per top-level command. No digest is stored: a schema's is
computed from the schema file of the same tree (its prose left out: ``description``, ``title``, ``$comment``,
``examples``), a surface's from the surface itself; so two PRs that change different contracts, or different commands
of the CLI, write different files and git merges them. ``_lock.json`` carries the layout's ``v``: a reader refuses a
newer one, never guesses it; an entry it does not know is a contract like any other (added or removed), an entry's key
it does not know is left out of the judgement. The single file of lock v1 (``contracts.lock.json``) is still read, at
a ``REF`` before the move, and ``--write`` removes it. ``tests/test_contracts.py`` refuses a lock that the code no
longer matches, so a change to a contract shows in a PR as a change of the lock or of the schema file.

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

PKG = Path(__file__).resolve().parent
PKG_PATH = "packages/brain/src/brain"   # the brain package's path in the engine's repo, where the check reads it
LOCK = PKG / "contracts.lock"          # lock v2: a folder, one file per contract
LOCK_PATH = f"{PKG_PATH}/contracts.lock"
LEGACY = PKG / "contracts.lock.json"   # lock v1: one file, read at a REF before v2, removed by --write
LEGACY_PATH = f"{PKG_PATH}/contracts.lock.json"
LOCK_V = 2
HEADER = "_lock.json"                  # the folder's own file: the layout's v
ROOT_PART = "_root"                    # a split surface's part for its "" key (the top level's flags)
ENTRY = re.compile(r"^[a-z0-9][\w.-]*$")   # a contract id, an entry file's stem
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
    split: bool = False   # its surface kept in one file per top-level key (the CLIs: one per command)

    def row(self) -> dict:
        """Its lock entry as the check judges it; a contract with no schema file keeps its surface too, as it is
        (lists stay lists: lossless), so a PR's diff of the lock names the flag or the key that moved (a schema's own
        diff shows a schema's). The digest is never stored (lock v2): a schema's is its prose-free content's, a
        surface's the surface's own, as lock v1 digested it; both computed alike from a tree's files by
        :func:`read_tree`."""
        surface = self.surface()
        out = {"kind": self.kind, "where": self.where, "v": self.version(), "schema": self.schema,
               "digest": digest(surface)}
        if not self.schema:
            out["surface"] = json.loads(json.dumps(surface))   # as a file gives it back: tuples are lists
        if self.split:
            out["split"] = True
        return out


def shown(surface):
    """A surface as a person reads it: a mapping of lists as one line per key (``queue``: ``--all --json``); lock v1
    stored it so, and the check's detail prints it so. Lossy (an item holding a space), so never digested."""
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


def _graphs_search_v() -> int:
    from . import graphsearch
    return graphsearch.V


def _graphs_search_surface() -> dict:
    """What a reader of brain graphs search --json keeps reading (brain.graphsearch): its keys by object and its
    engines; the hits themselves are the stores' data."""
    from . import graphsearch
    return {**{k: list(v) for k, v in graphsearch.KEYS.items()}, "engines": list(graphsearch.ENGINES)}


def _entries_v() -> int:
    from . import hubentries
    return hubentries.V


def _entries_surface() -> dict:
    """What a reader of brain modules --entries --json keeps reading (brain.hubentries): the document's and an
    entry's keys; the addresses are the registry's data."""
    from . import hubentries
    return {k: list(v) for k, v in hubentries.KEYS.items()}


def _owner_v() -> int:
    from . import owner
    return owner.V


def _owner_surface() -> dict:
    """What a reader of brain owner sections --json, and of the owner's files, keeps reading (brain.owner): the keys,
    the reaches, each field's class and reach, the dossier's reach, each section's floor and Anthropos extension. The
    values are the vocabulary itself, frozen: a floor lowered, a reach widened or a section renamed shows here. A title
    is prose, left out."""
    from . import owner
    return {**{f"keys.{k}": list(v) for k, v in owner.KEYS.items()}, "reaches": list(owner.REACHES),
            "fields": {k: list(v) for k, v in owner.FIELDS.items()},
            "dossier": {"reach": owner.DOSSIER_REACH},
            "sections": {s.id: [s.floor, s.anthropos or None] for s in owner.SECTIONS}}


def _allow_v() -> int:
    from . import accountlift
    return accountlift.V


def _allow_surface() -> dict:
    """What another machine's reader of a brain.allow/v1 line keeps reading (brain.accountlift): its keys, the checks
    it may name, the keys of each allow of a check, its signature's namespace."""
    from . import accountlift, governor
    return {"keys": list(accountlift.FIELDS), "kind": accountlift.KIND, "checks": list(governor.ACCOUNT),
            "lift_keys": list(accountlift.LIFT_FIELDS), "namespace": accountlift.NAMESPACE}


def _courier_v() -> int:
    from . import courier
    return courier.V


def _courier_surface() -> dict:
    """What a writer of a brain.courier/v1 file (a Claude project's script) keeps writing (brain.courier): the keys of
    its first line, their kinds, its recipients' kinds."""
    from . import courier
    return {"keys": list(courier.FIELDS), "kinds": list(courier.KINDS), "to_kinds": list(courier.TO_KINDS), "from": list(courier.FROM),
            "head": courier.HEAD.pattern}


def _cloud_v() -> int:
    from . import cloud
    return cloud.V


def _cloud_layout_surface() -> dict:
    """What the owner of a branch of Claude projects keeps writing in its format.json (brain.cloud-projects/v1)."""
    from . import cloud
    return {"keys": list(cloud.LAYOUT_KEYS), "fields": list(cloud.FIELDS), "sentences": list(cloud.SENTENCES)}


def _cloud_closing_surface() -> dict:
    """What a Claude project keeps writing in its closing.json (brain.closing/v1): its keys, its states."""
    from . import cloud
    return {"keys": list(cloud.CLOSING_KEYS), "states": list(cloud.STATES)}


def _next_all_surface() -> dict:
    """What a reader of brain next --all --json keeps reading (brain.backlog): its keys by object, the states and the
    bands of what an item frees; the projects and the items are the stores' data."""
    from . import backlog
    return {k: list(v) for k, v in backlog.KEYS.items()}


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
        _schema_contract("loops", "format", "loops.yaml (brain.loops)"),
        _schema_contract("shift", "format", "a shift's data: its sheet's front matter, or a .yaml file beside a frozen "
                         "sheet (brain.shiftsheet)"),
        _schema_contract("owner-card", "format", "notes/owner/card.yaml, the owner's card (brain.owner)"),
        _schema_contract("owner-dossier", "format", "notes/owner/dossier/<section>.yaml, a section of the owner's "
                         "dossier (brain.owner)"),
        Contract("owner-sections", "output", "brain owner sections --json: the dossier's frozen section ids with their "
                 "floor and their Anthropos extension, the card's fields with their class and reach, the dossier's "
                 "reach (its v)",
                 _owner_v, _owner_surface),
        _schema_contract("permissions", "format", "permissions.yaml"),
        _schema_contract("reference", "format", "docs/reference.yaml"),
        _schema_contract("notes", "format", "a note's front matter"),
        _schema_contract("personas", "format", "personas.yaml"),
        _schema_contract("focus", "format", "<BRAIN_HOME>/ledger/focus/<yyyy-mm>.jsonl"),
        _schema_contract("ack", "format", "<BRAIN_HOME>/ledger/acks-<yyyy-mm>.jsonl (brain.acks)"),
        _schema_contract("sample", "format", "brain sample's lines (--out FILE) and the machine's history, "
                         "<BRAIN_HOME>/ledger/machine-<yyyy-mm-dd>.jsonl (brain.sampletick)"),
        _schema_contract("sample-hour", "format", "<BRAIN_HOME>/ledger/machine-hours-<yyyy-mm>.jsonl "
                         "(brain.sampletick)"),
        _schema_contract("msg", "format", "a message line, streams/msg/<writer>.jsonl on a machine's branch "
                         "machines/<machine> (brain.msg/v1)"),
        Contract("allow-line", "format", "a line of the account's lift of the usage guard, streams/allow/owner.jsonl "
                 "on a machine's branch machines/<machine> (brain.allow/v1)", _allow_v, _allow_surface),
        Contract("blob-pointer", "format", "a big file's pointer, a tracked *.blob.yaml, and the mark of its remote "
                 "(brain.blob)", _blob_v, _blob_surface),
        Contract("courier", "format", "a message of the courier, <folder>/messages/<id>.md on the branch config.json "
                 "coordination.courier names (brain.courier/v1)", _courier_v, _courier_surface),
        Contract("cloud-projects", "format", "how the Claude projects' notes are written, <projects>/format.json on the "
                 "courier's branch (brain.cloud-projects/v1)", _cloud_v, _cloud_layout_surface),
        Contract("cloud-closing", "format", "a Claude project's closing record, <projects>/<project>/closing.json on the "
                 "courier's branch (brain.closing/v1)", _cloud_v, _cloud_closing_surface),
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
        Contract("projects", "format", "projects.yaml", _none,
                 _keys("projects", "KEYS", "REPO_KEYS", "PERIMETERS", "DISTRIBUTIONS")),
        Contract("stacks", "format", "projects.yaml's stacks: (or a project's stacks file): a stack's keys", _none,
                 _keys("stacks", "KEYS", "TIER_KEYS")),
        Contract("template", "format", "a template's template.yaml", _none, _keys("init", "TEMPLATE_KEYS")),
        Contract("hook-budget-mark", "interface", "<BRAIN_HOME>/budget/<session>.mark", _const_v("budget", "MARK_FORMAT"),
                 lambda: _const_line("budget", "MARK_FORMAT")),
        Contract("hook-announce-mark", "interface", "<BRAIN_HOME>/announce/<session>.mark",
                 _const_v("midsession", "MARK_FORMAT"), lambda: _const_line("midsession", "MARK_FORMAT")),
        Contract("hook-node-clis", "interface", "<BRAIN_HOME>/cache/node-clis.txt",
                 _const_v("guards", "NODE_CLI_FORMAT"), lambda: _const_line("guards", "NODE_CLI_FORMAT")),
        Contract("hook-contract", "interface", "plugins/<plugin>/hooks/contract.txt",
                 _const_v("render", "HOOK_CONTRACT_FORMAT"), lambda: _const_line("render", "HOOK_CONTRACT_FORMAT")),
        Contract("cli", "interface", "brain's commands, their positionals and flags", _none, cli_surface,
                 split=True),
        Contract("research-graph-cli", "interface", "research_graph's commands, their positionals and flags", _none,
                 research_graph_surface, split=True),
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
        Contract("graphs-search", "output", "brain graphs search --json: the hits, the stores searched and those left "
                 "out (its v)", _graphs_search_v, _graphs_search_surface),
        Contract("modules-entries", "output", "brain modules --entries --json: the pages of the registry's "
                 "realisations (its v)", _entries_v, _entries_surface),
        Contract("next-all", "output", "brain next --all --json and --scope REF --json: every project's row and the "
                 "open items in one order (next-all/v<N>)", _const_v("backlog", "FORMAT"), _next_all_surface),
        _schema_contract("lifecycle-report", "format", "a brick's lifecycle report (lifecycle.report/v<N>): the one "
                         "document a verb prints when asked for JSON; the engine's: brain release verify --json"),
        _schema_contract("tenant-export", "format", "a tenant's export, the file a mount's tenant: {export: ...} names "
                         "(docs/tenant-export.md)"),
        _schema_contract("machines", "output", "brain machines --json: the machines the read projects declare, by a "
                         "closed list of fields (machines/v<N>)"),
        _schema_contract("stack-health", "output", "brain health --json: the state of each stack read"),
    ]
    for f in migrations.FORMATS:
        if f.id != "config":   # config.json is the config schema's contract above
            out.append(Contract(f"state-{f.id}", "format", f.where(), _migrated(f.id),
                                lambda f=f: {"path": f.path, "reads": sorted(f.reads)}))
    return tuple(out)


def _blob_v() -> int:
    from . import blob
    return blob.POINTER_V


def _blob_surface() -> dict:
    from . import blob
    return {"keys": list(blob.POINTER_KEYS), "suffix": blob.SUFFIX, "backend": blob.BACKEND, "mark": blob.MARK}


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

class LockError(ValueError):
    """A lock that cannot be judged: a newer layout than this engine's, an entry that is not a JSON object, a key
    given in two parts of a split surface."""


def lock() -> dict:
    """The lock as this engine's code gives it, as the check judges it: each contract's kind, where, version, schema
    and digest (and its surface, for one with no schema file)."""
    return {"v": LOCK_V, "contracts": {c.id: c.row() for c in registry()}}


def _json(data) -> str:
    return json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def _part(key: str) -> str:
    """The part of a split surface a key is kept in: its first word (``graph export``: ``graph``), ``_root`` for
    the top level."""
    return key.split(" ", 1)[0] or ROOT_PART


def files(data: dict | None = None) -> dict[str, str]:
    """The lock folder's files, by their path in it, as ``brain contracts --write`` writes them: ``_lock.json``, one
    ``<id>.json`` per contract (no digest: :meth:`Contract.row`), a split surface's parts in ``<id>/<part>.json``."""
    data = lock() if data is None else data
    out = {HEADER: _json({"v": LOCK_V})}
    for cid, e in data["contracts"].items():
        entry = {k: e.get(k) for k in ("kind", "where", "v", "schema")}
        surface = e.get("surface")
        if e.get("split") and isinstance(surface, dict):
            entry["split"] = True
            parts: dict[str, dict] = {}
            for key, value in surface.items():
                parts.setdefault(_part(key), {})[key] = value
            for name, part in parts.items():
                out[f"{cid}/{name}.json"] = _json(part)
        elif not e.get("schema"):
            entry["surface"] = surface
        out[f"{cid}.json"] = _json(entry)
    return out


def schema_digest(schema: str, text: str | None) -> str:
    """A schema file's digest as :meth:`Contract.row` computes it from the code: its content without its prose (a
    store schema as the schema diff reads it, placeholders left out). A lock entry whose schema file is missing from
    its tree, or does not parse, raises :class:`LockError`: such a lock cannot be judged, and a digest left empty on
    both sides would hide the change."""
    if text is None:
        raise LockError(f"{schema}: the lock names it and the tree holds no such file")
    import yaml   # the store schema's reader raises its errors
    try:
        if schema.endswith(".json"):
            return digest(_prose_free(json.loads(text)))
        from . import schemadiff
        return digest(schemadiff._load(Path(schema).name, text))
    except (ValueError, yaml.YAMLError) as exc:   # JSON's and YAML's parse errors (json.JSONDecodeError is a ValueError)
        raise LockError(f"{schema} does not parse: {str(exc).splitlines()[0] if str(exc) else type(exc).__name__}") \
            from None


def _split_surface(stem: str, names: list[str], get: Callable[[str], str | None]) -> dict:
    """A split surface, from its parts ``<stem>/<part>.json``; a key in two parts raises :class:`LockError`."""
    surface: dict = {}
    for part in names:
        if not (part.startswith(f"{stem}/") and part.count("/") == 1 and part.endswith(".json")):
            continue
        for key, value in _object(get(part), part).items():
            if key in surface:
                raise LockError(f"{part}: {key!r} is in another part of {stem} too")
            surface[key] = value
    return surface


def _entry(stem: str, names: list[str], get: Callable[[str], str | None],
           schema_text: Callable[[str], str | None]) -> dict:
    """One entry as the check judges it: its known keys (an unknown one left out), its surface, its digest."""
    e = _object(get(f"{stem}.json"), f"{stem}.json")
    row = {k: e.get(k) for k in ("kind", "where", "v", "schema")}
    if e.get("split") is True:
        row["split"] = True
        row["surface"] = _split_surface(stem, names, get)
    elif "surface" in e:
        row["surface"] = e["surface"]
    row["digest"] = (schema_digest(row["schema"], schema_text(row["schema"])) if row.get("schema")
                     else digest(row.get("surface")))
    return row


def _header_v(get: Callable[[str], str | None], names: list[str]) -> int:
    """The layout's v, from ``_lock.json``: one this engine can judge, else :class:`LockError`."""
    if HEADER not in names:
        raise LockError(f"no {HEADER} in the lock folder")
    v = _object(get(HEADER), HEADER).get("v")
    if not isinstance(v, int) or isinstance(v, bool) or v < 2:
        raise LockError(f"{HEADER}: v {v!r} is not a lock folder's (2 or above)")
    if v > LOCK_V:
        raise LockError(f"a lock v{v}, newer than this engine's v{LOCK_V}: upgrade brain to judge it")
    return v


def read_tree(names: list[str], get: Callable[[str], str | None],
              schema_text: Callable[[str], str | None]) -> dict:
    """A lock v2 as the check judges it, from a tree's files: ``names`` the paths in the lock folder, ``get`` a
    file's text by that path, ``schema_text`` a schema file's text by its path in the brain package. A digest is
    computed, never read (:meth:`Contract.row`). A layout newer than :data:`LOCK_V`, an entry that is not a JSON
    object, a key in two parts of a split surface, or a schema file missing or not parsing raises
    :class:`LockError`; a file that is not an entry (not JSON, a folder no split entry names) and an entry's key this
    engine does not know are left out."""
    names = sorted({n.replace("\\", "/") for n in names})
    v = _header_v(get, names)
    stems = [n[:-5] for n in names if "/" not in n and n.endswith(".json") and n != HEADER and ENTRY.match(n[:-5])]
    return {"v": v, "contracts": {stem: _entry(stem, names, get, schema_text) for stem in stems}}


def _object(text: str | None, name: str) -> dict:
    try:
        data = json.loads(text or "")
    except ValueError:
        raise LockError(f"{name} is not JSON") from None
    if not isinstance(data, dict):
        raise LockError(f"{name} is not a JSON object")
    return data


def read_folder(folder: Path = LOCK) -> dict:
    """The lock folder of a working tree, read as :func:`read_tree` reads one (its schemas the tree's own)."""
    names = [p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()]
    pkg = folder.parent

    def get(name: str) -> str | None:
        return (folder / name).read_text(encoding="utf-8")

    def schema_text(schema: str) -> str | None:
        p = pkg / schema
        return p.read_text(encoding="utf-8") if p.is_file() else None

    return read_tree(names, get, schema_text)


def read_lock(text: str | None) -> dict | None:
    """A lock v1's text (the single ``contracts.lock.json``) as the check judges a lock: None for no lock (a tree
    before the registry) or one that does not parse. Its stored digests are kept: lock v1 digested a schema and a
    surface as lock v2 computes them (the surface as the code gives it, not as v1 showed it), so the two compare."""
    if not text:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not (isinstance(data, dict) and isinstance(data.get("contracts"), dict)):
        return None
    out = {}
    for cid, e in data["contracts"].items():
        if not isinstance(e, dict):
            continue
        out[cid] = dict(e)
    return {"v": data.get("v"), "contracts": out}


def _owner(name: str) -> str:
    """The contract a lock file belongs to (``cli/graph.json``: cli); the header's is the lock's own."""
    return "(lock)" if name == HEADER else name.split("/", 1)[0].removesuffix(".json")


def _present(folder: Path) -> dict[str, str]:
    """The lock files a folder holds: its JSON files, at its top and one level down."""
    if not folder.is_dir():
        return {}
    return {p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8")
            for p in folder.rglob("*.json") if p.is_file() and len(p.relative_to(folder).parts) <= 2}


def stale(folder: Path = LOCK) -> list[str]:
    """The contracts whose lock files the code no longer gives byte for byte (``brain contracts --write`` rewrites
    them): an entry or a part changed, missing or left over; ``(lock)`` for the header; the lock v1's file beside the
    folder too, by its name, until ``--write`` removes it."""
    want, have = files(), _present(folder)
    out = {_owner(n) for n in set(want) | set(have) if want.get(n) != have.get(n)}
    if (folder.parent / LEGACY.name).is_file():
        out.add(LEGACY.name)
    return sorted(out)


def write(folder: Path = LOCK) -> list[str]:
    """Write the lock folder from the code (lock v2), remove the files no contract gives any more, and the lock v1's
    file beside it (the migration); return the paths changed, in the folder (the old file by its name)."""
    want, have = files(), _present(folder)
    changed = []
    for name, text in want.items():
        if have.get(name) != text:
            p = folder / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8", newline="\n")
            changed.append(name)
    for name in sorted(set(have) - set(want)):
        (folder / name).unlink()
        changed.append(name)
    for d in sorted((p for p in folder.iterdir() if p.is_dir()), reverse=True):
        if not any(d.iterdir()):
            d.rmdir()
    legacy = folder.parent / LEGACY.name
    if legacy.is_file():
        legacy.unlink()
        changed.append(LEGACY.name)
    return changed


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
    """What moved in a changed contract: the keys of its surface removed, added or changed, each shown as a line
    (:func:`shown`: a lock v1's surface and a lock v2's compare alike); its schema file."""
    a, b = a or {}, b or {}
    if a.get("schema") or b.get("schema"):
        return [f"{b.get('schema') or a.get('schema')} changed: brain schema diff says what it narrows"]
    sa, sb = shown(a.get("surface")), shown(b.get("surface"))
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

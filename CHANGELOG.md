# Changelog — research-graph

The repo's two distributions share one tag series: a tag `vX.Y.Z` is both `research-graph` X.Y.Z and `brain` X.Y.Z
(`packages/brain/CHANGELOG.md` for the brain command).

## 0.14.0 — 2026-12-29

### Fixes

- `sync` writes a decision that a later one supersedes (a `supersedes` edge to it) with the status `superseded`, or
  `retired` in a store whose schema has only that word for an ADR, instead of `active`; one with neither word keeps
  `active`. The next `sync --write` marks the old ones (`wi-brain-adr-reverses-status`).
- A snapshot is not kept when a folder of the store could not be listed for an instant while it was built
  (`snapshots.listing`), and the one of a loaded store no longer has networkx's version in its file name: another
  version writes over it, and a store sealed since removes it (`wi-brain-read-snapshot-lows`).

## 0.13.1 — 2026-12-26

- No change in `research-graph`: the version moves with the shared tag.

## 0.13.0 — 2026-12-25

### Fixes

- `research_graph.yamlio.loads` can read a date that does not exist as its text (`bad_dates_as_text`), for `brain
  merge-check`; every other reader refuses it as before (`wi-brain-merge-check-both-lows`).

## 0.12.1 — 2026-12-23

### Added

- `loader.load_lenient`, `left_out` and `left_out_note`: a store read without the edges whose end is in no store, listed.
  `items`, `item`, `closed`, `events`, `asof`, `roadmap` and `pending` read so and say it on stderr; `load_store`,
  `check`, `priorities` and what writes a file (`roadmap --write`, `kanban --write`) refuse such a store as before
  (`wi-brain-reads-skip-broken-edge`).

### Fixes

- `sync` keeps a decision's title whole in `_generated_decisions.yaml` (it was cut at 90 characters, often mid-sentence)
  and escapes a backslash in it: the next `sync --write` rewrites the long titles once
  (`wi-brain-graph-reads-small-gaps`).

## 0.12.0 — 2026-12-15

### Added

- Each layer of the catalogue says what it is for the graph atlas: `typology`, `role` and `speciality` (the five
  specialities: development, decisions, operations, research, knowledge), optional keys of a layer file whose
  vocabularies `research_graph.layers.TYPOLOGIES`, `ROLES` and `SPECIALITIES` hold, each closed with `other`; a word
  outside them is read, never refused. `research_graph layers [--json]` and `layers show` print them
  (`wi-brain-graph-atlas-registry`).
- A layer file may say when each of its node types joined it: `since: {Type: N}`, a version from 1 to the layer's
  own (a type it does not name joined at version 1). A store whose layer holds the types of an older version is that
  layer at that version: `research_graph layers add` of a layer that requires it adds it beside it, recording the
  version it holds, `layers upgrade` says « v1 by its types » and grows it, and `layers --json`'s `store` carries each
  present layer's `versions`. A layer to add whose edges name a type of a later version the store lacks is refused
  with the upgrade to run first. The catalogue's `decisions` says `since: {Assumption: 2}`: a store as 0.7.1 wrote it
  (decisions at v1) takes `settings` without a rename (`wi-brain-graph-layer-type-versions`).
- `research_graph layers --by-speciality [--json]`: the catalogue grouped by the speciality each layer serves
  (development, decisions, operations, research, knowledge, in that order; a word outside them as written, sorted;
  then the layers that say none); `--json` adds `by_speciality`, a list of `{speciality, layers}`, beside the
  unchanged `layers` rows. `research_graph.layers.speciality_groups` is the grouping both commands share. The docs
  call the package the graph engine (research_graph); its name and command are unchanged (`wi-brain-graph-specialities`).
- The YAML memo of `research_graph.yamlio` may live on disk, across processes, within `yamlio.disk_cache(DIR,
  allow)`: a file a process has not parsed yet is read back from its entry when that entry was made from the same
  path, size and modification time by the same parser (layout version, loader, PyYAML's and research-graph's
  versions; a racy write checked against the text's digest, as in memory), else parsed and its entry written whole.
  Only a file `allow` accepts goes to disk; a refused one (or one `allow` raises on) stays in memory and its old entry
  is removed. Entries are read back by an unpickler that builds the types of a safe YAML load and refuses any other
  class; a cache that cannot be read or written is skipped; each process's first write sweeps the folder (entries
  older than 30 days, then the oldest past `DISK_MAX_BYTES`, 256 MiB); `RESEARCH_GRAPH_YAML_CACHE=0` turns it off
  (`wi-brain-perf-budgets`).
- `research_graph.snapshots`: what a read builds from a store, kept across processes within `disk_index(DIR,
  allow)`, valid while its sources' stamp (each folder's names, sizes and modification times, by one `os.scandir`) is
  unchanged: `load_store` with the store's own schema reads its graph from one file instead of every node and edge
  file (one file per item or a few large ones alike). A source younger than 2 s is never snapshotted; a result whose
  sources changed while it was built is not written; a snapshot is read back by the YAML cache's restricted
  unpickler (a graph kept as its plain maps), and only for sources `allow` accepts: a refused one keeps the result in
  memory and removes its old snapshot. `RESEARCH_GRAPH_YAML_CACHE=0` turns it off (`wi-brain-perf-budgets`).
- A registry project says whom it mainly serves and who uses it: `perimeter` (life, career, enterprise, institution,
  gov, foundation) and `distribution` (own, distributed) on a project's entry of `projects.yaml`, a read-only one too,
  and on a container of `scopes.yaml` as the default of its subtree; a project without its own value carries the
  nearest one along its scope chain, its own value winning. `brain check --all` refuses a value that is not a word and
  names an unknown one (a note; strict, CI: an error), which readers keep as written. `brain projects --json` and
  `brain scopes --json` carry each entry's `perimeter`, `perimeter_effective` and `perimeter_from` (and the same for
  `distribution`); `brain projects --perimeter P` filters by the value, own or inherited (with `--keys`, `--absent` or
  `clone`, an error). The value lists are in the contracts lock (`wi-brain-registry-perimeter-key`).

### Changes

- `show_item` and `LayeredGraph`'s `decisions`, `impact` and code lookup walk from the item instead of the whole
  graph: what an item relies on and what relies on it are reached along its own edges (the same sets as networkx's
  descendants and ancestors of the reliance graph, which is no longer built for them), and a node's texts are
  tokenised for the ids they name only when they hold the item's id. Same answers, a fraction of the time on a large
  store (`wi-brain-perf-budgets`).

## 0.11.0 — 2026-12-11

### Added

- The settings layer v1 (`wi-brain-config-key-nodes`): the `Setting` node type (status `active`; id
  `cfg:<project>:<file>:<dotted.path>`, generated by the brain command's sync), requiring the decisions layer, which
  stays at v2; `research_graph layers add settings --write` adds it to a store.
- `research_graph.fragments` (`wi-brain-log-fragments`): a decision log's fragments, `notes/decisions/<id>.md` beside
  `notes/decisions.md` (a front matter with its `format`, then one dated heading), read by `sync` and `check` as logs of
  their own: a fragment's ADR or SDR stub takes the fragment's id and anchors at its file, and the coverage counts it
  there (`validate.decision_files`).

### Changes

- The YAML memo (`research_graph.yamlio`) holds 8,192 files instead of 1,024: a store whose work nodes live in their own
  files (`wi-brain-graph-file-per-item`) has one file per item and per item's edges, 2,317 in a real store, which
  thrashed the old cap (4.7 s a re-read instead of 0.5 s).

## 0.10.0 — 2026-12-09

### Added

- The `concept` layer in the catalogue (version 1): Concept (`definition` required) and Mechanism (`kind` required) nodes; `realizes`, `analogous_to`, `special_case_of`, `derived_from`, `requires`, `enables`, `implements`, `instance_of` and `defined_in` edges with their endpoints, `uses` and `tests` unchecked (their names shared with the research layer) (`wi-brain-concept-layer`).
- `edge_props:` in a store's `schema.yaml`: the rules on an edge type's props (`required`, `values`, `required_if`), carried by a layer and composed by `layers compose|add|upgrade`; `check` refuses an edge that breaks one. The concept layer's: an `analogous_to` needs its `strength` (formal, functional or metaphor), a formal one its `mapping`; a `realizes` `degree` is full or partial. A rule key this engine does not know is read and left out of the check (`wi-brain-concept-layer`).
- The `tech` layer in the catalogue (version 1, requires `decisions` v2): Technology (ring, kind required), ResearchQuestion and WatchSignal nodes; `alternative_to`, `limited_by` (to an Assumption), `benchmarked_by` and `watched_by` edges with their endpoints, and `used_by`, `implemented_by`, `blocked_by`, `cites`, `depends_on` unchecked (their names shared with other layers) (`wi-brain-tech-graph`).

### Fixes

- `research_graph layers add` and `layers upgrade` rehearse the planned schema with the `--foreign-store` stores given,
  as `check` loads the store: a store with an edge to another store's id could not take a layer or move one
  (`wi-brain-tech-graph`).

## 0.9.0 — 2026-12-07

- No change in `research-graph`: the version moves with the shared tag.

## 0.8.1 — 2026-12-06

### Added

- Node aliases (`research_graph.aliases`, `wi-brain-node-aliases`): a node's other names in `props.aliases`, a list of
  strings, on a node of any type. `check` refuses an alias that folds (case; runs of spaces, `-`, `_`, `.`) to its own
  id, another node's id or another alias of the store; `item`, `decisions`, `impact`, `milestone`, `code` and
  `provenance` read an alias as its node's id with a note on stderr; an edge that names an alias is still refused at
  load, its message giving the id to write. A prop, so every store reads as before, and an older engine reads a store
  that has it.

## 0.8.0 — 2026-12-01

### Added

- The decisions layer v2 (`wi-brain-decision-premises`): the `Assumption` node type (statuses `unknown`, `holds`,
  `weakened`, `broken`; `statement` and `class` required) and the `rests_on`, `revisit_when` and `affects` edge
  types, additive over v1. `research_graph.premises` holds the v1 vocabularies (`kind`, `when`, `effect`, `class`,
  the `v1:` checks) and the loader's rule: every premise edge is kept in the graph's `premises` table and enters
  the DiGraph only when its node pair is free, so a premise never replaces another edge; a premise whose end the
  store lacks is set aside and refused by `check` by name instead of failing the load. `research_graph check`
  adds the premises' errors (a dangling premise, a checkable Assumption without a check, an `affects` from a node
  that is not an ADR, a premise written twice) and advisories (a value of a later vocabulary, kept and shown as
  `other`; a check of a later version, read `unknown`). `research_graph layers upgrade NAMES [--write]` moves a
  store's layer to the catalogue's version by a plan (what the newer version adds, appended; nothing removed).
  `research_graph init` writes v2.

## 0.7.1 — 2026-11-28

- No change in `research-graph`: the version moves with the shared tag.

## 0.7.0 — 2026-11-25

- No change in `research-graph`: the version moves with the shared tag.

## 0.6.1 — 2026-11-23

- No change in `research-graph`: the version moves with the shared tag.

## 0.6.0 — 2026-11-18

### Changes

- The research pack's gates moved out of `research_graph.validate`'s core into `research_graph.research_pack`
  (`wi-brain-research-pack`, spec-brain-typology-packs E5): the experiments' folders and their Experiment nodes, the
  kanban, a staged experiment's pre-registration, the hypothesis graph's wiring and advisories, and the Edge gates.
  Their behaviour is unchanged (`research_graph check` runs the coverage, wiring and advisories as before, a project's
  own pre-commit the notebook gates) and every name stays importable from `research_graph.validate`, the same
  objects; a monkeypatch now reaches the moved callers through `research_graph.research_pack`'s names, no longer
  validate's. `research_pack.GATES` names them by kind. A new research rule lands in the pack, never in the core.

## 0.5.1 — 2026-11-17

- No change in `research-graph`: the version moves with the shared tag.

## 0.5.0 — 2026-11-13

- No change in `research-graph`: the version moves with the shared tag.

## 0.4.0 — 2026-11-12

### Added

- Graph templates as layers (`wi-brain-graph-templates`): the catalogue `templates/layers/<name>.yaml` (work,
  decisions, records, lessons, ideas, research, data, code, docs_tests, features, operations, fleet, rules, delivery:
  types, edges with their endpoints, statuses, mode, commands, views, checks, GitNexus projection, fictitious
  examples), `research_graph.layers` (parse, resolve with what a layer requires, compose, render, add by a plan),
  the command `layers [show | compose | add [--write] | propose]`, `init --layers`, and two optional schema.yaml keys:
  `templates:` (the layers and versions that composed it) and `endpoints:` (the `{from, to}` pairs each edge type
  allows), which `check` now verifies. A schema without them is read and checked as before; the default schema is
  unchanged.

## 0.3.2 — 2026-11-11

- No change in `research-graph`: the version moves with the shared tag.

## 0.3.1 — 2026-11-10

### Added

- An edge may name another store's node: `--foreign-store LABEL=PATH` (repeatable) gives the stores whose ids the
  edges may name, and `load_store(..., foreign=...)` takes them in Python (`loader.read_foreign`). Such an edge loads
  when one end is the store's own; the other store's node is shown by its id and its label in the board, the roadmap,
  `items`, `item`, `decisions` and `impact` (`wi-x (parent:graph)`), counted in a milestone's progress and as a
  blocker, never listed among the store's own nodes; the board lists an item whose only milestones are other stores'
  under « Part of another store's milestone ». Without the option nothing changes: an edge to an id the store does not
  hold is refused as before (`wi-brain-cross-store-edges`).

## 0.3.0 — 2026-11-10

### Changes

- **A store's decision logs and views folder, given** (wi-brain-shared-root-projects): two stores of one repo can each
  keep their own. `--decisions PATH` (repeatable, before the subcommand) names the decision logs a store covers,
  relative to `--repo-root`: `check` wants an SDR/ADR node per dated heading of each, `sync` writes the missing
  stubs, anchored at the log's real path (`prog/decisions.md#2026-11-05-x`); a file named `scientific_decisions.md`
  holds SDRs, any other ADRs. `--no-decisions`: the store covers none. `--views DIR`: the folder of the board and the
  roadmap, where `kanban --write` and `roadmap --write` write them and `check` flags them stale. `init` writes its ADR
  log at the first ADR log given (none with `--no-decisions`) and runs `sync` and `kanban` with the same options.
  Without them nothing changes: notes/scientific_decisions.md and notes/decisions.md, views in notes/. A node now
  covers the log its anchor names (by path, case folded), not any log of the same file name; a log outside
  `--repo-root` is refused (an anchor is a path inside it), a views folder may be anywhere. `sync --write` empties
  `_generated_decisions.yaml` once no log derives a stub (the logs are in git: none left is authoritative), where it
  kept the old stubs.

## 0.2.8 — 2026-11-09

- No change in `research-graph`: the version moves with the shared tag.

## 0.2.7 — 2026-11-09

- No change in `research-graph`: the version moves with the shared tag.

## 0.2.6 — 2026-11-09

- No change in `research-graph`: the version moves with the shared tag.

## 0.2.5 — 2026-11-04

- `code_layer.symbol_span(tree, symbol)`: the kind, first and last line of a symbol as `find_symbol` finds it,
  decorators and body included (what a change to it touches; `brain impact` without GitNexus).

- **Required props per node type.** A schema may say `required_props: {<type>: [prop, ...]}`: `check` (the loader,
  overlays too) refuses a node of that type without each prop or with it empty (`node les-x: Lesson needs props
  check`); `Schema.missing_props` says which. The store template (`research_graph init`) gains the `Lesson` type (layer
  `lessons`, statuses open, enforced, resolved, regressed, archived; edges `learned_from`, `enforced_by`, `led_to`;
  `trigger`, `anti_pattern` and `check` required), the brain command's lessons registry.

## 0.2.4 — 2026-11-03

- **Fast YAML** (wi-brain-yaml-fast-load): `research_graph.yamlio`, the one helper of every load: `loads` parses
  through libyaml (`CSafeLoader`) when PyYAML has it; `load` reads a file through a per-process memo keyed by (path,
  size, mtime_ns), keeps the data pickled and returns a fresh copy on each read, and checks a file written within 2 s
  of its read against its text's digest. The store loader, the schema, priorities, sync, validate and the history read
  through it. `RESEARCH_GRAPH_YAML_MEMO=0` turns the memo off.

## 0.2.3 — 2026-11-03

- **An anchor of another repo's file resolves in that repo's checkout.** A node may say `repo: <name>`: its anchor's
  path is relative to that repo, not to `--repo-root` (the brain command derives the Doc, Test and Workflow nodes of a
  project's other repos into the store whose CodeRefs name them, since 0.2.2). `check --repo-path NAME=PATH`
  (repeatable) gives a repo's checkout; there `check` reads the anchor, and fails on a missing file with the repo
  named (`anchor file missing: docs/install.md (repo brain)`). Without one, the anchor is not checked and an advisory
  counts them per repo. `repo` names a Repo node, as a CodeRef's repo does. 0.2.2 read every anchor under
  `--repo-root`, so a store holding another repo's nodes failed `check` on each of them. An overlay keeps such an
  anchor relative to its repo.

## 0.2.2 — 2026-11-03

- No change to the graph engine: the version follows the brain command's (one tag series).
- `docs/install.md` (from an empty machine to a brain of one's own, Windows first) and `docs/pilot.md` (the pilot:
  what to try, how to report an issue).
- The licence's metadata in PEP 639 form, the licence unchanged (MIT): `license = "MIT"` (an SPDX expression) and
  `license-files = ["LICENSE"]` replace the `license = { text = "MIT" }` table, which setuptools deprecates and stops
  building from 2027-02-18; the build needs setuptools 77 or later. The wheel's metadata says
  `License-Expression: MIT` and ships `LICENSE`.

## 0.2.1 — 2026-11-03

- No change to the graph engine: the version follows the brain command's 0.2.1 (one tag series).

## 0.2.0 — 2026-11-03

- No change to the graph engine: its version follows the repo's single tag series, now that the `brain` command is
  the repo's second distribution (`packages/brain`, which depends on `research-graph` at the same tag).

## 0.1.1 — 2026-11-02

- Python 3.10: commit dates from git (`%cI`, UTC written `Z`) are read on every supported Python; 0.1.0 failed on
  3.10 in the git-backed views (`items --since`, `item`, `closed`, `events`, `asof`). Caught by the CI's 3.10 job.

## 0.1.0 — 2026-11-02

The graph engine, extracted from the private research repo it was born in, as its own package: the same modules,
store format and outputs, except for the changes below, made so that anyone can run it on their own stores.

- **The store's owner.** `owner` in `schema.yaml` (a person or a team; `g.graph["owner"]` once loaded) replaces a
  name written in the code: `pending` lists the items whose `external_blocker` names the owner under
  `blocked_on_owner` (was `blocked_on_<name>`), adds `owner` to its JSON, and reads `<owner>:` and `(<owner>, <year>`
  as answers in specs. A store without `owner` has nothing blocked on a person.
- **Neutral generated views.** The kanban and roadmap start with `<!-- GENERATED by research_graph ...`; a view whose
  marker names the engine under another module path (`python -m <pkg>.research_graph`) is still a generated view and
  is regenerated in place. The stale-view advisory says `research_graph kanban --write`.
- **`research_graph init [--owner NAME] [--examples]`**: a new store from the templates (schema, empty layers, ADR log;
  with examples, a spec, a milestone, three work items and an ADR), then `sync --write` and `kanban --write`; never
  overwrites. `examples/projects.yaml`: a registry for the `brain` command.
- `export-gitnexus --name` defaults to the repo folder's name, lower case. The staged-module rule of `validate` covers
  every package under `src/`.
- Tests moved with the engine, plus `tests/test_golden.py`: 71 cases recorded from the original module and from the
  package on the same fixtures; every difference reviewed (only the changes above).
- `research_graph` console script; `__version__`.

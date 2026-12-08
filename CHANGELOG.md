# Changelog — research-graph

The repo's two distributions share one tag series: a tag `vX.Y.Z` is both `research-graph` X.Y.Z and `brain` X.Y.Z
(`packages/brain/CHANGELOG.md` for the brain command).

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

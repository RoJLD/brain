# The typology catalog

One vocabulary of the kinds of project (`brain.typologies`, `wi-brain-typology-catalog`). The graph layers'
`lifecycle` ids (`research_graph layers`), the project templates' profiles (`brain init --template`), the standards'
profiles and stages (`brain standards`, [standards.md](standards.md)) and a scope node's `lifecycle.typologies` all name
its ids. Before it, three lists named kinds of project and two named stages; each of their ids is now an entry or a
sub-profile of this catalog, and each of their stages one of its stages.

```bash
brain typologies [--lang en|fr] [--json]                # the entries, their sub-profiles, the stages
brain typologies show cli --stage mvp [--json]          # one id: its entry and the layers proposed at a stage
```

## Entries and sub-profiles

An **entry** is a kind of project, with its column to the Vision's modules (`vision`): J1 the engineering studio,
J2 research, J3 creation, K1 life, K2 career, K3 venture, K4 enterprise. A **sub-profile** is a narrower kind of
one entry.

| Entry | Vision | Sub-profiles |
|---|---|---|
| `software` | J1 | `library`, `cli`, `local-client`, `service`, `data-pipeline`, `api-cli`, `ai-ml`, `infra`, `embedded` |
| `research` | J2 | `trading` |
| `hardware-cad` | J1 | `hardware`, `engineering-product` |
| `creation` | J3 | |
| `strategy` | K3, K4 | |
| `marketing` | K4 | |
| `organisation` | K4 | |
| `compliance` | K4 | |
| `life` | K1, K2 | `career` |

A sub-profile takes what its entry takes, plus what names it: a project of kind `cli` is proposed the layers open to
`software` (`code`, `docs_tests`, `features`) and those open to `cli`, and meets the standards rows of profile
`software` as well as those of profile `cli`; a sibling's (`service`) it does not meet. `*` (a layer) and `any` (a
standards row) are every kind.

## The definition of done by typology

The definition of done comes in two layers (`wi-brain-done-by-typology`, spec-brain-typology-packs E2): the generic
sentence, every item's whatever its kind (`documented`, `verified`, `linked`, `integrated`, `recorded`), then the
clauses of each entry an item's typologies belong to (a sub-profile takes its entry's):

- `software` (the software pack's): `pr` (merged by a pull request, after local verification), `test`,
  `same-pr-docs` (README, docs, CHANGELOG and the script's help in the same PR), `scout`, `drawing` (a screen beside
  its validated drawing), `worktree`;
- `research`: `preregistered`, `verdict`, `reproducible`;
- `hardware-cad`: `physical-evidence`, `failsafe-tested`, `design-checked`;
- `life` (`wi-brain-life-typology`, a person's own life: its areas, goals and next actions): `owner-marks-done`,
  whose evidence is `owner`: the owner marks the item done in their own terminal (`brain item close ID --evidence
  owner`); a pull request does not prove it;
- the other entries: the generic sentence only, until a real project of that kind writes its clauses.

An item's typologies are its `props.typology` (an id, or ids separated by commas), else its project's
`lifecycle.typologies` in `projects.yaml` (LC-1's key; its other keys are kept as declared). `brain item clauses ID`
prints its clauses. `brain item close ID` takes `--pr "repo #N"` or `--evidence TEXT` (repeatable: a render id, a
document's version, a DDR); `--pr` is required for a done item that takes a clause whose evidence is a PR, `--evidence
owner` for one that takes a clause whose evidence is `owner`, and `--pr` for an item that declares no typology, or one
the catalog does not know (a misspelling never drops a clause), as before the catalog (DONE-1). Only the store's own
project's `lifecycle` counts (`--store` of another project's: the item's `props.typology` alone). A blank `--evidence`
proves nothing. The clauses are the typology packs' (below, a pack's `done`); an item takes them by its kinds whether or
not its brain took the pack, so no clause is dropped by a pack not yet applied.

**The owner's mark.** `--evidence owner` (any case) says the owner closed the item themself: an agent proposes a
task, never ticks one (spec-brain-career-life 5.7). `brain item close` refuses it, done or dropped, in an agent's
session (`CLAUDECODE`, `CLAUDE_CODE_ENTRYPOINT` or `BRAIN_AGENT_SESSION` set; under config.json
`guards.gestures_session_markers`, any of the session's markers: `brain.gestures.agent_session`). An agent closes
what is its own with its own evidence (a PR, a document, a DDR), never the owner's word, and does not drop
an item that takes the owner's clause. The writers that close on a PR alone, `brain close ID --pr --write` and `brain
wave close-merged --write`, leave such an item open and say so in their plan (`left to its owner`).

## Typology packs

A typology pack bundles what a kind of project adds to the generic core (`brain.typology_packs`,
`wi-brain-typology-packs`, spec-brain-typology-packs E3, TYPO-1, TYPO-4). It is a pack of the neutral source
(`source/packs.yaml`), with that file's keys (`title`, `description`, `projects`, `rules`, `procedures`, `mcp`,
`hooks`) and its parts:

| Part | Holds | Read by |
|---|---|---|
| `typologies` | ids of this catalog (an entry covers its sub-profiles) | `brain typologies propose` |
| `layers` | the graph layers it brings (`research_graph layers`) | the plan: the layers a project's store lacks |
| `standards` | `{catalogs, profiles}`: the engine's catalogs it reads, the profiles it opts a project in to | the plan: the profiles a project does not opt in to |
| `stages` | `{stage: [a gate, in words]}`: its gates by lifecycle stage (the catalog's, or a layer's own); a later engine's mapping gate read as its `text` (below) | listed (`brain typologies packs`) |
| `done` | its clauses of the definition of done (`{id, text, evidence}`) | `brain item clauses`, `brain item close`: the engine's packs' (a brain's own `done` is a note, not read yet) |
| `doors` | its one-way doors, `{id, text}` | listed |
| `roles` | its roles, `{id, text}` | listed |
| `guards` | the guards it turns on (`brain.guards`) | listed |
| `registry` | the keys of a project's entry it reads (`brain projects --keys`) | listed |

A part's shape is checked by `brain check` (an error); an id this engine does not know (a typology, a layer, a
profile, a catalog, a stage, a guard, a registry key) is a note in read mode and an error in strict mode (CI), so a
pack written for a later engine is read by this one. A typology pack is never the core pack.

**Readers tolerate, writers refuse** (`wi-brain-gp1-reader-leniency`, GP-1, ROAD-5), so that a later minor may give a
gate another shape or add an evidence kind:

- a gate given as a mapping (a later engine's `{id, text, check}`) is a note in read mode and read as its `text`, the
  other keys left (`brain typologies packs` and `brain project new`'s CLAUDE.md section show the text); a gate that
  holds no words (a mapping without a `text`, an empty string) is an error in either mode;
- a clause of done whose `evidence` is a word this engine does not know (it knows `pr` and `owner`) is a note in read
  mode: `brain item clauses` lists it, marked « not known to this engine »;
- both are errors in strict mode (CI) and in the engine's own files (`typology_packs.yaml`, `typologies.yaml`: their
  self-check is strict);
- the writers refuse them whatever the mode: `brain item close` refuses a done item that takes such a clause (neither
  `--pr` nor `--evidence` can prove a kind it does not know: `brain update`), and `brain typologies propose --apply`
  writes into no pack that holds such a gate or clause.

On every known value (a gate in words, the evidence `pr` or `owner`) the read and the strict modes give the same result.

**The engine's packs.** The engine ships `software` and `research` (`src/brain/typology_packs.yaml`), the two real
typologies of TYPO-1, and `hardware-cad`, written with the first hardware project (a physical or cyber-physical product:
its clauses of done are a recorded hardware or simulated run, a tested failsafe and checked schematics; its one-way
doors the hardware limits and the safety interlocks), and `life`, a person's own life (its clause of done the owner's
mark, its roles the owner who decides and the agent who proposes); the other kinds are named by the catalog and get
their pack with a real project (STD-5). A project's own rules (a telemetry contract, a heartbeat's timeout) stay in its
brain's `packs.yaml`, laid over the engine's. A brain takes one in its `packs.yaml` by its id with `from: engine`: the
engine's parts, the brain's own keys laid over them
key by key (the nearest wins: a list the brain gives replaces the engine's):

```yaml
packs:
  software:
    from: engine
    projects: [shop]       # the projects it is for
    layers: [code, docs_tests]   # the brain's own list replaces the engine's
```

**Nothing turns on by itself** (TYPO-4). `brain typologies propose PROJECT` reads the project's `lifecycle.typologies`
and lists every pack whose typologies it meets, the brain's and the engine's: those it takes, and for each other the
step that gives it (a pack `from: engine` with `projects: [PROJECT]` appended under `packs:`, or `PROJECT` added to a
brain pack's `projects`), the layers its store lacks and the standards profiles its selection does not meet (a
sub-profile meets its entry's: a selection of `cli` meets the `software` pack's `software`). `--apply`
writes the packs.yaml steps, comments kept, and refuses the write when `brain check` would find a new error in the
source; the layers (`research_graph --store S layers add L --write`) and the standards opt-in (`projects.yaml`, by a PR
of the registry) stay the owner's next steps, printed by the plan. A pack that comes from a typology is given to the
projects named, never to every project (TYPO-6: node-local). `brain typologies packs [--json]` lists the engine's
packs and the brain's, their parts and the projects that take them. `brain project new` plans the same packs for a
new project and, with `--apply`, runs this step after `brain init` (packages/brain/README.md, « brain project new »).

```bash
brain typologies packs [--json]                     # the typology packs, the engine's and this brain's
brain typologies propose shop [--apply] [--json]    # what shop's typologies propose; --apply writes packs.yaml
```

### The software pack

The software parts of the core are the `software` pack's (`wi-brain-software-pack`, TYPO-1, spec-brain-typology-packs
§1.2 and door 3); git as the Brain's own substrate (its stores, answer batches by PR, the merge driver) stays in the
core whatever the kind.

- **Its registry keys, grouped.** `repos`, `audit`, `code_index` and `production` (its `registry` part) go under a
  project's `software:`; at the top level, their place before the packs, they stay accepted as aliases for era 1. A
  key given in both places is an error (`brain check`), an unknown key under `software:` a note in read mode:

  ```yaml
  shop:
    root: ../shop
    lifecycle: {typologies: [service]}
    software:
      repos: [., {path: ../shop-data, name: shop-data}]
      production: [../shop-live]
      code_index: [.]
  ```

- **Its code duties, by kind.** `brain audit` audits a project's root as a code repo by default, and `brain audit
  --diff` (the scout) runs, only when the software pack applies to it: no typology declared, or one the catalog does
  not know (the rule before the catalog, as for the clauses of done), or a kind that meets the pack's typologies (a
  sub-profile its entry's). A project of another kind (`strategy`, `creation`...) is audited for no code repo, said
  in the report (`not_software` in `--json`), and the scout passes saying why; a project that declares `repos` opts in
  whatever its kind. `brain index` reads `code_index`, which a project declares only when it has code.
- **Its clauses of done, standards catalog, layers** (`code`, `docs_tests`, `features`), gates, doors, roles and
  guards (`branches`) are its parts in `typology_packs.yaml` (`brain typologies packs`).

## Stages

The lifecycle's stages (spec-brain-product-lifecycle LC-2): `explore`, `build`, `launch`, `grow`, `mature`, `sunset`,
`retired` for a living product; `explore`, `build`, `deliver`, `closed` for a finite project. The standards' stages
(`brain init --stage`, a standards selection) map to them: `prototype` → `explore`, `mvp` → `build`, `v1` → `launch`,
`scale` → `grow`. A layer may inject a stage of its own (research's `preregistration-backtest`): the layer's, not the
catalog's.

## The workspace

What a session gets is the resolution of what the brain already declares, never a file of its own
(`brain.workspace`, `wi-brain-workspace-explain`):

```bash
brain workspace explain [--project P] [--item I] [--agent A] [--machine M] [--refresh] [--json]
```

| Part | Where it comes from |
|---|---|
| `typologies` | the item's `props.typology` (it narrows the node), else the node's `lifecycle.typologies`; none: the core only |
| `stage`, `profile` | the node's `lifecycle.stage` (none declared reads as `build`, today's behaviour) and `lifecycle.profile` |
| `packs` | the packs of `source/packs.yaml` that apply: the core, a pack with no `projects` (every project), a pack whose `projects` names it; a typology pack only when its `typologies` meet the workspace's kinds. A typology pack the kinds meet but the brain has not taken is a note (`brain typologies propose`), never active; a kind the catalog does not know turns on no pack (a note), though its definition of done keeps the rule before the catalog |
| `rules`, `guards`, `procedures`, `mcp` | the active packs' (a rules entry says whether it is the core's, which `inject-rules.sh` injects, or a pack's delta) |
| `gates` | the active packs' gates at the stage (a standards stage read as its lifecycle stage) |
| `standards` | the project's standards opt-in (`profile:`, `stage:`) and the active packs' (`catalog:`, `profile:`) |
| `done` | the definition of done, as `brain item clauses` gives it |
| `data_class` | the node's own `classes.floor` |
| `class_floor`, `review`, `views` | no source declares them yet: the packs' stage overlay brings them |
| `folder`, `machine`, `agent` | the project's root; `--machine`, `$BRAIN_MACHINE` or the host name; `--agent` (default `claude`), which picks the renderer, never the content (an agent without one is a parity gap) |

Each part says where it came from. This is the first cut: the node's own axes, with no merge of its ancestors along
the scope tree (the scope chain's tighten, stack and nearest, a node's `workspace:` block) — those come later under
the same document, with another `cut`. A folder outside the registry resolves to today's session: the core and the
packs for every project, stage `build`. The result is cached in `<BRAIN_HOME>/cache/workspace/<project>[--<item>].json`
with the sha256 of its inputs (the registry entry, the packs file, the engine's catalogs, the config's typologies, the
item's props, the machine, the agent, the engine's version): `explain` reuses it while the hash holds and resolves
again when one changes, or with `--refresh`. `--json` prints the `workspace/v1` document, a public contract
([formats.md](formats.md#the-workspace-document)).

**At session start** (`wi-brain-workspace-session-start`): the plugin's `workspace.sh` hook, run after
`inject-rules.sh` on SessionStart and SubagentStart, finds the session's registered project (the deepest whose root
or one of its repos holds the session's folder, or the main checkout of its worktree), reads its cached workspace
(resolved again when an input changed) and injects one banner line (`workspace: demo · cli · build · packs core,
software`) and only the active packs' rule deltas: the rules files of the packs other than the core (whose rules
`inject-rules.sh` injects), each pack's at most 40 lines (`brain.workspace.PACK_RULE_LINES`), the rest cut with a
line that says how many, a file two packs name injected once, and the whole cut at the hook's 10,000-character cap
with a line that says so. `brain lint rules` lists each pack's delta (`pack` rows: its lines against its budget,
`OVER` past it, the rules files it cannot read) and the packs' total against the cap (exit 1 past it). Outside every registered project it injects nothing, and a plugin copy ahead of its engine (no
`brain.workspace`) injects nothing rather than a wrong workspace. The guards do not switch on or off by the
workspace: it carries the packs' `guards` part, and a workspace only adds or tightens (spec-brain-workspaces 2.3).

## A brain's labels and its own ids

The engine's catalog is `src/brain/typologies.yaml` (`v: 1`). A brain renames its labels and adds its own ids in
`config.json` `typologies`, as `scope_types` does for the scope tree's types (SCOPE-4):

```json
"typologies": {
  "software": {"fr": "Produit logiciel"},
  "podcast": {"en": "Podcast", "fr": "Podcast", "parent": "creation"},
  "venture": {"en": "Venture", "vision": ["K3"]}
}
```

`en`, `fr`, `description` and `vision` (an entry's) rename; `parent` makes a new id a sub-profile of that entry,
without it the new id is an entry. An engine id keeps its id and its place: it cannot be given a parent. `brain
config --check` (and `brain check`) refuses an id that is not lowercase letters, digits and `-`, an empty label, a
parent that is no entry, a vision that is not a list of module ids; an unknown key is a note in read mode.

The standards' vocabulary is the engine's catalog: a brain's own id names no standards row until a later engine
knows it (a note in read mode).

## An id the catalog does not know

Wherever a brain names a typology id (a scope node's `lifecycle.typologies`, a standards row or selection), an id the
catalog does not know is a note in read mode and an error only in strict mode (CI), so a brain written by a later
catalog is read by this engine. A layer that names one is read, and is proposed to that id only.

## Compatibility

Ids are stable and English, never renamed nor reused: an id is persisted in layer files, standards rows, a brain's
registry and scope tree, and later in a pack's `typologies` and an item's `props.typology`
(spec-brain-typology-packs §4, door 1). A later catalog adds entries and sub-profiles; it never moves a sub-profile to
another entry. The labels are free to change. The catalog's own `v` is the engine's: a brain never writes
`typologies.yaml`.

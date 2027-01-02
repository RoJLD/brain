# Formats and versions: tolerant readers, strict writers

A brain's local data must survive an upgrade of the engine and a rollback to the previous one: a newer engine reads
what an older one wrote, and an older engine reads what a newer one wrote, or refuses it cleanly, never losing it.
This page says how each format the engine reads carries its version, what the engine does with a field or a key it
does not know, and what it does with a version above its own.

## The rule

- **A version per format.** `v` is an integer, one per format. An additive change (a new optional field or key)
  keeps `v`; a rename, a removal or a change of meaning bumps it and ships a migration.
- **Read mode, tolerant.** A field or a key the engine does not know is a newer brain's additive one: it is reported
  (a warning, or a `brain: note:` line on stderr) and **kept**, never dropped. A rewrite keeps it too, even one built
  afresh (an SR from its transcript, `brain record ... --replace`, `brain record backfill --update`): the fields of the
  file it replaces are put back at their exact place (`brain.records.keep_unknown`), so a round trip through an older
  engine loses nothing.
- **A new value of an enum is not additive.** A DDR `status` or an SR `role` this engine does not know fails the
  record's check in both modes: such a change bumps `v`. The one exception is an AR line's `kind`, whose line is
  skipped and counted.
- **Strict mode.** What the engine writes is valid under its schema, an unknown field included as an error; the
  checks in CI are strict too, since the engine there is the pin.
- **A higher `v` is refused, in both modes**, with the same message:
  `<file>: v2 is written by brain > 0.2.5, which reads v1: brain update`. Its other fields are not judged (their
  meaning may have changed), and a record a newer brain wrote is never overwritten.

## Which mode a check reads in

`brain check`, `brain record check`, `brain config --check`, `brain permissions check` and the checks of
`projects.yaml` and `packs.yaml` pick their mode from the environment (`brain.schema.mode`):

| Environment | Mode |
|---|---|
| `BRAIN_STRICT=0`, `false`, `no`, `off`, `n` or `f` | read (an older engine reading a newer one's data, in CI too: the rollback job) |
| `BRAIN_STRICT` set to anything else (`1`, `on`...) | strict |
| `CI` set to anything but `0`, `false`, `no`, `off` (GitHub Actions sets `CI=true`) | strict |
| otherwise (a machine) | read |

Writing is always strict. The engine's test suite runs strict (`tests/conftest.py` sets `BRAIN_STRICT=1`); the
tolerant tests set `BRAIN_STRICT=0`.

## The formats

Each store the engine writes under `$BRAIN_HOME` carries its format class (`truth-local`, `log`, `derived`,
`install`, `external`) beside its data class in `brain.classes.ENGINE_STORES`: the list is in
[vault.md](vault.md#the-engines-own-stores), and `brain classes --json` prints it for the stores a brain leaves at
their default.

<!-- fragments: fragments/formats-table -->
| Format | Where | Version | Unknown field or key (read mode) | Higher `v` |
|---|---|---|---|---|
| acks ledger line | `<BRAIN_HOME>/ledger/acks-<yyyy-mm>.jsonl`, by the month of `at` (`brain.acks`, wi-brain-msg-ack-watch): `sent`, one per message a session sent by SendMessage (the PostToolUse hook), and `ack-in`, one per message from another session that acks ids (the Stop hook); metadata only, never a message's text | `v` per line (`ack.schema.json`): `v`, `kind`, `at`, `ids` required; `acks`, `session`, `host_id`, `cwd`, `to`, `from`, `delivery`, `app_msg`, `length` optional; a `delivery` a reader does not know is read as delivered | a reader takes the keys it knows; the schema allows any other key, so an additive key keeps `v` | a line of a higher `v` is skipped at read |
| the account's lift of the usage guard (`brain.allow/v1`) | a line of `streams/allow/owner.jsonl` on a machine's branch `machines/<machine>`, written by `brain usage allow` alone ([guards.md](guards.md#one-lift-for-the-accounts-machines-usageguardallow_scope); `brain.accountlift`, wi-brain-usage-allow-across-machines): `kind` `allow`, `at`, `machine`, `account` (the alias of the machine's default seat, empty when it declares none), `checks` (each check it lifts, critical, wave_quota or warn, with its allows in force, when each was typed and its end: `{"critical": [{"at": "2026-11-04T09:00:00.000Z", "until": "2026-11-04T11:00:00.000Z"}]}`; empty: the lift is ended), `reason`, `sig` (as a message's, namespace `brain-allow`) | `v` 1, on each line | kept (the line is never rewritten); a check it does not know is left out, a line that names none it knows counts for nothing | the line counts for nothing |
| AR | `records/ar/<yyyy-mm>.jsonl`, one line each | `v` per line (`ar.schema.json`) | a warning; the line is never rewritten | the line is skipped and counted (a warning; an error in strict mode) |
| atlas pin (machine-local, sealed) | `$BRAIN_HOME/atlas/<project>.json`: the graph and lens registries of an access: read project, pinned at a commit; written whole and atomically by `brain graphs pin` (a refusal writes nothing), read by `brain graphs --atlas --all` ([graphs.md](graphs.md), « A read project's registries »; brain.atlaspin); keys `v`, `project`, `pinned` (`ref`, `at`), `graphs` and `lenses` (each `file` and `doc`, the registry as parsed, or `null`) | `v` 1 | a top-level key: ignored by the reader, dropped at the next pin (a pin rewrites the whole file); a key of a registry's entry: kept in `doc`, the atlas reads only the keys it maps | refused: the project's atlas shows one entry, state `unreadable`, its reason the `v` it read (pin again with this engine, or update it) |
| automation.json | `<BRAIN_HOME>/automation.json`, the machine's levels, which may only lower config.json's (written by hand, never by the engine) | `v` (`brain.automation.SECTION_V`; absent reads 1) | a note of `brain automation explain`, the file kept as written | every gesture reads `manual` (fail closed), as for a file that cannot be read |
| a big file's pointer | `blobs/<store>/<file>.blob.yaml` in the repo, or any tracked `*.blob.yaml` ([blob.md](blob.md); `brain.blob`, wi-brain-blob-store): `sha256` of the file in clear, `size`, `class`, `backend`, `remote`, `store`, `name` | `v` 1 | ignored; `brain blob put` rewrites the pointer without it | refused: an error of `brain check`, and `brain blob get` stops |
| the sealed object store | a folder config.json `storage.remotes` names ([blob.md](blob.md)): its mark `.brain-blob.json`, each object `<store>/<aa>/<sha256>.age` (or `.gpg`) and its manifest `<object>.json` (`store`, `class`, `sha256`, `size`, `adapter`, `sealed_sha256`, `bytes`, `created`, `recipients`: fingerprints, `scan`) | `v` 1 in the mark and in each manifest | ignored, copied with the manifest | - (a later layout is a folder beside this one) |
| claim (`claim/v1`) | `claim.json`, the one file of the root commit a ref `refs/claims/<project>/<item>` points at, on the planning repo's remote ([the README](../README.md), « Claims »; wi-brain-claims, OW-1); fixture `tests/fixtures/claims/claim-v1.json` | `v` 1 | kept and reported (`brain claims` names it; a renew keeps it) | read as it is (a release, a break or a release on merge deletes it from its sha, the last one never a newer `v`'s; a renew rewrites the known fields and keeps the others) |
| a Claude project's closing record (`brain.closing/v1`) | `<projects>/<project>/closing.json` on the same branch, written by the project ([cloud.md](cloud.md); `brain.cloud`, wi-brain-claude-projects-sync): `state`, `at`, `threads`, `missing`, `checked` | `v` 1 | ignored (the file is never written) | said unreadable, never « ready » |
| the Claude projects' layout (`brain.cloud-projects/v1`) | `<projects>/format.json` on the branch config.json `coordination.courier` names, written by its owner ([cloud.md](cloud.md); `brain.cloud`, wi-brain-claude-projects-sync): `threads`, `fields`, `done`, `none`, `sentences` | `v` 1 | ignored (the file is never written) | refused: `brain cloud` says to update the engine |
| config.json | the brain's root | `v` (`config.schema.json`) | a note on stderr; the file is kept as written. Its `automation` section (since 0.7.0, [automation.md](automation.md#the-levels-configjsons-automation-section)) has a `v` of its own: a gesture id or a key of it this engine does not know is a note and ignored, a level it does not know reads `manual`; an older engine notes the whole section and keeps every default. A key of `hosts.<machine>` this engine does not know (the recipe's, « The machine's files ») is a note, and refused in strict mode | refused (an `automation.v` above 1: every gesture reads `manual`, and `brain config --check` refuses it) |
| cost audit record | `<BRAIN_HOME>/usage/<project>/audits.jsonl`, one line per `brain cost audit --write` (`brain.auditrecord`) | `v` per line | kept: a reader takes the keys it knows (`at`, `since`, `until`, `sessions`, `cost`, `estimates`, `context`) | the series (`brain.auditrecord.series`: one line per window, its `since` and its end, `until` or the day of `at`, the last line winning) skips the line; `brain digest` names it by its `path` alone |
| the courier's message (`brain.courier/v1`) | a file `<folder>/messages/<id>.md` on the branch config.json `coordination.courier` names, written by a Claude project, or by this engine to one ([messages.md](messages.md#the-courier); `brain.courier`, wi-brain-projects-courier): its first line `<!-- brain.courier/v1 {JSON} -->` (`v`, `id`, `at`, `from`, `to`, `kind`, `subject`, `reply_to`), then its title and its body | `v` 1, in the first line | ignored (the file is never rewritten) | the file is skipped and counted, like one that does not follow the format |
| DDR signature | `records/ddr/<id>.sig`, beside its record | none: an SSH signature (namespace `brain-decision`) over the answer's payload | - | - (an older engine ignores the file and reads the record as before) |
| DDR | `records/ddr/<id>.yaml` | `v` (`ddr.schema.json`) | a warning; `brain` rewrites keep it | refused; never overwritten |
| docs/reference.yaml | a repo's `docs/`, opt-in ([views.md](views.md), « The technical reference ») | `v` (`reference.schema.json`) | ignored, the file kept as written (in strict mode, CI: `brain reference` and `brain check` report it) | refused |
| event | the ledger's `events` and ops error lines; the engine's exec events (`ledger/engine/`) | `v` per line (`event.schema.json`); an exec event's `category` and `steps` are optional since 0.8.0, still `v: 1` (wi-brain-guard-timing-by-category: an older engine reports them as unknown and reads the run; `brain perf` reads an event without them as untagged); `session_id`, `ppid`, `cpu_time_s` and `peak_rss_mb` are optional since the release after 0.8.0, still `v: 1` (wi-brain-exec-event-enrich: an older engine reports them as unknown and reads the run; a reader takes a missing one as unknown, never 0) | reported by `brain.schema.validate` | refused |
| focus ledger line | `<BRAIN_HOME>/ledger/focus/<yyyy-mm>.jsonl`, one line per session outcome `brain focus record` appends, once per `event_id` (`brain.focus`, since 0.8.0); `index.json` beside them is derived | `v` per line (`focus.schema.json`): `v`, `event_id`, `recorded_at` the engine's; `session_id`, `task_id`, `external_ref`, `started_at`, `ended_at`, `minutes`, `outcome`, `device` optional and typed when given; every other key the focus timer's | kept as given, never dropped: a reader takes the keys it knows; the schema allows any other key, so a timer's contract grows without a new `v` | a payload of a higher `v` is refused (exit 1, nothing written); a line of a higher `v` in the ledger still counts its `event_id` as recorded |
| graph adapter declaration (`graph-adapter`) | the engine's `src/brain/tiers.yaml` `adapters:` and a brain's `config.json` `knowledge.adapters` (a mapping `{id: declaration}`; [tiers.md](tiers.md#graph-adapters), brain.graphadapters) | v 1, the shape's (`brain.graphadapters.SHAPE_V`): no `v` in the file; the engine's entries move with the engine, and a change of the keys is a new shape v by an ADR | refused by `brain check` (a declaration never narrows silently): an owner writes a key a later engine adds only once every machine runs it. A `genre` or an `exit` this engine does not know is refused the same way (a later genre is its own); `knowledge.adapters` as a list of names (before the declarations) stays valid and declares nothing | - |
| graph export (`brain-graph-jsonld`) | a JSON-LD 1.1 document `brain graph export --format jsonld` writes (stdout or `--out`; [graph-export.md](graph-export.md)), never read back into a store; the engine's reader is `brain.jsonld.read` | `brain:v` 1, with `brain:format`, in the header (the first object of `@graph`, typed `brain:GraphExport`); the context's prefixes (`brain:`, `node:`, `prop:` under `urn:brain:`) and terms are fixed by `v` | a header key, a prop or an edge type this engine does not know: read as it is (a prop is `prop:<key>`, an edge any other key); a key starting with `@` is JSON-LD's | refused (`brain.jsonld.read` raises: a reader never guesses a newer shape); another format too |
| graph export (`brain-graph-lens`) | a JSON document `brain graph export --format lens` (or `--to` an adapter of this format) writes, `{lens, nodes, relationships, meta}`, the shape a graph gateway serves (stdout, `--out` or `$BRAIN_HOME/adapters/<id>/`; [graph-export.md](graph-export.md#the-lens-document)), never read back into a store; the engine's reader is `brain.lensgraph.read` | `meta.v` 1, with `meta.format`; the node label, the properties a node's fields become and `meta.freshness`'s keys are fixed by `v` | a `meta` key, a property or a relationship type this engine does not know: read as it is | refused (`brain.lensgraph.read` raises: a reader never guesses a newer shape); another format too |
| graph import (`md-records`) | read: Markdown records with a YAML front matter (an id, typed links) under an import adapter's `select` (`from`, `dirs`, `links`, `resolve`, `names`); written: a generated store, `$BRAIN_HOME/adapters/<id>/graph` or `--out`, with its `import.json` ([graph-import.md](graph-import.md), brain.mdrecords) | v 1, the declaration's `format: {id: md-records, v: 1}` and the store's `import.json` (`format`, `v`) | a front-matter key: a prop of the node; a `select` key: refused (a select never narrows silently) | refused (`brain graph import` names the formats it reads); a store of the same format at the target is replaced whole at each run, never read back |
| graph layer | research_graph's `templates/layers/<name>.yaml` (the catalogue); a template's own `layers/<name>.yaml` | `version`, per layer, recorded in a store's `templates:`; `since:`, per node type, the layer version it joined at (1 when not named): a store's layer holding the types of an older version is that layer at that version (present; `templates:` records the version it holds) | refused (`research_graph layers` names the known keys; `typology`, `role` and `speciality`, the graph atlas's, known since the release after 0.10.0, and `since`, known since the release after 0.11.0: a template's own layer file names them once its machines run it; a `since` above the layer's version, on a type it lacks, or leaving no type at version 1: refused) | - (a layer's version is compared by `brain template upgrade`, a later item) |
| heartbeat (`brain.beat/v1`) | a line of `streams/beat/<writer>.jsonl` on the same branch ([messages.md](messages.md#the-stream); wi-brain-seat-stream) | `v` 1, on each line | kept | skipped and counted |
| concept layer (the `concept` layer v1) | a store's `Concept` and `Mechanism` nodes and their edges (`realizes`, `analogous_to`, `special_case_of`, `derived_from`, `requires`, `enables`, `implements`, `instance_of`, `defined_in`; `uses`, `tests` shared), written by `brain item add|link` ([concepts.md](concepts.md)) | the layer's `version` (1, recorded in `templates:` by `research_graph layers add concept`) | a strength or degree outside the store's `edge_props:` values: refused by `check` and by the writers (the values are the store's schema, so a later layer version that adds one is read once the store takes it); a rule key this engine does not know: left out of the check; an older engine reads the nodes as any typed node the schema declares and checks no edge prop | a store whose `templates:` records concept above 1: `layers upgrade` refuses it |
| decision premises (the decisions layer v2) | a store's `edges/decisions.yaml` (`rests_on`, `revisit_when`, `affects`) and `nodes/assumptions.yaml` (`Assumption`), written by `brain decision premise add` and `brain adr new --rests-on --revisit-when` since 0.8.0 ([premises.md](premises.md)) | the layer's `version` (2; `research_graph layers upgrade decisions` moves a v1 store, a plan then `--write`; the layer's `since: {Assumption: 2}` makes a store whose decisions hold ADR alone decisions v1, present, so a layer that requires decisions is added beside it); an Assumption's `check` its own (`v1:`) | an unknown `kind`, `when`, `effect` or `class`: kept, shown as `other`, never evaluated (an advisory of `research_graph check`); a check of a later version reads the Assumption `unknown`, never `broken`. An engine at v1 (0.7.1) loads the premises as plain edges, declared in the store's schema: on a pair another edge holds, the later edge in file order wins its DiGraph | a store whose `templates:` records decisions above 2: `layers upgrade` refuses it |
| technology layer (the `tech` layer v1) | a store's `nodes/tech.yaml` (`Technology`, `ResearchQuestion`, `WatchSignal`), `edges/tech.yaml`, a limit's `Assumption` in `nodes/assumptions.yaml`, written by `brain tech add|limit` ([tech.md](tech.md)); the view `tech_rings.md` | the layer's `version` (1, recorded in `templates:` by `research_graph layers add tech`) | a `ring` or `switching_cost` this engine does not know: kept, shown `other` by the readers, refused by the writers; an older engine reads the nodes as any typed node the schema declares (no `brain tech`, no rings view) | a store whose `templates:` records tech above 1: `layers add` refuses it |
| a note's leftovers (`leftovers/v1`) | a session's shared note (the desktop app's `side-session-notes/<coordinator>/<lot>.md`, a hand-over note), Markdown written by the session ([the README](../README.md), « A lot's leftovers »; wi-brain-lot-leftovers-harvest); its sections whose heading starts with Left, Leftovers, Not done, Follow-up(s) or (Findings) For whoever continues; `brain leftovers check --json`'s report (`v`, `format`, `unresolved`, `now`, `errors`, `ok`, `notes`) | none in the note: the section's grammar is `leftovers/v1` (`brain.leftovers.FORMAT`; a point names a node id, `<id> props.<key>`, `now`, `[x] now` or `none`); the report's `v` 1 | a heading, a list marker or a word it does not know is prose: a point naming no node stays unresolved, never guessed | - (a note carries no `v`: a later grammar reads v1's points as they are) |
| loops.yaml | the brain's root ([loops.md](loops.md), `brain.loops`, since 0.12.0) | `v` (`loops.schema.json`) | kept and noted in read mode; in strict mode (CI) refused by `brain check` and `brain loops --check` | the file is left unread, a warning (`brain update`) |
| machine hour line | `<BRAIN_HOME>/ledger/machine-hours-<yyyy-mm>.jsonl`, one line per host and hour of the days beyond the last 30 (`brain.sampletick`), kept for good | `v` per line (`sample-hour.schema.json`), `kind: hour` | kept out of the reading, never an error; a missing key is unknown, never 0 | the line is skipped |
| machine ledger line | `<BRAIN_HOME>/ledger/machine-<yyyy-mm-dd>.jsonl`, one sample a minute from `brain sample --tick` (`brain.sampletick`), gzipped past two days (`.jsonl.gz`), the last 30 days that have samples; `brain sample --out` writes the same line to a caller's file | `v` per line (`sample.schema.json`), `kind: sample` | kept out of the reading, never an error; a missing key is unknown, never 0 | the line is skipped; a day that holds one is never compacted |
| machines pin (machine-local, sealed) | `$BRAIN_HOME/inventory/<provider>.json`: the machines an access: read project declares, by the closed list of fields, pinned at a commit; written whole and atomically by `brain machines pin` (a refusal writes nothing), read by `brain machines` and `brain doctor` ([machines.md](machines.md), « The pin »; brain.machines); keys `v`, `provider`, `project`, `pinned` (`ref`, `committed`, `at`), `dropped` and `nodes` (the `machines/v1` document's, without `provider`) | `v` 1 | never read out: the closed list is applied again at each read; dropped at the next pin (a pin rewrites the whole file) | refused: the provider's state is `unreadable`, with no machine (pin again with this engine, or update it) |
| members.yaml | the brain's root, beside config.json ([identity.md](identity.md)) | `v` (`members.schema.json`) | ignored, the file kept as written (in strict mode, CI: reported by `brain check` with the other identity findings). `groups` and a grant's `group`, `scope`, `grade`, `since` and `until` since 0.6.0 (brain.access), `v` unchanged: an older engine ignores them silently in read mode (strict, CI: refused), reports a grant to a group as a membership without a `person_id` (a warning, an error under `identity.require_signed`) and reads a `decider` or `releaser` granted by `scope:` alone as the whole brain's (`project:` is read by both; brain check warns), so they land once every machine runs 0.6.0; a grade this engine does not know reads as none, never above | refused |
| the seal of a message body | a message line's `seal` (`{alg, to, data}`, and `parts` and `sum` when its keys are classic and post-quantum), its plaintext `brain.msg/v1 body <id>` then the text, the head salted (`brain.msg/v1 body <id> <salt>`) with `parts` | `alg` (`age`) | - | an `alg` this engine does not know: the body is not opened (said), the headers read |
| the signature of a message line | a message line's `sig` (`{alg, key, data}`): an SSH signature (sshsig, Ed25519, made by `brain.ed25519`; `ssh-keygen -Y verify` checks it), namespace `brain-msg`, over the canonical JSON of the line without `sig` ([messages.md](messages.md#the-signature)) | `alg` (`ssh-ed25519`) | - | an `alg` this engine does not know: the line reads as badly signed, refused |
| message (`brain.msg/v1`) | a line of `streams/msg/<writer>.jsonl` on a machine's branch `machines/<machine>` of the planning repo's remote ([messages.md](messages.md); wi-brain-agent-threads); fixtures `tests/fixtures/formats/msg/v1/` (strict) and `tests/fixtures/msg/msg-v1.jsonl` (a reader's tolerance) | `v` 1, on each line | kept (a reader shows the headers it knows; a line is never rewritten: the streams are append-only) | the line is skipped and counted (`brain msg` says how many); a line that is not JSON too |
| modules.yaml | a store (or the one `config.json` `modules.store` names, [modules.md](modules.md)) | none: a YAML list; each entry that carries the map (`realized_by` or `map_review`) is checked against `modules.schema.json` | an entry's other field is free; a realisation's unknown key is a note (in strict mode, CI: `brain modules --check` refuses it, `brain check` warns), and so is one in its `entry` (its page, since the release after 0.11.0: an older engine reads `entry` itself as that unknown key) | - (no `v`: a change of the schema moves the format) |
| a note's front matter | the owner's notes home, a repo of its own (`brain notes`, `brain.knowledge`) | none: a change of `notes.schema.json` moves the format | a warning of `brain notes check` (an editor's own keys, `cssclasses` for instance); the note is never rewritten | - (no `v`) |
| The owner's card | `notes/owner/card.yaml` in the personal brain ([owner.md](owner.md), `brain.owner`, since 0.13.0), written by hand or by `brain owner set` | `v` (`owner-card.schema.json`) | kept and noted in read mode, shown at the reach `personal` only; in strict mode (CI) refused by `brain owner check`; an older engine never reads the file | refused, none of its fields read |
| A section of the owner's dossier | `notes/owner/dossier/<section>.yaml` ([owner.md](owner.md), `brain.owner`, since 0.13.0), written by hand | `v` (`owner-dossier.schema.json`) | kept and noted in read mode, a section id a newer brain added too (held as confidential); in strict mode (CI) refused by `brain owner check`; an older engine never reads the file | refused, none of its lines read |
| packs.yaml | `source/packs.yaml` | `v` | a note, a top-level key and a pack's key alike (a pack's since 0.4.0: an older engine refuses a pack key it does not know, so a brain writes a new pack key only once its machines run 0.4.0 or later); the key is kept and the pack rendered as without it (in strict mode, CI: refused). A pack key whose value is a mapping is read as a target's own fields (`claude:`...): kept, with no note. A typology pack's keys (`typologies`, `layers`, `standards`, `stages`, `done`, `doors`, `roles`, `guards`, `registry`, `from`) are known from the release that ships the typology packs (0.6.0): their shape is checked, an id this engine does not know in them a note. An older engine notes the list keys as unknown, keeps `standards` and `stages` (mappings) as a target's fields with no note, and renders the pack without them: a pack `from: engine` is then read without the engine's parts, so a brain writes one only once its machines run that release. A stage gate given as a mapping and a clause of done whose `evidence` this engine does not know (a later minor's, GP-1) are a note, the gate read as its `text`, and refused by the writers ([typologies.md](typologies.md#typology-packs), « Readers tolerate, writers refuse ») | refused |
| permissions.yaml | the brain's root | `v` (`permissions.schema.json`, described: read by `brain.permissions`) | a note; an **allow** rule that carries an unknown key is left out (the key may narrow it), a deny or ask rule is kept | refused |
| personas.yaml | beside the store's `modules.yaml` (the presets of the registry, [modules.md](modules.md#presets-and-personas)), written by an import session | `v` (`personas.schema.json`, since 0.7.0) | a note, a top-level key and a preset's alike, the file kept as written (in strict mode, CI: `brain modules --check` refuses it, `brain check` warns); an older engine (before 0.7.0) does not read the file at all | refused, its other keys not judged: `brain modules --personas` reports nothing and `--check` says why |
| projects.yaml | the brain's root | none yet | a project key (`KEYS`; `standards` since 0.3.2, `parent`, `classes`, `formats` and `migrations` since 0.4.0, `lifecycle` since 0.4.1 (its `typologies` read: an older engine notes the key, refuses it in strict mode, so a registry declares it once every machine runs 0.4.1), its own keys and those of their entries a note too), a `repos:` key (`REPO_KEYS`; `tools` since 0.3.2, its slots, keys and formats a note too): a note, kept. A setting of the scope tree that no reader takes from an entry yet (`language`, `brief`, `automation`, `never`, `lock`..., brain.inherit `NODE_SETTINGS`) is not a note but an error in both modes, since the release after 0.14.0: it lands in a registry only once every machine runs an engine that reads it. `access` is a key that **narrows**: a brain that does not know it (0.2.8 and before) keeps the note (in CI: refused, so a brain repo whose CI runs 0.2.8 goes red) and reads an `access: read` entry as a full project, at the registry's root with the default store, journal and decision log, so such an entry lands in a registry only once every machine runs brain 0.3.0 or later. `aliases`, `label` and `status` (since 0.6.0, brain.projectids): an older engine notes them; `status` **narrows** too: an older engine reads a tombstone (a status other than `active`, holding no root) as a project at the registry's folder, sharing the owner's root and so refused for want of its own files when it comes after the owner's entry (listed first, it would take the root over: append a tombstone, never insert it above the project rooted at the registry's folder), so a tombstone lands in a registry only once every machine runs 0.6.0; a status this engine does not know is a note (strict, CI: an error) and the entry is never loaded. `lineage` (a list of events, brain.projectids; on any project entry, a read-only one and a tombstone) and `repos` on a tombstone (names only) since the release after 0.8.0: an older engine notes `lineage` on a live entry (strict, CI: refused) and refuses both on a tombstone as live keys, so they land once every machine runs it; this engine notes a single mapping in place of the list and an unknown event kind or key (strict: an error), so a later minor may add kinds. `perimeter` and `distribution` (since the release after 0.11.0; on a project entry and a read-only one, their value lists `PERIMETERS` and `DISTRIBUTIONS` in the lock): an older engine notes them on a live entry (strict, CI: refused) and refuses them on a read-only one, so they land once every machine and the brain repo's CI run it; this engine notes a value it does not know (strict: an error) and its readers keep it as written, so a later minor may add a value. `owned` (the files nobody edits by hand, brain.ownedpaths; since the release after 0.14.0): an older engine notes it (strict, CI: refused) and protects no path, so it lands once every machine and the brain repo's CI run it; this engine notes an entry's unknown `kind` or key (strict: an error); the commit guard and the views read the kind `generated` alone, so a later minor may add a kind. `usage` holds `warn` and `critical` beside `sessions` and `brainstorms` since the release after 0.14.0: an older engine's `brain check` refuses the two in both modes and its usage guard passes over them, and with `scopes.yaml` at `v: 2` it applies an entry's `usage` to that project alone, not to the projects under it; so this engine's check refuses each until config.json `engine.min` names an engine that reads it. A stack's keys (`stacks`, its `KEYS` and `TIER_KEYS` in the lock) are read strictly: an unknown one refuses the whole stacks registry in every mode (`brain up`, `down` and `health` exit 2), so `open` (the page a person opens, since the release after 0.11.0) lands once every machine and the brain repo's CI run it | - |
| readme.yaml | a repo's root, opt-in ([views.md](views.md), « Generated READMEs ») | `v` (`readme.schema.json`) | ignored, the file kept as written (in strict mode, CI: `brain docs check` and `brain check` report it) | refused |
| schema.yaml `templates:`, `endpoints:`, `edge_props:` | a store's `schema.yaml`, when composed from layers (`research_graph layers`); `edge_props:` since the concept layer (an edge type's `required`, `values`, `required_if`) | none: the store's schema | all optional; an older engine ignores them (its `check` then verifies no endpoints and no edge props, and `brain item link` writes an edge whatever its props or its ends' types); a rule key inside an `edge_props:` entry this engine does not know is read and left out of the check | - |
| scopes.yaml | beside config.json (config.json `scopes`, `$BRAIN_SCOPES`; [the README](../README.md#the-scope-tree)) | `v` (`scopes.schema.json`, described: read by `brain.scopes`): 2, and 1 is read | a container's unknown key: a note, kept (in strict mode, CI: `brain check --all` reports it); from `v: 2` on (the release after 0.14.0) a container holds settings its projects inherit: `usage` today (`{sessions, brainstorms, warn, critical}`, brain.governor), refused under `v: 1`, and on a brain whose `engine.min` names no engine that reads it; the others (`automation`, `never`, `notify`, `brief`, `wave_plan`, `audit`, `lock`, `language`, `capabilities`, `budgets`, `providers`, `notes_home`, `notes_share`) are refused in both modes until an engine applies them, which needs no new `v`; `quiet`, `rules` and `members` are retired (no engine ever read one; an older engine accepts eight of these names as declared); a container's `aliases` is known since 0.6.0 (brain.projectids: an older engine notes it, and does not resolve it); a container's `perimeter` and `distribution`, the default its projects inherit, since the release after 0.11.0 (an older engine notes them; strict: refused), a value this engine does not know a note (strict: an error), kept by its readers | refused: `brain check` says so; the tree itself is still built, its floors and facets hold, and no setting is read (an engine of 0.14.0 or before on `v: 2` does the same: a project's own `usage` still holds there) |
| a shift's data | the front matter of its sheet (a `.md` file), or a `.yaml` file beside a sheet already frozen, wherever a person keeps them ([shift.md](shift.md); `brain.shiftsheet`): its steps, stops, forbidden hours, what it touches, its conditions, what its freeze stands on; read by `brain shift check`, never written by the engine | `v` 1 (`shift.schema.json`) | noted by `brain shift check` (in a condition: refused in every mode, since it could be a command) | refused, exit 1 |
| SR | `records/sr/<yyyy-mm>/<id>.yaml` | `v` (`sr.schema.json`) | a warning; rewrites keep it | refused; never overwritten (`brain record backfill` counts it `sr-refused`) |
| standards catalog | the engine's `src/brain/catalogs/*.yaml`; a brain's local ones that `projects.yaml` `standards.catalogs` names ([standards.md](standards.md)) | `v` (`standards.schema.json`) | a note, the row kept; a vocabulary value this engine does not know (a profile, stage, enforcement...) too (in strict mode, CI: `brain standards check` and `brain check --all` report it) | refused: its rows are not read |
| `stream/<key>/allow.json` | the newest line of the account's lift, and the newest dated ahead of this machine's clock, as they were written (derived; their signatures are checked at each read). Beside it, two markers of the usage guard's hook: `stream/<key>/allow-fetch`, empty, whose date is the last fetch it started, and `cache/allow-remote.json`, the remote's URL git gave, kept an hour at most | `v` 1 | - | read as none: rebuilt from the stream |
| `stream/<key>/verified.json` | the signatures already checked, by the line's digest (derived) | `v` 1 | - | read as none: every line is verified again |
| template.yaml | a template's folder | `engine:` range | a note (in CI: refused), `extends` and `append` (wi-brain-project-templates) and `takes` (spec-brain-typology-packs E1 bis) included: a template that uses them names the engine that knows them in `engine:`; a graph's keys are strict: a graph's `layers` (wi-brain-graph-templates) is refused by an older engine, so a template that uses it names the engine that knows it in `engine:` | `engine:` is checked **first**: a template for a newer engine says "it needs brain >=X", not "unknown key(s)" |
| tenant export | the file a tenant mount names (`projects.yaml` `tenant: {export: ...}`), written by the tenant's brain ([tenant-export.md](tenant-export.md)); no writer nor reader in the engine yet (wi-brain-tenant-export): this row is the rule they follow | `v` (`tenant-export.schema.json`) | dropped by the reader and counted, its name and value never printed; a writer adds none (strict) | refused; the last export read is kept |
| typologies.yaml | the engine's `src/brain/typologies.yaml` (the typology catalog, [typologies.md](typologies.md)); a brain's labels and own ids in config.json `typologies` | `v` (the engine's: a brain never writes it) | - (config.json `typologies`: a key of an id this engine does not know a note, the id read; an older engine reads `typologies` itself as an unknown config.json key: a note, refused in strict mode, CI) | - |
| typology_packs.yaml | the engine's `src/brain/typology_packs.yaml` (the typology packs it ships, [typologies.md](typologies.md#typology-packs)); a brain takes one in `source/packs.yaml` with `from: engine` | `v` (the engine's: a brain never writes it) | - (a brain's pack keys are packs.yaml's, below) | - |
| `usage/allow-ended.jsonl` | the ends of the account's lift this machine has read or was given ([guards.md](guards.md#one-lift-for-the-accounts-machines-usageguardallow_scope); `brain.accountlift`), one line each, never rewritten: `at`, `machine`; no allow typed at or before the newest holds here (one dated more than 5 minutes ahead waits for its hour) | `v` 1, on each line | ignored | read by its `at` all the same: an end is never dropped; an older engine does not read the file |
| `usage/allow.json` | the owner's override of the usage guard on this machine, written by `brain usage allow` ([guards.md](guards.md#overriding-it-the-owner-only)), removed at its end: `at`, `until`, `reason`, `checks`; with `usage.guard.allow_scope` `account`, also `account`: each of the account's checks it lifts, with its allows, when each was typed and its own end (`{"critical": [{"at": ..., "until": ...}]}`), and `account_of`: the alias of the account they are for, that of the machine's default seat (empty: none declared); a machine whose default seat names another one ignores `account` | `v` 1 | ignored: an older engine, or this one with `allow_scope` put back to `machine`, takes every check of `checks` until `until`; without `checks` (0.5.0) every check but `stale` | - (not looked at) |
<!-- /fragments -->

AR lines are parsed one by one (`brain.records.parse_ar`): a line that is not a JSON object (a conflict marker, a
truncated write, a byte that is not UTF-8) or that its schema refuses is an error of `brain record check`; a line a newer brain wrote (a higher
`v`, a kind this engine does not know) is skipped and counted. Neither stops `brain sync`: the graph is built from the
other lines, and a note says how many were left out. Their ids still count as recorded, so no AR is appended twice.

### Where a session ran (SR, config.json)

An SR's `provider`, `harness`, `account` and `plan` (wi-brain-session-provenance, `brain.provenance`) are additive
under SR `v` 1: optional fields, so every SR written before stays valid and reads alike (its `harness` is its `tool`,
its provider what its model's id says, its account the config.json `usage.accounts` entry in force on its day).
`tool` stays required and is still written, the same value as `harness`, so an older engine reads a new SR as before:
the four fields are a warning in read mode, kept by its rewrites (`brain.records.keep_unknown`), and refused only in
strict mode (CI), as any newer brain's field. config.json `usage.accounts` is additive the same way: an older engine
notes it in read mode and refuses it in strict mode, so a brain repo whose CI runs an older engine sets it once its CI
runs the engine that knows it. `account` and `usage.accounts[].alias` never take an `@` nor a UUID (an e-mail address,
an account id) anywhere in it, nor a trailing newline (the patterns end on `(?![\s\S])`, read alike by ECMA and
Python), and `usage.accounts[].since` is a UTC day (YYYY-MM-DD). An SR's `seat` (wi-brain-seat-identity),
`<machine>/<harness>/<account>`, is additive the same way, its account under the same pattern and equal to the SR's
`account` when both are there; an SR without it reads as its machine's default seat. A quota reading
(`usage/quota.jsonl`) gains `account` alike, read by name. A value that breaks a schema's pattern is never
printed back, whatever the schema: the error gives its path and length; an enum's or a format's error prints a short
plain word only (no `@`, no UUID, at most 40 characters), else the length too. The token ledger
(`usage/sessions.json`) does not change: its rows are read for these fields at report time (the row's own fields
first, then what the session's snapshot captured, then config.json and the model).

### What a DDR's option touches (DDR)

An option's `touches` (wi-brain-decision-impact, `brain decision ask --touches N=ID[,ID]`): the node ids the option
would touch, settings (`cfg:...`) included, which `brain decision impact DDR` walks. Additive under DDR `v` 1, an
optional key of an option: an older engine notes it in read mode, keeps it through its rewrites
(`brain.records.keep_unknown`) and refuses it only in strict mode (CI), so a brain asks with `--touches` once its CI
runs the engine that knows it.

### Milestone kinds (the store)

A graph store's `schema.yaml` is a registered format (`store` in `SCHEMAS`, with what `brain init` writes once:
`gitattributes`, `boundary.yaml`). The kinds of milestone add no node type, edge type or status: they are props of a
`Milestone` (brain.waves), so the store's `schema.yaml` does not change. What `brain init` writes once gains two lines
for the new generated view `notes/plan_graph.md` (its `merge=brain` line and its `generated` side), which makes the
release that brings them a minor one (`docs/release.md`, « The version policy »); 0.3.0 is one already. A brain made
before keeps its own files, and its owner adds the two lines by hand (CHANGELOG, 0.3.0 « Upgrade », step 4): until
then the view merges as plain text and `boundary.yaml` reads it as `notes/**`; `brain check` passes either way.

| `props.kind` | Its members (`part_of` it) | Its props | brain check refuses |
|---|---|---|---|
| none | items and milestones, as before | `trigger`, `reached` | - |
| `wave` | work items; it is itself `part_of` a milestone or an era (a warning without one) | `seq` (its place; the id `wave-sN`), `release: X.Y.Z` (a legacy or pinned release; else computed), `shipped_as: X.Y.Z` (written by `brain wave close`), `renamed_from` and `aliases` (`brain wave rename`), `week` (optional) | a `release` that is not `X.Y.Z`, a wave with no release (nothing before it to count from), two waves of one release, a member that is not a work item, an item `part_of` two waves, a `carried_to` that names no later wave, a `carried_via` that names no wave, a reached or dropped wave that still holds an open item |
| `era` | milestones | `exit` (the Go/NoGo question, a DDR once its milestones are reached), `stage_to` and `serves` (optional, free labels) | a member that is not a milestone (a warning without `exit`, and once its exit is due) |

An item's **`props.place`** (format v1, [placements.md](placements.md)) is where it may go among the waves: `;`
clauses (`wave s11`, `after wi-a`, `with wi-b`, `own-lot`, `out later`...), an optional first clause `v1`. An unknown
clause is a `brain check` warning, the others read; a first clause `v2` or above leaves it unread, listed (« written by
a newer brain »); an engine before it keeps it as an unknown prop. A free-text placement (`props.wave_planned` and the
like) is read beneath it, never rewritten.

An item's wave is the one it is `part_of`, or, once that wave closed without it, the later one its `props.carried_to`
names (a wave's id or its release; `brain wave close` writes the id): the edge to its first wave stays, as where it was
planned. `brain wave close` carries only to a pending wave, which it creates when the release has none yet. An item carried again keeps the waves it went through
after its first, in order, in `props.carried_via` (wave ids, comma-separated): the view says it came from the last of
them, and lists it under each one's « Carried out ». In a store that holds a wave or an era, any other `props.kind`
on a milestone is refused; a store with neither is not read for kinds at all, so a store that never used them is
refused nothing new. An engine that does not know the kinds (0.2.8 and before) reads a wave or an era as a plain
milestone, and `props.carried_to` and `props.carried_via` as unknown props it keeps; no fixture guards that yet (a
manual run of 0.2.8 on such a store passed).

### Node aliases (the store)

A node's id is frozen once written; the other names it answers to are **`props.aliases`**, a list of strings, on a
node of any type (`research_graph.aliases`, wi-brain-node-aliases; a one-way door of the graph's schema: its name, its
type, its fold and its per-store uniqueness):

```yaml
- {id: wi-graph-export, type: WorkItem, status: todo, title: "...", props: {aliases: [wi-export-graph, "graph export"]}}
```

- **The fold**, for uniqueness and lookup: case folded, each run of spaces, `-`, `_` or `.` one `-`, a leading or
  trailing `-` dropped; `:` and `/` kept. `Wave_0.3.4` and `wave-0-3-4` are one name.
- **The check** (`research_graph check`, so `brain check`): each alias one line, no surrounding space, at most 120
  characters; none folds to its own id, another node's id (a generated one included) or another alias of the store.
  Ids are never checked against each other (frozen as they are). One store at a time: another store's ids are its own.
- **Edges name ids**: an edge that names an alias is refused at load like any unknown id, its message giving the id.
- **Compatibility**: it is a prop, so no file changes shape. An engine before it keeps `aliases` as an unknown prop and
  reads the store as before (it only does not resolve them); this engine reads every older store unchanged (no node
  had the prop). `brain wave rename` writes the old id there as well as in `renamed_from`, which stays the provenance.

### Setting ids (the store)

A Setting node's id (`brain.settingnodes`, wi-brain-config-key-nodes; a one-way door of the graph's schema, the
settings layer v1) is **`cfg:<project>:<file>:<dotted.path>`**:

- `<project>`: the project's registry id, so two brains' settings never share an id;
- `<file>`: the settings file's token, `config` (`config.json`) or `permissions` (`permissions.yaml`); `projects`,
  `packs` and `mcp` are kept for those registry files once each has a schema, and a later file takes a new token;
- `<dotted.path>`: the key's parts joined by `.`, each written as is when it is `[A-Za-z0-9_-]+`, else every other
  character percent-encoded byte by byte (UTF-8, `%2E` for a dot), so the id reads back to one path
  (`brain.settingnodes.parse_id`).

The id follows the key, not its birth: a key a config migration renames gets its new id, its old ones in
`props.aliases`, and `brain sync` rewrites the hand edges that name an old one (the rename table,
`brain.migrations.renamed`). Its files are `nodes/_generated_settings.yaml` and `edges/_generated_settings.yaml`, a
view a branch carries (docs/views.md). An engine before the settings layer reads a store that holds them as one
whose schema declares a type it does not generate: it loads them, never writes them.

### A node's own files (the store)

A node of the work layer (`WorkItem`, `Spec`, `Milestone`) may live in **`nodes/<id>.yaml`**, a YAML list holding that
one node in the flow style the writers use, and the curated edges it is the source of in **`edges/<id>.yaml`**
(`brain.graph`, `brain.graphsplit`, wi-brain-graph-file-per-item; a one-way door of the store's layout, decided by its
ADR). Two lot PRs then collide only when they edit the same item, where every one used to write `nodes/work.yaml` and
`edges/work.yaml`.

- **No key and no version.** Every engine already reads every `nodes/*.yaml` and `edges/*.yaml` (the loader, `brain
  graphs`, the features and the docs graph glob them), so a store split by this engine is read by an older one, and
  a node an older engine appends to `nodes/work.yaml` afterwards leaves the store valid (`brain graph split` moves it
  on its next run). An older engine's YAML memo holds 1,024 files: it reads a split store from disk on each pass
  (measured on a store of 2,317 files: 4.7 s a pass against 0.5 s with this engine's 8,192), so a brain is split once
  its machines run this engine.
- **The writers route by what the store holds**, not by a key (`research_graph layers upgrade` writes `schema.yaml`
  from its known keys and would drop one): a node of these types given to `nodes/work.yaml`, the default or named
  (`brain item add`, `brain task`, `brain wave`, `brain milestone`, `brain audit`, a lesson's proposal), goes to its
  own file once the store holds a node of any of these types in its own file; an edge given to `edges/work.yaml`
  whose source has its own node file goes to `edges/<source>.yaml`. Any other file named (`--file`, the features',
  lessons' and premises' files) is kept. A new own file takes the shared file's line endings.
- **An id that cannot name a file** stays in the shared file: a character outside `A-Z a-z 0-9 . - _`, a leading `_`
  or `.`, a trailing `.`, more than 120 characters, a Windows device name (`con`, `nul`, `com1`...), or the name of
  another file of `nodes/` or `edges/` (a layer's, never written into). An own file holds that node alone (`nodes/`)
  or edges whose source it is (`edges/`); anything else under that name is a layer file.
- **The migration** is `brain graph split` (a plan, then `--write`): each such node of a hand-written node file (never
  a `_generated_` one) moves to its own file, its block's text as it was; each edge of `edges/work.yaml` whose source
  has or gets its own file moves to that source's, under the dated note (`# <day>: ...`) it was written under; a note
  left with no edge goes. The whole result is parsed again first (the same nodes, each once, and the same edges, else
  nothing is written, exit 1). The own files are written before the shared ones, each through a temporary file then
  a rename: a run cut between two writes leaves a node in two files, which the loader refuses as a duplicate, and the
  next run resumes it (a node or an edge already in its own file, equal, is only taken out of the shared file; a node
  whose two copies differ is refused, both kept).

### A log's fragments (the journal, the decision log)

A journal (`notes/journal.md`) or a decision log (`notes/decisions.md`, `notes/scientific_decisions.md`) may be kept as
**one file per entry** in the folder of its name, `notes/journal/` and `notes/decisions/` (`research_graph.fragments`,
`brain.notes`, wi-brain-log-fragments; a one-way door of the logs' layout, decided by its ADR; the contract
`log-fragment` of the registry). Two lot PRs that each add an entry then add two files: GitHub merges them without the
merge driver, which it never runs, where every one used to append to the same end of the same file.

```markdown
---
format: 1
kind: adr
at: 2026-12-10T18:03:11.000000Z
---

## 2026-12-10 — The title

**Context.** ...
```

- **The switch is the folder.** `brain journal add` and `brain adr new` (and `brain decision apply`, `brain close`'s
  journal line) write a fragment once the log's folder exists, and never touch the legacy file again; without the
  folder they append to the log as before. A folder needs a file to be in git: its `README.md` (any file without a
  front matter) is not a fragment. No key in `config.json`: what the repository holds says it, as for a node's own
  files.
- **Its name is its id**: `<kind>-<date>-<slug>.md`, research_graph sync's id for its heading (`adr-2026-12-10-the-title`),
  `-1`, `-2`... when the log, in either form, already holds it. Two branches that each add the same title the same day
  collide on the file name, a real conflict. Its ADR node anchors at the fragment's own path
  (`notes/decisions/<id>.md#<date>-<slug>`), which an older engine resolves too.
- **The front matter**: `format` (this format's version, `1`), `kind` (`journal`, `adr` or `sdr`), `at` (when it was
  written, UTC: the order of a day's entries) and, for a continuation, `continues`. **A key it does not know is kept
  and read**, reported as a warning by `brain check`; **a newer `format`** is read as text (its heading and its body)
  and reported as a warning: upgrade the engine. A fragment with no heading, a kind other than its log's, an id that is
  not a portable file name or not the one its heading gives, and a continuation of an entry the log does not hold are
  errors of `brain check`.
- **A continuation**: `brain journal add` without `--title` writes the lines as a fragment of their own,
  `<entry id>.cont-<HHMMSS>-<4 hex>.md`, with no heading and `continues: <entry id>` (the day's last entry, in either
  form): two lots that add lines to the same entry still write two files. On another branch than the default one, an
  entry the default branch holds already (another stream's, as last fetched) is never continued: the day's last entry
  of the branch's own is, else the command asks for `--title`.
- **The order**: the legacy file's entries as they are, each followed by its continuations; then the fragments by
  (date, `at`, id), each followed by its continuations by `at`. `brain journal last`, `brain adr show`, `brain resume`,
  `brain digest`, `brain adr revisit` and `target`, the pins, the review's decision gate (a head's fragments through
  `git ls-tree`), the MCP server's decision index, `brain status`, an AR's ADRs (`added_adrs`, the fragments a commit
  added) and research_graph's coverage and ADR stubs read both forms in this order (`brain.notes.log_text`,
  `log_sections`).
- **A fragment is written whole or not at all**: a temporary file beside it, then linked to its name, refused when the
  name is taken; a line matching a secret pattern is refused, as in the log.
- **No migration of the legacy file**: it stays as it is, frozen; the merge driver's log kind keeps merging it for an
  older branch. `brain check` scans the fragments' folders for conflict markers too.

### Doc fragments (a document's lists)

A list of a Markdown document that every PR appends to (the README's read commands, the formats' table above) is kept
as a folder of one file per entry, and the document's region is assembled from it (`brain.docfragments`,
wi-brain-engine-hot-files; the grammar is `doc-fragments/v1`). A region is two whole lines outside any code fence:

```text
<!-- fragments: docs/fragments/readme-reading -->
... what brain doc-fragments --write assembles, never edited by hand ...
<!-- /fragments -->
```

The folder is relative to the document's own. Between the two lines: the folder's `_head.md` when it has one (a
table's header, a code fence's opening), then every other `*.md` of it in the order of its file name, then its
`_tail.md`; each file's text without its trailing newlines, one after the other, or with a blank line between the
fragments when the start line ends with the word `blank`. A fragment is named after its subject (`graph-export.md`,
`config-json.md`), never numbered: two PRs that each add an entry then insert their lines where each name sorts, and
two names rarely sort side by side, so git merges both documents as it merges both folders (the measure: 17 of 35 PRs
on this file over 2026-11-26 to 2026-12-11 changed the formats' table, 8 of the README's 12 changes to « Reading a
brain » its command list). Two entries that do sort side by side conflict on the document alone: take either side,
then `brain doc-fragments --write`.

`brain doc-fragments` checks every tracked or untracked `*.md` of the repository that holds a region (or the FILEs
given) and exits 1 when a region is not what its folder assembles, or a marker is wrong: a region with no end, an end
with no start, a start inside a region, a word after the folder this grammar does not know (refused, never guessed: a
later grammar may add one), a folder missing, empty or outside the repository, a fragment holding a marker line,
and a fragment (or `_head.md`, `_tail.md`) that is a symbolic link, which could bring a file from outside its folder
into the document. Every file, the document and its fragments alike, is read one way: UTF-8, a leading byte-order
mark taken off, CRLF and a lone CR read as LF; the check and the writer split the lines alike, so neither a BOM nor a
stray CR passes the check while it changes the document. `--write` assembles the stale regions in place (the
document's own BOM and CRLF put back), and writes nothing while a marker is wrong. The engine's
suite runs the same check on its own documents (`tests/test_docfragments.py`), so CI's `brain` job fails on a region
edited by hand or left stale.

### Task fields (the store)

A WorkItem or a Milestone that is its owner's task carries seven optional props (`brain.tasks`, wi-brain-task-fields,
spec-brain-career-life 5.3; a one-way door of the store's format, decided by its ADR). They are props, so no file
changes shape and no node type, edge type or status is added:

```yaml
- {id: wi-renew-passport, type: WorkItem, status: todo, title: "Renew the passport",
   props: {typology: life, due: 2027-01-15, due_source: owner, scheduled: 2026-12-10, area: admin,
           context: "@home", waiting_for: "the photo booth's prints"}}
- {id: wi-water-plants-2026-12-06, type: WorkItem, status: todo, title: "Water the plants",
   props: {typology: life, scheduled: 2026-12-06, every: "weekly:sun", recurs_from: wi-water-plants-2026-11-29}}
```

| Prop | Its grammar | Obsidian Tasks (Dataview fields) | RFC 5545 VTODO |
|---|---|---|---|
| `due` | a day `YYYY-MM-DD`, or a day and a time with its zone `YYYY-MM-DDTHH:MM[:SS]Z` or `+HH:MM` (a time without its zone is refused) | `[due:: 2027-01-15]` | `DUE;VALUE=DATE:20270115`, or `DUE:20270115T090000Z` |
| `scheduled` | a day: when the owner plans to do it | `[scheduled:: 2026-12-10]` | no standard property: `X-BRAIN-SCHEDULED;VALUE=DATE:20261210` |
| `start` | a day, or a day and a time with its zone: not before | `[start:: 2026-12-01]` | `DTSTART` |
| `every` | `daily`, `weekly`, `monthly`, `yearly`; `weekly:mon[,thu...]`; `monthly:N` (1 to 31; a shorter month takes its last day); `every N days`, `weeks`, `months` or `years` | `[repeat:: every day]`, `every week on Monday, Thursday`, `every month on the 1st`, `every 3 days` | `RRULE:FREQ=DAILY`, `FREQ=WEEKLY;BYDAY=MO,TH`, `FREQ=MONTHLY;BYMONTHDAY=1`, `FREQ=DAILY;INTERVAL=3` |
| `area` | an area id (lowercase letters, digits, `-`) | a tag, `#area/admin` | `CATEGORIES:admin` |
| `context` | one or more `@words`, separated by spaces or commas | a tag, `#context/home` (a tag holds no `@`) | `CATEGORIES:@home` |
| `waiting_for` | one line of free text, 200 characters at most | none: kept in the line's text | `STATUS:IN-PROCESS`, the text in `X-BRAIN-WAITING-FOR` |

The item's own keys map too: its title is the line's text (`SUMMARY`); its status `todo`, `doing`, `blocked`, `done`
and `dropped` is `- [ ]`, `- [/]`, `- [ ]` (blocked stays open), `- [x]` and `- [-]` (`NEEDS-ACTION`, `IN-PROCESS`,
`NEEDS-ACTION`, `COMPLETED` with its `COMPLETED` time, `CANCELLED`); its priority P0 to P3 is `[priority:: highest]`,
`high`, `medium`, `low` (`PRIORITY:1`, `3`, `5`, `7`); its id is VTODO's `UID`. An RRULE outside the subset (an
`UNTIL`, a `COUNT`, an hourly `FREQ`, a `BYSETPOS`) has no `every`: an importer keeps the task without it and says so.
This table is the contract of the import and the export.

**The VTODO export** (`brain agenda --ics FILE`, `brain.vtodo`, wi-brain-tasks-interop) writes the owner's tasks, open
and closed, as one RFC 5545 calendar. It only reads the stores. A milestone `pending` or `reached` is `NEEDS-ACTION` or
`COMPLETED`; a task put aside (`deferred`) is not written; `COMPLETED` is the day of closing at noon UTC. Beyond the
table, for what RFC 5545 asks of the dates:

- `DTSTART` and `DUE` have one type, and `DUE` is the later: a `start` takes the type of the `due` (its day as written,
  or that day's midnight in the due's zone), and one that is not before it is no `DTSTART`. `X-BRAIN-START` holds the
  `start` whenever `DTSTART` does not say it exactly.
- A recurring task has its `RRULE` only when an application repeats it as `brain task done` does. The date that
  command moves, the first of `due`, `scheduled` and `start`, is then on the rule's days: under a rule that names days,
  or goes by months or years, the same day in UTC; under a monthly one, not after the 28th; under a yearly one, not 29
  February. It is `DTSTART`, unless it is the `due`: the occurrences are then equally spaced, and `DTSTART` is the `start` when it is on the rule's days, else the
  occurrence before the `due`. Otherwise (a `due` every month, every year or on several days of the week, among
  others) the task's own dates are written alone. `X-BRAIN-EVERY` always holds `every` as written. A closed task has
  no `RRULE`: its next occurrence is another item.
- An id two projects share is written once, the second said. A date outside its grammar is not written, an `every`
  outside it only as `X-BRAIN-EVERY`; their task is.
- A status the table has no word for (a milestone's `active`, say) is not written, and its task is named.
- Nothing confidential or stricter is written: a project under such a class floor, every store it lists or that is
  inside its root or a checkout its `repos:` or `production:` name (a project registered deeper, or at the same root,
  keeps those it lists; a checkout named so that an entry is registered at is that entry's), the items it keeps in another project's store (`backlog:`), and a store `config.json` classes
  so ([README](../README.md), « The tasks in a calendar », says what the registry cannot place). No file is written while the strict checks (an unknown key is an error, in every mode, and
  so is a key written twice) find one in `config.json`, the registry or the scope tree, nor while a store of the scope
  does not parse, nor, when a project or a store of the scope is not here, over an export that holds tasks no store of
  this machine holds.

The import, and the adapters of a service (CalDAV, Todoist, TickTick), are not built.

- **Where they are checked.** On a task: a WorkItem or a Milestone whose kinds take the owner's clause of done (the
  `life` pack's, [typologies.md](typologies.md#the-definition-of-done-by-typology): its `props.typology`, else its
  project's `lifecycle.typologies`), or one that carries `every`. A value outside its grammar is a note in read mode
  and an error in strict mode (CI) of `brain check`. On any other node they are props as any other: a store that
  used `start` or `context` with another meaning reads as it did. A project's own list of areas (LIFE-6's short
  list) is a later item's: today an area is an id.
- **`due` is the deadline's prop** ([gates.md](gates.md)): the forecast and the ranking read its day as before, and
  `brain check` asks a due for its `due_source`; `brain task` writes `due_source: owner` beside the due it is given.
- **A recurring task, once done, writes its next occurrence as a new item** (`brain task done`; no rewrite of
  history): the same title, task fields, kinds and priority, the same `part_of` edges, `recurs_from` naming the item
  done. Its first date of `due`, `scheduled`, `start` moves to the first day the rule gives after it that is after
  today (a missed occurrence is skipped, never written; a plain `monthly` or `yearly` keeps its anchor's day of the
  month, a shorter month taking its last day), the others by as many days; a task with no date is scheduled
  on the rule's first day after today. Its id is the task's, its trailing day replaced by the new one
  (`wi-water-plants-2026-12-06`).
- **Compatibility.** A later engine may widen a grammar (another recurrence, a field of its own): this engine notes a
  value it does not read in read mode and keeps it, an error only in strict mode (CI); `brain task` writes none, and
  `brain task done` refuses to write the next occurrence of a recurrence it does not read (`brain update`). An engine
  before the fields keeps them as unknown props and reads the store as before (it only does not check them, and a
  `due` with a time reads its day alike).

## Machine-local state: `brain.stateio`

A **truth-local** file lives under `$BRAIN_HOME` on one machine, with no git behind it: losing it loses a record
nothing else keeps. Such a file is read and written through `brain.stateio` (`load`, `save`), which:

- reads a missing file as an empty record;
- **sets aside** a file that is not JSON, not an object, or not the shape its owner expects: it is moved beside
  itself as `<name>.unreadable-<UTC stamp>` (a line on stderr names it) and the record starts afresh. It is never
  replaced by `{}` and saved over. Only a command that writes the file sets it aside: a read-only one (`brain
  status`, the cockpit, a plan, a dry run) reads it as empty and moves nothing. A byte that is not UTF-8 counts as
  not JSON, and a file a writer replaced between the read and the move is read again;
- reads a file whose `v` is above the engine's (or is not an integer) as it is, but treats it as **read-only**: the
  command that would write it refuses up front, « written by a newer brain (v N, this engine knows v M): brain
  update »; an OSError other than a missing file (a lock, a permission) is read-only too, and nothing is moved;
- reads a file whose `v` is below the engine's, in a format of `brain.migrations`, with its pending steps run in
  memory, so the next save writes a `v` its data has; one no step reaches is `behind`, read-only (« Migrations »);
- **writes** a backup first, `<name>.bak` beside the file (the same folder, so the same store and data class; a file
  under `$BRAIN_HOME/secrets` is never copied), then a temporary file, synced and moved over the file
  (`os.replace`, tried again for a second while Windows refuses it because a reader holds the file open). The `v`
  on disk is checked again just before: a newer brain that wrote since the load wins;
- keeps the keys it does not know (a newer brain's additive ones) through the round trip.
- with **integrity** on (config.json `integrity.sidecars: true`, or `BRAIN_STATE_INTEGRITY=1`; off by default),
  writes a sidecar beside each file it saves, `<name>.sha256` (`{"v": 1, "sha256", "size", "mtime_ns"}`), and
  checks it at each load. A file whose size and mtime are its sidecar's but whose sha256 is not (bit rot, or a write
  outside the engine that kept both) is set aside as above, its sidecar beside the copy, with a line on stderr: the
  copy is kept, never saved over, and the record starts afresh. A file whose size or mtime differ was written since by
  another writer (an older engine after a rollback, which does not know the sidecar): it loads, and the next save
  writes a fresh sidecar. A missing sidecar (every file written before) loads as it always did. With integrity off, a save removes a sidecar left from before, so none goes stale. A
  sidecar is a leftover of its store (`classes.HOME_TRANSIENT`), never a name of its own; an older engine's `brain
  check` notes a top-level one (`tui.json.sha256`) as a name no store covers, a note that never fails. The old
  sidecar goes just before each write, and the new one is made from the file's bytes and stat read through one
  handle, so a writer cut short or racing another never leaves a sidecar that does not describe its file.

Each of these paths can be played on purpose: `BRAIN_FAULT=write[@<glob>]:disk-full` or `:killed` fails the atomic
write or ends the process before the move, `BRAIN_FAULT=read[@<glob>]:corrupt` reads a file as corrupt bytes (the
disk unchanged), and `BRAIN_NOW` moves the clock the set-aside stamps and the log months read (`brain.faults`; the
package README, « A virtual clock and injected faults »).

`v` is the top-level integer `v`; a file without one is read as version 1. A record keyed by names (schedules,
projects) keeps its `v` 1 unwritten, so that brain 0.2.5, which reads every key as a name, still reads it.

| File | Version | What the engine does when it cannot write it |
|---|---|---|
| `schedules/installed.json` | `v` 1, unwritten | `brain schedule install --apply` prints the plan and refuses (exit 2) |
| `alerts/state.json` ([alerts.md](alerts.md)) | `v` 1, unwritten | the notify pass sends nothing (« nothing sent: ... »), since sending without a record would send again each pass |
| `vault/state.json` | `v` 1, written from 0.2.6 | `brain vault seal`, `canary` and `drill` refuse before any work; `status` and the health still read it |
| `usage/sessions.json` | `v` 2 (`LEDGER_V`, apart from the scanner's `SCAN_V`, which only rescans rows; `SCAN_V` 4 adds a row's `tooling` and `refused`, the usage counters by tool id: additive, a row without them, its transcript gone, is read from its `tools`, `commands` and `skills`; an engine of `SCAN_V` 3 rescans a v4 row whose transcript exists and writes it back as v3, so the newer engine rescans it once more: run one engine per machine; from `SCAN_V` 4 on, a newer scanner's row is kept; `SCAN_V` 5 adds a row's `spend`, where its tokens go: the messages and their cost by context bucket, the cost by token kind, the base, the hand-over simulation and the outputs' downstream cost, the main thread's and the agents' apart, which `brain usage --by context` and `--by output` read: additive, a row without it is counted apart as scanned by an older scanner; `SCAN_V` 6 adds to each agent label of a row's `agents` (the subagents' and each workflow run's labels) its `models` (`{model: count}`) and its `roles` (`{role: {count, cost, models}}`: the label's agents apart by role, since one label can serve several), which `brain usage --by role` reads against `brief.agent_models`: additive, a label without `roles` counts under its `role`, else `-`) | `brain usage` brings the rows up to date in memory and says on stderr that it saved nothing |
| `tui.json` | `v` 1 (beside the older `cockpit: 1`, kept) | the cockpit shows the saved views but does not remember new ones (« brain tui: ... written by a newer brain ... the views are not remembered ») |
| `memory-sync/state.json` | `v` 1 | the memory sync refuses before any fetch: `last.json` says « failed » and the alert names brain update |
| `ship/queue.json` | `v` 1 | `brain ship` refuses to queue a PR or to run the merger (exit 1, the refusal said); `--list` still reads it |
| `night/queue.json` | `v` 1 (`nightqueue.V`) | `brain night add` and `remove` refuse (exit 2, the refusal said); `brain night run --apply` starts no lot (the digest says blocked); `list` and `plan` still read it |
| `handover/successions.json` | `v` 1 (`handoverclaim.V`; `notes`: a hand-over note's file name to its row, `from`, `task`, `successor`, `offered_at`, and `claim` with `host_id`, `session`, `machine`, `at` once a session took it) | `brain handover claim` gives no note and `write --successor-task` offers none (exit 2, the refusal said; a plain `write` still writes the note, then exits 2 since an earlier offer may stand), for a newer `v`, a record without `notes` or a claim that names no session as for a file that cannot be read, which is never set aside here: started afresh, it would give a note twice. An older engine does not read the file: it writes notes as before |
| `night/digest-<run id>.json` | `v` 1 (the run id its start in UTC, `2026-12-12T010000Z`; written whole after each lot of the run, not through `brain.stateio`, every string through `brain.secretscan`; its Markdown beside it) | none: a digest is written once; `brain night digest` reads any `v` and prints the keys it knows |
| `owner/pushback.json` | `v` 1 (`pushback.V`; `state`: `on`, `off` or `snoozed` with its last day `until`, and `at`; without a `state` the card's default holds; [owner.md](owner.md#the-push-back)) | `brain owner pushback` refuses (exit 2, the refusal said); `brain owner show` still reads a newer one's `state` when it knows it, else the card's default. An older engine does not read the file |
| `formats/<project>.json` | `v` 1 | `brain formats check` runs and reports as usual, and remembers no result: each check runs again next time |
| `release/verified.json` | `v` 1 (derived: written whole by each verify, not through `brain.stateio`; `started`, `partial` and `skipped` added after 0.12.0, which that engine and those before it ignore: they read a partial verify as passed) | `brain release verify` runs and reports its checks, says it recorded nothing and removes the previous record, so `brain release status` reads no verify on this machine rather than an older pass |
| `vault/device.json` | `v` 1 (`keystore`: where the key is kept, read to find it again; 0.12.0 and before ignore it, [vault.md](vault.md#the-keystore-is-chosen-by-itself)) | `brain vault device init` (`--rotate` too) and `device forget-previous` refuse before the keystore is touched |
| `sessions/<id>.json`, `<id>.state.json` | `v` 1 (the SR's schema, `capture.SR_V`; `STATS_V`) | the Stop hook writes neither (a newer brain's session) and logs nothing |
| `sessions/<id>.report.json`, `<id>.plan.json` | `v` 1 (the report's optional keys since 0.12.2: `roles`, an item's id to `delivered`, `acted`, `assigned` or `mentioned`; `items` on a pull request the session opened, the ids it delivers; `work`, what the roles come from: `wrote`, `claimed`, `closed`, `unproven`, `opened`, `titles`. `items` stays the list of ids, those worked on first, and an older engine ignores the rest) | `sessions.write_report` returns None, the plan hook keeps the file |
| `sessions/<id>.background.jsonl` | `v` 1 per line (`background.V`; append-only: `started` lines, the capture hook's, with `task`, `tool`, `output`, `pid`, `pgid`, `start`, `boot`, `command`, and `stopped` lines, the SessionEnd reaper's, with `task`, `pid`, `by`, `killed`; brain.background, docs/guards.md « A search over the whole machine, and the background commands a session leaves ») | none: each line is appended under the folder's lock; a reader skips a line it cannot parse and a line of another `event` |
| `budget/<session>.json` | `v` 1 | the budget watch gives no notice and sets its mark `IDLE_S` ahead, so bash starts no Python meanwhile |
| `spool/spool.json` | `v` 1 (`spool.INDEX_V`) | `brain spool push` refuses before sealing anything (exit 2; `--dry-run` only reads it); `status` and `brain health spool` still read it |
| `blob/blob.json` | `v` 1 (`blob.INDEX_V`; [blob.md](blob.md)) | `brain blob put`, `send` and `free --apply` refuse before sealing or sending anything (exit 2); `status`, `verify`, `get` and `brain check` still read it |
| `session-archive/index.json` | `v` 1 (`sessionarchive.INDEX_V`) | `brain session-archive run` refuses before reading a transcript (exit 2; `--dry-run` only reads it); `status` and `brain health session-archive` still read it |
| `claims/held.json` | `v` 1 (`claims.HELD_V`; the claims this machine took, for the Stop hook's renewal) | `brain claim` claims, renews and releases on the remote as usual and says on stderr that the record was not written; the hook then renews nothing (`brain claim --renew` does) |
| `stream/<key>/state.json` | `v` 1 (derived: the last push and fetch of the seat stream) | read as none: `brain stream` says never, and the hook's fetch period starts over |
| `stream/key.json` | `v` 1 (the message key's public facts) | `brain msg key` shows no key facts; the key in the keystore still opens the bodies |
| `stream/inbox.json` | `v` 1 (derived: the headers the SessionStart hook reads, per store) | the hook says nothing until a `brain msg` command of this engine rewrites it |

`tui.json` keeps the keys this engine does not know at each level it names (the top level, `panels`, `tabs`,
`columns`, `settings`, `settings.titles`): a newer brain's panel view, tab or setting survives a save of this one. Its
`settings` are `theme`, `tz` (`local`, `utc`), `lang` (`en`, `fr`), `titles` (a free title per panel), `scenarios` (the
saved changes of plan, `{project: {name: [change]}}`, kept by the what-if dialog), and `refresh`
and `probe` (seconds, from 0.25 to 86400; a value of another type or out of that range is left out), `terminal` (`auto`, `wt`,
`powershell`, `suspend`, or a command with `{cwd}`), `icons` (`auto`, `glyphs`, `words`), `typing` (`off`, `on`) and
`favourites` (a theme per key, `1` to `3`), the others edited by the cockpit's settings tab. A
key it knows is its own: a title the owner removed is removed. `budget/<session>.json` is written by the hook's Python
only (bash reads its `.mark`), once per check, never per tool call: the backup and the synced write cost about 10 ms
there; the prune of states older than `KEEP_DAYS` takes their `.bak` and set-aside copies too.

### Foreign files: Claude Code's settings

A file another tool owns is edited in its own keys only (spec-brain-data-compat §1, class foreign).
`brain.stateio.read_foreign` refuses one that cannot be read (a lock, a permission), is not JSON or not an object
(« fix it by hand first »): it is never set aside nor replaced. `write_foreign` refuses a file that changed since it
was read (its owner wrote it meanwhile: « run the command again »), backs it up (beside itself, or into a folder of
`$BRAIN_HOME/backup` the caller names: `backup_home`, the last 10 copies per file, none when the bytes did not change),
then writes atomically.
A symbolic link (a settings file kept in a dotfiles repo) is written through: the file it points to changes, the link
stays. `permissions.ClaudeCode.write` (`brain permissions render --write`, `--level session --out`) goes through
them; a file of a git work tree (a project's committed `.claude/settings.json`, its `.claude/settings.local.json`, which
Claude Code gitignores) is backed up under `$BRAIN_HOME/backup/<project>-<key>/<its folder>` (the project named by its
main checkout's folder and keyed by eight hex digits of its git common dir's path, so two repos of one name never share
a folder; a linked worktree's copies under `worktrees/<folder>-<key>`; `permissions.home_backup_dir`), never beside
itself, so git status stays clean; an untracked `<name>.bak` an older engine left beside it moves there first, its time
as its stamp (a tracked one stays). Any other file is backed up beside itself. The user file, `~/.claude/settings.json`,
is the owner's act: `install.ps1 -Apply` writes it, with the same policy in PowerShell (`Read-ForeignJson`,
`Write-ForeignJson`: a file that is not a JSON object stops it, an empty one is read as missing, a backup
`settings.json.bak`, a temporary file that replaces it).

### The machine's files

`<BRAIN_HOME>/machine.json` (`v: 1`, truth-local, `brain.machine`): `name`, `anchor` (a sha256 of the OS install's
id and family, never the id), `local_id`, `since`, and `asked` (the date each doubt was first shown). Written once at
first sight; a doubt never rewrites it. `seats` (wi-brain-seat-identity, `brain.seat`), additive: a list of
`{account, harness, provider, plan, default}`, the accounts that work on this machine, written by `brain seat set
--apply` alone (every other key kept); an older engine reads the file as before (it reads its keys by name), and an
entry whose account is not an alias is skipped, never used. An entry's `login` (wi-brain-seat-account-detect, in the
version after 0.12.1), optional: 64 hexadecimal digits, `sha256("<the account's id, lower case>\0claude account")`,
the Claude account the seat names, never its id; another value reads as none. An engine up to 0.12.1 does not see it,
and its own `brain seat set --apply` writes the entries back without it: the seats then read as before, until
`--login` is given again. `<BRAIN_HOME>/cache/seat-unkept.json` (derived): `{<login>: <UTC day>}`, the accounts no seat
keeps that a session's start has said today. `<BRAIN_HOME>/facts.json` (`v: 1`, derived): `machine`, `at` and `facts`,
`{fact: {value, source}}` with `value` true, false, a text or null (unknown) and `source` agent, probed,
`nodes-file@<ref>:<sha256[:12]>`, declared or unknown; rewritten by each `brain doctor`. The status document's `brain`
block gains `hardware` (`ecc`, `battery`, each true, false or null, and their sources), an optional key.

`config.json` `hosts.<machine>` is the machine's entry: its identity (`anchor`, `local_id`, `aliases`), its declared
facts, where its tools live (`tools`) and its recipe, what `brain launch` settles it to (wi-brain-launch-recipe, in the
version after 0.12.0): `repos_root` (since 0.11.0), `profile` (`{base, components}`), `projects`, `harnesses`,
`schedules`, `github` (`login` or `token`, the kind alone), `item` and `install` (`[{name, project, argv, apply, expect,
about}]`). Each key is optional and the entry is closed: an engine older than a key notes it and works as before (the
whole registry planned, the schedules installed, `tier` read), and refuses it in strict mode, so a brain writes one
once every machine and its CI run an engine that knows it. `brain.launch.check` judges what the schema cannot: the
projects named, the regular expressions, an install command's project held by the machine.

`<BRAIN_HOME>/launch/report.json` (derived, `brain.launch`) is the last `brain launch --apply`'s report, a
`lifecycle.report/v1` document; `brain queue` reads the owner's gestures it left. One that does not read, of a higher
`v` or of another machine is no entry: the next apply writes it again.

The compiled content (`brain.compiled`, wi-brain-compiled-content; derived, rewritten whole by each `brain rules
compile`, never edited): `<BRAIN_HOME>/content/current/` holds `config.json`, its `rules` and its
`rules_diff.subjects` at the ref's commit, each at its path in the repo, with `sha` (one line) and `meta.json` (`v: 1`,
`ref`, `sha`, `at`, `fetch`, `files`). `<BRAIN_HOME>/compiled/` holds `stamp` (the job's time in epoch seconds, one
line: the hooks read it in bash builtins), `paths.tsv` (`<folder>\t<project>` per line, the folder lowercased and `/`
separated, the longest first), `state.json` (`v: 1`, `at`, `ref`, `sha`, `fetch` ok, failed, frozen or skipped,
`fetch_error`, `fetched_at`, `projects`, `over`), and one folder per project (`_default` for a folder of no project):
`global.txt`, `machine.txt`, `project.txt`, `subagent.txt`, `index.md` when a preference was held out, and
`meta.json` (`v: 1`, the levels' sizes, caps and units, `held`). The hooks read the text files only, never a `v`: a
later layout that changes them takes another folder name. `<BRAIN_HOME>/heartbeat.json` (`v: 1`): `machine`, `at`,
`engine`, `engine_min_ok`, `rules` (`sha` cut to 12, `fetch`, `at`) and `memory` (the last sync's `at`, `result` and
counts): counts and filtered names only (`[a-z0-9._-]`, 60 characters), no path, URL, note name or identity. `brain
status --machines` reads it, and a `machines/<name>/heartbeat.json` on each `origin/machines/<name>` branch (their
publication is brain adopt's, S6); one of a `v` it does not know is skipped.

### The log class: rotation and retention

A log is appended to, never rewritten. A JSON-lines ledger (the exec, capture, guards, queue, answers and cockpit
ledgers, the quota readings, the session starts, the notify audit and its held messages) is appended by `brain.timing.append_text`: one write, under an
exclusive lock on `exec.lock` in its folder, a last line left without its newline closed first (on Windows the C
runtime's append is a seek then a write, so two writers without the lock lose and mix lines); a signal that
arrives during the write waits for its end (`brain.shutdown.critical`), as it does during `stateio.write_atomic`. The single-instance
locks (the interactive cockpit, the alerts pass) are `<BRAIN_HOME>/locks/<name>.lock`, with the holder's pid and start in
`<name>.json` beside it (machine-local, never synced). The machine's test-worker pool (brain.testpool) keeps one
holder file per running suite, `<BRAIN_HOME>/locks/tests/<token>.json` (`format` 1: `pid`, `pstart`, `session`,
`host`, `workers`, `wanted`, `started`, `what`, `token`, and `released` when its run could not remove it; an unknown
key is kept and ignored), written under `locks/tests-claim.lock` and removed when the run ends; a holder whose pid is
gone, or marked released, is reclaimed (machine-local, never
synced). `brain.stateio.rotate_log` runs before a line is appended: a log last written
in an earlier month (UTC) moves aside as `<stem>-<YYYY-MM><suffix>`, one past 1 MB the same way under this month
(`-<n>` when that name is taken), then the monthly files past the class's retention go (`prune_months`). Hooks rotate
at the same time without a lock: the move never replaces an existing file (a rename that refuses one on Windows, a
hard link elsewhere), and a name taken meanwhile makes it look at the log again, so a rotated month is never written
over. Each class keeps (`stateio.LOG_RETENTION`, this month counted):

| Class | Files | Kept |
|---|---|---|
| errors | `ledger/errors.log`, `ledger/errors-YYYY-MM[-n].log` | 6 months |
| timing | `ledger/engine/exec-[bash-]YYYY-MM-DD.jsonl` (brain.selftime, the hooks' `exec-bash-`; one a day since 0.7.1, the months' `exec-[bash-]YYYY-MM.jsonl` before still read), `ledger/engine/error-YYYY-MM.jsonl` | 3 months |
| machine | `ledger/machine-YYYY-MM-DD.jsonl`, `.jsonl.gz` past two days (`brain sample --tick`, one line a minute; `brain.sampletick.compact`, not `LOG_RETENTION`) | the last 30 days that have samples, then one line an hour in `ledger/machine-hours-YYYY-MM.jsonl`, kept |
| ledger | `ledger/<name>-YYYY-MM.jsonl` (actions, decisions, events, guard decisions, the queue, the acks) | kept: records nothing else holds |
| starts | `usage/starts.jsonl`, `usage/starts-YYYY-MM[-n].jsonl` (the governor's brainstorm starts, read for 10 minutes; and its stream starts, let through or asked about, while `usage.guard.wave_quota` is on: `"stream": true`, `name`, `asked`, read for a minute) | 2 months |
| quota | `usage/quota.jsonl`, `usage/quota-YYYY-MM[-n].jsonl` (`brain usage quota --observe`'s readings) | 12 months |
| notify | `notify/YYYY-MM.jsonl` (the notifications' audit: one file per month already; the older months go at a month's first line) | 6 months |
| tidy | `ledger/tidy.log`, `ledger/tidy-YYYY-MM[-n].log` (what each `brain tidy --apply` removed, kept at its last look or failed to remove: a time, then the command's own line; for the owner to read, no program reads it) | 3 months |

An `errors.log.1` left by an older engine (which cut errors.log at 1 MB into that one file) stays as it is. A reader
of a rotated log's history reads its files in order (`stateio.log_files`: the monthly files by month, then the live
one): `quota.load_readings` reads them all, the governor the live file and the newest month. An older engine reads
only the live file after a rotation: it sees less history; its `brain usage quota --observe` may then ask for
`--resets` when the month's file holds no weekly reading yet.

### The `return {}` sites, classified

Before this helper, 17 readers caught `(OSError, ValueError)` and returned `{}`. Each has a class
(spec-brain-data-compat §1); only a truth-local file needs the helper, since a derived file is rebuilt and a
foreign one is never written here.

| Site | File | Class | Status |
|---|---|---|---|
| `alerts.state_load` | `alerts/state.json` | truth-local | through `brain.stateio` |
| `schedule.installed` | `schedules/installed.json` | truth-local | through `brain.stateio` |
| `schedule.last_pass` | `alerts/state.json` (`_pass`) | truth-local | through `alerts.state_load` |
| `usage.load` | `usage/sessions.json` | truth-local | through `brain.stateio` |
| `vault.device` | `vault/device.json` | truth-local | through `brain.stateio` (`device init`, the rotation's `forget-previous`) |
| `cockpitviews.load` | `cockpit-views.yaml` (beside config.json; a draft in `<BRAIN_HOME>`) | truth-local | its own reader: a newer `v` read as far as it is known, an unknown key, tab or panel left out and said, a file that cannot be read never replaced |
| `cockpitthemes.load` | `themes/<name>.yaml` (in `<BRAIN_HOME>`; `v` 1, [cockpit-terminal.md](cockpit-terminal.md#themes)) | truth-local | its own reader: checked before it is kept; a newer `v`, an unknown field or a colour that is none leaves that theme out, and says why |
| `cockpit.load_state` | `tui.json` | truth-local | through `brain.stateio`; the save keeps the keys it does not know |
| `memory.load_state` | `memory-sync/state.json` | truth-local | through `brain.stateio` (the 3-way base) |
| `cockpit.snapshot_of`, `sessions.snapshot` | `sessions/<id>.json` | truth-local | read-only here, `{}` is right; its writer, the Stop hook (`capture.stop`), through `brain.stateio` |
| `sessions.read_report` | `sessions/<id>.report.json` | truth-local | read-only here; `sessions.write_report` through `brain.stateio` |
| `sessions.watch_state` | `budget/<session>.json` | truth-local, one session's duration | read-only here; its writer, the budget hook's Python (`budget.check`), through `brain.stateio` |
| `sessions.app_meta` | the desktop app's session file | foreign, read only | `{}` is right: never written |
| `codemap.read` | `code-map/<project>.json` | derived (local) | `{}` is right: rebuilt |
| `codeindex.read_record` | `code-index.json` | derived (local) | `{}` is right: rebuilt |
| `cbm.read_record` | `code-index/cbm/record.json` | derived (local) | `{}` is right: rebuilt (`brain index --backend cbm`) |
| `forecast.load_latest` | `forecast/<project>/latest.json` | derived (local) | `{}` is right: rebuilt. Its layout is `forecast` (1), its method `code.model`: model 3 (0.7.0) adds `start`, `hours` and `critical` per item, `chain` per milestone and on `backlog` and `no_milestone`, and `past`, all additive: an older engine reads it without them, and the cockpit reads a model-2 file with its finish bands alone and no `crit.` |
| `quota.load_status` | the quota forecast | derived (local) | `{}` is right: rebuilt |
| `update._read_cache` | `update.json` | derived (local) | `{}` is right: the tags are asked again |
| `asks.recent` | `cache/asks.json` | derived (local) | `{}` is right: the transcripts are read again; `v` 1, any other read as none; by transcript and stat (size, mtime), its pending question; never read by the guards (a session may write it) |
| `guards.measured_deadlines` | `cache/guard-deadlines.json` | derived (local) | `{}` is right: the configured deadlines stand; `v` 1, any other read as none, as is one older than 14 days; written by `brain.hooktiming.remeasure` (brain sync, brain refresh); it only lengthens a deadline, within 27 s, so a session that writes it opens nothing |
| `queue.scan` | `cache/denials.json` | derived (local) | `{}` is right: the transcripts are read again; `v` 1 and the denials' `markers` it was made with, any other read as none; the stat (size, mtime) of each transcript that holds no marker, never a text; never read by the guards |
| `tidy.hygiene_read` | `cache/hygiene/<project>.json` | derived (local) | none is right: brain check says the line is not measured; `v` 1, any other read as none, as is one whose `root` (the main checkout measured) is not the project's; written by `brain tidy`, refresh's tidy, the alerts pass and `brain check --hygiene` |
| `net.blocked`, `net.failed` | `net/breakers.json` | truth-local | through `brain.stateio`; losing it costs one timeout per service |
| `outbox.put`, `outbox.replay` | `outbox/queue.json` | truth-local | through `brain.stateio`; a newer brain's is read-only (nothing queued, said) |
| `nightqueue.load_queue`, `nightqueue.add`, `nightqueue.remove`, `nightqueue.run` | `night/queue.json` | truth-local | through `brain.stateio`; its entries keep the keys they do not know |
| `pushback.current`, `pushback.switch` | `owner/pushback.json` | truth-local | through `brain.stateio`; a read moves nothing; the keys it does not know are kept |
| `ship.entries`, `ship.enqueue`, `ship.update`, `ship.set_red` | `ship/queue.json` | truth-local | through `brain.stateio`, each write under the lock `ship-queue.lock`; its `entries` and its `red` bases keep the keys they do not know |
| `watch.connect` (`fetch`, `score`, `match --apply`, `list`) | `watch/<project>.sqlite` | truth-local | SQLite, not `brain.stateio`: `PRAGMA user_version` 2 ([watch.md](watch.md); 1 had no `scores` table, added at its first open for a write, in one transaction); a newer engine's is read, never written (« written by a newer brain »), a file that is not SQLite is named and left as it is; each signal's entries in one transaction; losing it costs the history (the sources are read again, the matches applied again) |

## The hook contract

The bash hooks (`src/brain/adapters/claude/hooks/*.sh`) read four files that Python writes, with bash builtins only
(no fork: wi-brain-hook-latency). A session keeps the plugin copy it started with (one cached copy per commit), so old
bash reads what a newer engine writes until the session restarts: each file keeps its first line(s) as bash before
0.3.2 reads them and names its format on a line of its own, after them (wi-brain-hook-contracts). Today's bash trusts
a file without a format line (an older engine's) or with its own; another format makes it start Python, which decides.

| File | Writer | Lines | Format line |
|---|---|---|---|
| `<BRAIN_HOME>/budget/<session>.mark` | `brain.budget` | the transcript `budget.sh` compares its mtime with | last, `#brain.budget-mark/v1` |
| `<BRAIN_HOME>/announce/<session>.mark` | `brain.midsession` | the session's folder, the queue, the pending DDRs | last, `#brain.announce-mark/v1` (bash before 0.3.2 reads it as a DDR that does not exist) |
| `<BRAIN_HOME>/cache/node-clis.txt` | `brain.guards.node_tools` | the node CLIs as one alternation, which `guard.sh`'s pre-filter matches | last, `#brain.node-clis/v1` |
| `plugins/<plugin>/hooks/contract.txt` | `brain render` (`brain sync`) | `version <the engine that rendered it>`, then one `rule <path>` per file of config.json `rules`, relative to its folder | first, `#brain.hook-contract/v1` (a new file: no older reader) |

Two marks are written and read by bash alone, empty files whose presence is the fact (wi-brain-hook-timeout-trace):
`<BRAIN_HOME>/session-rules/<session>.ok`, written by `inject-rules.sh` once it printed the rules, and
`<session>.seen`, written by `budget.sh` at the session's first tool call, when it checks the first and says a missing
one to the session. (`<BRAIN_HOME>/budget/<session>.due`, empty, is the budget hook's own: a line waits for the main
thread. `<BRAIN_HOME>/announce/<session>.temp` is Python's alone: the filling filesystems the session was
told of, brain.tempfull.) Nothing reads the two later; a folder without them (a machine whose inject-rules predates 0.7.1) is
not checked.

`inject-rules.sh` reads the contract's `rule` lines instead of the first `"rules"` array in config.json's text (which
may be another section's), for the config the plugin was rendered from as it was then: no `BRAIN_CONFIG` or
`CLAUDE_BRAIN_DIR` naming another, and a contract newer than config.json (a rules edit since the render is read from
config.json at once). Otherwise, without a contract (the engine's own hooks folder, a plugin rendered before 0.3.2),
or with another format, it reads config.json as before. `tests/fixtures/hooks/` holds each file as the engine writes it, and
`tests/test_hook_contracts.py` checks the writers against them and today's bash against each format line.

The version: `common.sh` exports its `brain_version` as `BRAIN_HOOK_VERSION`, so every Python a hook starts knows the
plugin copy's version. The SessionStart health (`brain.stacks.hook_contract_notes`) says when it differs from the
engine's: restart the session, then `brain sync` or `brain update`. A hook before 0.3.2 passes none, and nothing is
said.

`<BRAIN_HOME>`: every hook spells it `${BRAIN_HOME:-${USERPROFILE:-$HOME}/.brain}`, the folder Python's
`Path.home()` names on Windows (before 0.3.2, some hooks started the venv of `$HOME/.brain`). With `$BRAIN_HOME`
unset, the health says when more than one of `Path.home()`, `%USERPROFILE%` and `$HOME` holds a `.brain` folder
(`brain.paths.home_folders`): bash and Python may each have used their own.

## Public-check stamps: a derived file with its whole key

A green `brain check --public --history` on a public repo (or the merge gate, running that check on a PR's head it
holds no valid stamp of, merge-driver.md) writes `$BRAIN_HOME/public-check/<owner>/<repo>/<sha>`
(atomically), which the `public` guard reads before a `git push` (wi-brain-public-stamp-binding, spec-brain-data-compat
N2). It is a cache, so it carries every input it depends on:

| Field | What |
|---|---|
| `v` | 2 (0.2.5 and older wrote none) |
| `key.engine` | the engine version that checked |
| `key.rules` | sha256 of config.json's `public.deny` (as brain.config reads it, the terms `public.deny_from_tree` generates from the scope tree and those `public.derive` derives from the registries included), `allow`, `patterns` and `refuse`, in a canonical form: key order and spacing do not count |
| `key.gitleaks` | whether gitleaks read the history (with no commit to read: whether it was on the PATH) |
| `base` | the range read: the sha whose commits were left out (every other commit of the stamped head was read), `""` when the whole history was. For `brain check --public --history`, the remote's default branch as last fetched (`<remote>/HEAD`, else its `main` or `master`), `""` when the remote has no branch here (a first push); for the merge gate's own check, the PR's base |
| `at`, `repo`, `remote`, `files`, `commits`, `gitleaks` | what the check read, for the owner |

The merge gate takes a stamp only when no commit of the PR beyond its base is one `base` holds
(wi-brain-public-stamp-says-its-range); one without `base` says no range, and the gate runs the check itself. The push
guard does not read `base`. The check states no range, exits 1 and stamps nothing in a shallow clone (its history is
cut: `git fetch --unshallow`) and where the remote has branches and no known default one (a clone of one branch: `git
remote set-branches --add origin <default branch> && git fetch origin`, then, for another one than `main`, `git
remote set-head origin --auto`; after a name the remote does not have, `git remote set-branches origin <the branches
you want>` writes the list again). In a shallow clone the gate takes no stamp that names a base either. A default branch
renamed on the remote leaves `origin/HEAD` on the old one: more commits are read, never fewer, until `git fetch
--prune origin && git remote set-head origin --auto`.

The guard computes the key now and refuses the push when the stamp's differs: another engine version, other rules,
gitleaks then and not now or the other way round. A stamp without `v` 2 and a `key` (0.2.5's), an unreadable one,
and one a newer brain wrote are refused the same way, never a crash; each refusal ends with the fix, « rerun brain
check --public --history ». A stamp is never upgraded in place: the check writes a new one. A gitleaks that is on
the PATH but fails stamps nothing (the check exits 1 and says so): its stamp would be refused at every push.
`brain check --public --refresh` (run by `brain update` and the installer's `-Apply` after an install) writes new
stamps for the HEADs of the registry's public checkouts with the engine just installed; it never touches a stamp
whose key is still valid and never stamps a checkout with tracked changes not committed.

## A project's own formats

The rule holds for a project's own data too, in its own language (spec-brain-data-compat § 3, « Other projects »):
`projects.yaml` registers each persisted format of a project under `formats:`, and the glob check of its database
migrations under `migrations:` (`brain.formats`, `brain projects --keys`).

```yaml
shop:
  formats:
    - id: orders-contract                     # unique in the project
      glob: orders/*.json                     # its files, relative to the repo: a glob or a list
      repo: shop                             # optional: a repo of repos: (default: the project's first, its root)
      class: private                         # its data class
      version: SCHEMA_VERSION                # where its version is read: free text
      schema: schemas/orders.schema.json      # optional: a file that exists
      fixtures: tests/fixtures/orders/        # optional: a folder that exists
      check: python -m mypkg.contract --check   # optional: exit 0 valid, 1 invalid
      timeout: 120                           # optional: seconds, default 120, at most 3600
  migrations:
    - when: ["models/**/*.py", "db/*.sql"]   # a change of one of these files...
      add: ["migrations/*.py", "tests/fixtures/db/**"]   # ...adds a file matching each of these
```

- **The declarations, always.** `brain check` in a brain's root and `brain check --all` judge them with the rest of
  the registry: the keys and their shapes, `id`, `glob`, `class` (one of `brain.classes.CLASSES`) and `version`
  required, an id used once in the project, a `repo` the project spans, the paths relative to the repo; then, where
  the repo's checkout is on this machine, a glob that matches a file, a `schema` file and a `fixtures` folder that
  exist. An unknown key of an entry is a note in read mode, kept, and an error in strict mode (CI).
- **The commands, on demand** (the owner's PF-1 answer, « Opt-in run »). `brain formats check` (or `brain check
  --formats`, after the usual checks) runs each format's `check:` in its repo's checkout. A string is split as a
  POSIX shell would and no shell runs it (a pipe or a redirection goes in a script; a string with a backslash is
  refused, since the split drops it: write a Windows path as a list); a list is the argv as given. Its program, when
  it is a path (a separator in it, or a file of the repo), is the repo's, refused outside it; a bare name is looked
  up on `PATH` only, never in the brain's own folder. It is bounded by its `timeout` (`--timeout S` overrides every
  one): at the bound its whole process tree is stopped (a `.cmd` wrapper's child included), and it exits 0 when the
  files are valid, 1 when they are not. A pass or a fail is cached in `$BRAIN_HOME/formats/<project>.json`, keyed by
  the hashes of the command, its timeout and every file it judges (the glob's files, the schema, the fixtures
  folder's files, and each word of the command that names a file of the repo: the checker's own script), read in
  chunks: the same files are not judged twice, `--fresh` judges them anyway. A timeout, another exit code or a
  command not found is an error, never cached; a judged file that cannot be read (a lock) runs the check and caches
  nothing. A change of code the checker imports from elsewhere does not invalidate the cache: run `--fresh` after
  it. A plain `brain check` never runs a command, and a project the brain only reads (`access: read`) declares no
  format (its entry holds title, access, parent and classes only): no command of it is ever run. The registry's
  check walks each glob from its literal folder (`orders/` for `orders/*.json`) and stops at the first match.
- **The migrations, in the scout.** `brain audit --diff` finds a change of a `when` file (not a light touch:
  docstrings, imports or whitespace only; a deletion, or a rename out of the `when` globs, counts) with no file
  added (a rename into an `add` glob from outside it counts) that matches one of the rule's `add` globs: a NEW
  `format.migration` finding on that file, justified by a `Justified: <path>: <reason>` line in the PR body or a
  commit message (a change of a model that moves no column). The project's own migration tool (Alembic, Flyway,
  Atlas, refinery, Prisma) writes the migration; the engine checks from outside, by globs, that one came.

## External formats

What the engine reads from another program, and what it writes for one (wi-brain-external-contracts).

**In: Claude Code's hook payloads and transcripts.** Neither is a public API, so both are read tolerantly: every
field with a default, an unknown record skipped. That tolerance is made loud: the capture hook compares each payload
with its event's keys (`brain.capture.PAYLOAD_KEYS`: those every event may carry, those capture reads, the rest of the
hooks reference's) and the Stop hook's transcript reader (`brain.transcript.SessionStats.contract`) counts a record
type outside `transcript.RECORD_TYPES` and a user or assistant record without a key it reads (`timestamp`,
`message.id`, `message.model`, `message.usage`). Each is counted in `<BRAIN_HOME>/ledger/contracts.json` (`v` 1:
`{"keys": {"<source>: unknown|missing <key>": {count, first, last, shown}}}`, left as it is when a newer brain wrote
it; a key already counted is counted again at most once an hour, so a new key costs no write per tool call, and a
write that fails is a count lost, never a capture); its first sighting adds a line to `ledger/errors.log`, and the
next SessionStart health names it once. Nothing is refused. `tests/fixtures/claude/` holds a payload per captured event and a transcript, invented with the keys real ones
carry: `tests/test_capture.py` reads them clean.

**Out: the status document.** `brain doctor --json` (`brain profile`) prints the inventory contract a machines agent
emits too, published as `schemas/status.schema.json` (registered in `SCHEMAS`, `status`): `schema` is the contract's
id, `brain.status/v1` unless config.json `inventory.schema` names another of the same pattern (`<name>/v<N>`), so a
brain whose consumers know the contract under another name keeps it without the engine naming it. The schema is
versioned by that id, not by a top-level `v`; it allows a key it does not name at every level (an emitter may add
one) and holds the type of each key it names; removing or retyping one is a new id. Its fixtures,
`tests/fixtures/formats/status/v1/`, are the engine's document (`older`; `current`, with `brain.toolchain`, absent from
an engine before it) and another emitter's, with keys of its own
and no `brain` block (`newer`); `tests/test_probe.py` checks the probe's report against the schema and the fixture,
and a consumer tests against the same two files. `brain.toolchain` (wi-brain-machine-tools-probe, additive inside
`v1`; null when not probed: `--quick`, a timeout or an error, which `brain.probes.toolchain` says) gives each tool's `found` and `version`, and the Claude CLI's `channel` (`path`, `desktop`,
`desktop-remote`, `file`) and `declared` (config.json `hosts.<name>.tools.claude` chose it): for a hub to record
what a machine holds.

**Out: the queue document.** `brain queue --json` prints the owner's queue (`brain.queue.build`), a contract for a
program that reads it (a focus timer's connector; wi-brain-queue-json-contract), published as
`schemas/queue.schema.json` (registered in `SCHEMAS`, `queue`). One project's document carries `v` (`brain.queue.V`,
1); with `--all` or `--scope` the output is a list of them, one per project. The schema names the keys a program
reads, and they keep their name, type and meaning under `v` 1: the document's `v`, `project`, `entries` and `counts`;
each entry's `id`, `kind`, `title`, `minutes`, `due` (a date a person stated, `''` when none, never a forecast),
`band`, `score`, `item` (an item prop's entry only), `how`, `held` (with each held node's `p50` when a forecast is
saved) and `project`. It allows a key it does not name at every level: the engine's other keys (the TUI's: `terms`,
`band_why`, `unblocked`...) may change without notice, and a reader ignores what it does not know. An additive key
keeps `v`; a rename, a removal, a retype or a new value of `kind` or `band` bumps it. Its fixtures,
`tests/fixtures/formats/queue/v1/`, are the engine's document (`older`) and a newer one with keys of its own
(`newer`); `tests/test_queue_contract.py` checks the real output of `brain queue --json` against the schema, and a
reader against both files. A brain holds no file of it (the upgrade test's `NOT_STORED`).

**Out: the graph atlas.** `brain graphs --atlas --json` prints the `brain graphs --json` document (`v` 1) with the
atlas's additive keys (`brain.atlas`, [graphs.md](graphs.md#the-atlas)): `atlas` (1), `relations` and each project's
`graphs`, read by a hub's map of the graphs, the TUI's Graphs tab and a peer atlas. Its keys and
vocabularies are declared once (`brain.atlas.KEYS`, the layer files' in `research_graph.layers`) and locked as the
contract `graphs-atlas`; `tests/test_atlas.py` checks that a real build writes exactly those keys. An additive key
keeps `atlas` 1; a rename, a removal, a retype or a vocabulary's word that changes meaning is `atlas` 2. A reader shows
a kind, typology, role, speciality, backend, shape, state or relation it does not know as it is. A brain holds no
file of it.

**Out: the graphs' search.** `brain graphs search WORDS --json` prints the hits of a search inside every graph layer
of the scope's stores (`brain.graphsearch`, [graphs.md](graphs.md#searching-the-graphs)), read by the TUI's Graphs
tab (its query line) and any program: `v` 1, `query`, `scope`, `engine` (`fts5` or `scan`), `notice`, `hits` (each
`id, type, layer, store, project, title, snippet, score, open`), `stores` (each `project, store, class, nodes,
rebuilt`) and `skipped` (each `project, store, class, why`). Its keys are declared once (`brain.graphsearch.KEYS`)
and locked as the contract `graphs-search`; `tests/test_graphsearch.py` checks that a real search writes exactly
those keys. An additive key keeps `v` 1; a rename, a removal or a retype is `v` 2; a reader shows an engine it does
not know as it is. Its index (`<BRAIN_HOME>/cache/graphs-search/`) is derived, never a contract: it is rebuilt when
its own version changes.

**Out: the whole backlog.** `brain next --all --json` and `brain next --scope REF --json` print every project's row and
the open items of all of them in one order (`brain.backlog`, [next-all.md](next-all.md#the-json-next-allv1)): `v` 1,
`format` `next-all/v1`, `scope`, `owner`, `projects`, `totals`, `backlog`, `ready`, `gate` and `errors`. Its keys are
declared once (`brain.backlog.KEYS`) and locked as the contract `next-all`; `tests/test_backlog.py` checks that a real
run writes exactly those keys. An additive key keeps `v` 1; a rename, a removal, a retype or a state that changes
meaning is `v` 2. A reader ignores a key it does not know and skips a row of `projects` whose `kind` it does not know
(a container that adds up the rows below it may come); a count that is not known is null, never 0.

**Out: the stacks' health.** `brain health --json` prints what `brain health` says of the stacks, as one document for a
program that shows what runs (a map of a machine's software; `brain.stacks.reading`, wi-brain-health-json), published
as `schemas/stack-health.schema.json` (registered in `SCHEMAS`, `stack-health`; the contract `stack-health`, an
`output` whose keys are held as those of « The contract registry »). It starts nothing, and it is the only thing on
stdout:

```json
{
 "v": 1,
 "machine": "workshop",
 "scope": "all",
 "stacks": [
  {"id": "kettle", "project": "lab", "state": "OK", "known": true, "why": "", "at": "2026-12-17T09:00:00Z"},
  {"id": "oven", "project": "lab", "state": "DOWN", "known": false, "why": "http://127.0.0.1:4173/: timed out", "at": "2026-12-17T09:00:00Z"},
  {"id": "scale", "project": "garden", "state": "STALE", "known": true, "why": "scale differs from the compose file; brain up scale applies it", "at": "2026-12-17T09:00:03Z"},
  {"id": "grafana", "project": "garden", "state": "OFF", "known": false, "why": "outside this machine's profile, default; brain profile set --with grafana adds it; its check did not pass: docker not found", "at": "2026-12-17T09:00:04Z"}
 ],
 "left_out": [{"project": "far", "why": "its root is not on this machine: its stacks are not read"}]
}
```

`stacks` has one row per stack read: its `id` and its `project` in the registry, its `state`, `known` (whether its
check gave a verdict), `why` in words and `at`, the UTC time its check began (the age of the reading is counted from
it). The states are the text's:

| `state` | It means | `why` |
|---|---|---|
| `OK` | its declared check passed: it answered | `''`, or why its containers could not be compared with its compose file (it runs; whether it is up to date is not known) |
| `STALE` | it answered, and its containers differ from its compose file | which ones, and the command that applies the file |
| `DOWN` | in this machine's profile, and its check did not pass | which way: refused, no answer in time, an error, an answer that is not HTTP, a check that could not run, a bundle not applied; `known` says whether that is a fault |
| `OFF` | its check did not pass, and it is outside this machine's profile (not a failure) | the profile, then why its check did not pass |

- **In fault, or not known: `known`.** `DOWN` is the text's word for both, and `known` tells them apart without reading
  `why`. A reader reads `known` before `state`: whatever the state, a row whose `known` is `false` is shown as not
  known, never as stopped, as a fault nor as running. `DOWN` with `known` `true` is a fault: the stack is stopped, or
  it runs and answers an error. The document does not say which of the two (`why` does, for a person), so a reader that
  writes « stopped » alone is wrong about the second.

  | `known` | The check ended so |
  |---|---|
  | `true` | it passed (always so for `OK` and `STALE`); the connection was refused, at its own address or at the one it redirects to; an HTTP error was answered; the command ended with an error of its own |
  | `false` | nothing was asked: its tool or its folder is missing (a shell's 126 and 127 too), its address cannot be asked, its bundle is not applied; or no answer came that could be read: none in time, the connection closed or reset, something else than HTTP, a certificate refused, the command killed |

  An `OK` row means « it runs », never « it is up to date »: a stack whose containers could not be compared with its
  compose file is `OK` too, `known` `true` (it answered), its `why` saying what failed. A reader does not learn that it
  was not compared by matching the text of `why`, which is prose and may hold an address or a path; if a reader needs
  it as data, that is an additive key, asked for then.

  The first check that does not pass decides, in the order declared (the addresses, then the command), and the others are
  not asked. No answer in time is `false` though the check ran: a stopped local service refuses the connection, at once
  on Linux and after about two seconds on Windows, within the three an address is given, so a silence tells a slow or
  stuck stack sooner than a stopped one. A command's own error is taken at its word: a `health.cmd` that also fails for
  another reason (no right on Docker's socket) reads as a fault, and so does a wrapper's own code for a time out or a
  kill (`timeout`'s 124, a shell's 128 and more, `curl`'s 28): only the shell's 126 and 127 (cmd.exe's 9009) say that
  nothing ran. A refusal met through a redirect to another scheme is read as one where Python keeps it as the cause
  (3.14 does). A host with two addresses (`localhost` on IPv4 and IPv6) is read by the last one tried: a stack stuck
  on the first, with nothing listening on the second, reads as refused.
- **What is not known never reads as running.** A check that raises is `DOWN` with its reason, and so is one still
  waiting after a minute (`brain.stacks.READ_LIMIT`); the other stacks keep their rows. The text has no such net: there,
  an answer that is not HTTP or a missing folder still stops the whole command. A reader treats a stack without a row,
  a missing or cut document, a higher `v` and a row too old for it as not read, never as running nor as stopped.
- **What it covers.** `scope` says what was asked: `all` (`--all`), `watched` (no name), `project` (`--project P`),
  `named`. `left_out` names the projects that declare stacks of which none has a row, and why: they are of the personal
  sphere (below), their root does not answer (a share out of reach: not surely gone), their stacks file is in a root
  this `machine` does not hold, or the registry does not load their entry (`brain check --all` names its fault). A
  stack declared in the registry itself keeps its row, its project cloned here or not. The code index and the machine's
  own checks (`vault`, `spool`, `session-archive`, `ipc`, `branches`, the graph adapters) are not stacks: they are not
  run, `--all` included, and one named with `--json` is refused (exit 2). A named stack's dependencies are checked as
  the text checks them: an unknown one or a cycle is exit 2, said in the text's words, or by one fixed sentence when
  the fault is reached through the personal sphere.
- **The personal sphere** (LIFE-3, the rule of `brain serve` and `brain graphs --all`: `brain.scopes.personal_sphere`)
  is left out, whatever the scope: what reads a document is not always the owner (a build keeps it in a file, an
  agent's session runs it). Its tree is built over the registry the stacks are read from, and it fails closed: a
  project whose place it cannot tell, that it does not hold, or whose class floor is no class (a mistyped one) counts
  as personal, as does one with a floor of confidential or stricter. A project of it has no row, its stacks are never
  checked, and `left_out` names it with one fixed reason, `brain.stacks.PERSONAL`: no stack's name, state or detail,
  nor what else is the matter with its entry. Its declarations still count, unseen, where the text counts them: a stack
  it brings into this machine's profile is not `OFF`, and a dependency on one of its stacks is no error. A declaration of it that does not load stops nothing and is said nowhere, and a stack name it shares with
  another project is no error here. `--project` with such a project gives no row and that line, its entry not looked
  up; a stack named with it, or one of its stacks named alone, is refused (exit 2). Whether a name is a graph adapter's
  is told by the stacks the document reads. `brain health`, in the owner's own terminal, still reads every sphere.
- **Its exit codes** are the text's for the stacks it gives a row: 0 when every one is `OK` or `OFF`, 1 when one is
  `DOWN` or `STALE` (the document is there), 2 when there is no document (no registry, one that cannot be read, an
  unknown stack or project): stdout is then empty and stderr says why. Where the text reads a missing registry as no
  stack declared, `--json` exits 2; a stack of the personal sphere that is down
  sets the text's exit code, never the document's. A registry that does not parse stops a command that reads it and
  does not handle the fault itself (`--json` here does, unless `--project` is read first), whatever read it first
  (`--project`, or, for `brain --help` too, the owner's name when config.json names none): one line on stderr with the
  file, what is wrong and the line when YAML gives one, an empty stdout, exit 1. So a reader trusts stdout, never the
  exit code alone: an empty stdout is no reading, whatever the exit code.
- **What `why` may hold**: a local address, a path, a line of a command's output. It is for a person, never parsed; a
  line that looks like a secret is dropped (`brain.secretscan`), and a reader that publishes leaves `why` out.

An additive key keeps `v` 1; a rename, a removal, a retype, a new state or scope, or a new meaning is `v` 2. Its
fixtures, `tests/fixtures/formats/stack-health/v1/`, are the engine's document (`older`) and a newer one with keys of
its own (`newer`); `tests/test_stack_health_json.py` checks the real output of `brain health --json` against the schema
and against the text. A brain holds no file of it (the upgrade test's `NOT_STORED`).

**Out: the workspace document.** `brain workspace explain --json` prints what a session of a project gets
(`brain.workspace.resolve`, wi-brain-workspace-explain; [typologies.md](typologies.md#the-workspace)), and
`<BRAIN_HOME>/cache/workspace/<project>[--<item>].json` holds the same document for the SessionStart hook and, later,
the guards, the MCP server and the cockpit: published as `schemas/workspace.schema.json` (registered in `SCHEMAS`,
`workspace`, a `format` of the contract registry). It carries `v` (`brain.workspace.V`, 1), `cut` (`node`: the node's
own axes, the first cut), `project`, `registered`, `item`, `engine` and `inputs_hash` (`sha256:` and the hash of what
the resolution read: a cache whose hash no longer matches is resolved again). Each part is `{value, from}` (a scalar:
`typologies`, `stage`, `profile`, `class_floor`, `review`, `data_class`, `folder`, `machine`, `agent`) or a list of
`{id, from}` (`packs`, `rules`, `guards`, `procedures`, `mcp`, `views`, `standards`, `done`; a gate's `text` instead
of `id` in `gates`; a rules entry adds `path`, the file on this machine, and `core`, true for the core pack's), `from`
saying where it came from; `notes` are for a person. It allows a key it does not name at every level and a reader
ignores it. An additive key keeps `v` (the ancestors' merge adds parts under a new `cut`); a rename, a removal, a
retype or a new meaning bumps it, and a reader that meets a higher `v` reads nothing (the hook injects nothing rather
than a wrong workspace). Its fixtures, `tests/fixtures/formats/workspace/v1/`, are a node's document with no typology
(`older`) and one narrowed by an item with every part filled (`newer`); `tests/test_workspace.py` checks the real
output against the schema. A brain holds no file of it: the cache is rebuilt at will (`NOT_STORED`).

**Out: the machine's samples.** `brain sample` (`brain.sample`, wi-brain-sample-manual) prints one JSON line per
sample, or appends it to `--out FILE`, a file of the caller's: `sample.schema.json`, `v` 1 (registered as the format
`sample`). The envelope `v`, `kind` (`sample`), `at`, `host`; then, each optional, `interval_s`, `cpu` (`pct`,
`max_core_pct`, `cores`), `memory` (`committed_pct`, `commit_mb`, `commit_limit_mb`, `total_mb`, `available_mb`),
`disks` (`path`, `free_gb`, `total_gb`, `used_pct` per fixed drive), `disk_io` (`read_bps`, `write_bps`), `network`
(`up_bps`, `down_bps`), `processes` (`source`, `count`, `rows`: `pid`, `ppid`, `name`, `cpu_pct`, `rss_mb` of the
top processes by CPU and by memory with their ancestors; names only, never a command line) and `cost_ms`. A measure
that cannot be read is left out, never written as 0: a reader takes a missing key as unknown. The schema allows a key
it does not name at every level and a reader skips it, so a later reader (a GPU's) adds keys under `v` 1; a reader
skips a line of a higher `v` or of another kind (`brain sample --read`). Its fixtures,
`tests/fixtures/formats/sample/v1/`, are a line of a machine without psutil (`older`) and one with a newer brain's
keys (`newer`).

**The machine's history.** `brain sample --tick` (`brain.sampletick`, wi-brain-sample-tick) appends the same format, one
line a tick, to `<BRAIN_HOME>/ledger/machine-<yyyy-mm-dd>.jsonl` (UTC days). Its `processes` hold `owners` instead of
`rows`: every process counted once, `kind` (`session`, `suite`, `mcp`, `brain`, `docker`, `other`, `rest`; a reader takes
another kind as `other`), `name` (an image name, or a brain command's), `session` (left out when idle), `count`, `cpu_pct`
(absent without an interval) and `rss_mb`. The day's first line may hold `sizes` (`name`, `project`, `bytes`, `complete`,
`count`). The last two days are plain lines; an older one is gzipped, `machine-<yyyy-mm-dd>.jsonl.gz`, its lines
unchanged (a reader takes both files of a day when both are there, a line in both once). The last 30 days that have samples
are kept. Beyond them, each hour of each host becomes one line of
`<BRAIN_HOME>/ledger/machine-hours-<yyyy-mm>.jsonl`, kept for good (`sample-hour.schema.json`, `v` 1, registered as the
format `sample-hour`): `v`, `kind` (`hour`), `at` (its start), `host`, `samples`, `seconds`, `measures` (`p50`, `p95`,
`max`; `available_mb` has `min` too), `disks` (the least `free_gb`), `owners` (`kind`, `name`, `cpu_pct` the mean,
`max_cpu_pct`, `max_rss_mb`; no session id) and `sizes`. A day's file goes only once all its hours are read back, so a
compaction cut short is resumed without a double, and never when one of its lines has a higher `v`. Both formats allow a
key they do not name at every level; an additive key keeps `v` 1, a rename, a removal or a new meaning bumps it. The
last tick's readings, `<BRAIN_HOME>/cache/sample-tick.json`, are derived: of another `v` or gone, one line has no rate.

**In: a focus timer's session outcomes.** `brain focus record` takes one outcome as a JSON object (stdin or `@FILE`)
and appends it once, by its `event_id`, to the focus ledger (the table above; `brain.focus`, wi-brain-focus-record):
`v`, `event_id` and `recorded_at` (the engine's stamp, UTC, which picks the month file) first, then the timer's keys
as given. The engine checks only what it names (`focus.schema.json`: the session's id, task, `external_ref`, start
and end, focused `minutes`, `outcome` as free text and `device`, each optional); the rest is the timer's own contract
(its `schema_version`), kept for the ledger's readers. Its fixtures, `tests/fixtures/formats/focus/v1/`, are an older and
a newer line; the upgrade test lays the older one into the brain home and the newer one over it.

**Out and in: the documentation graph.** `docgraph/v1` ([docgraph.md](docgraph.md), wi-brain-docgraph-contract) is a
documentation graph any program may emit and the Brain reads read only, published as `schemas/docgraph.schema.json`
(registered in `SCHEMAS`, `docgraph`). Like the status document, it is versioned by its id (`schema: docgraph/v1`), not
by a top-level `v`; it allows a key it does not name at every level, and a key it names keeps its type and its values:
a new node type, edge type or status is `docgraph/v2`, which `brain docgraph validate` refuses as a later contract.
Its fixtures, `tests/fixtures/formats/docgraph/v1/`, are a first producer's document (`older`) and another's with keys
of its own, a need and a producer's own check (`newer`); `tests/test_docgraph.py` reads both clean. A brain holds no
file of it (the upgrade test's `NOT_STORED`).

**Out and in: the lifecycle report.** `lifecycle.report/v1` ([lifecycle.md](lifecycle.md),
wi-brain-lifecycle-report-format) is what a brick's lifecycle verb prints when asked for JSON, the engine's first being
`brain release verify --json`, published as `schemas/lifecycle-report.schema.json` (registered in `SCHEMAS`,
`lifecycle-report`; the contract `lifecycle-report`). It has a top-level `v`; every key it names is always there, and it
allows a key it does not name at every level. An additive key keeps `v`; a new verb, a new mode, a rename, a removal or a
new meaning is `v` 2, which `brain.lifecycle.read` refuses by the format's name. Its fixtures, `tests/fixtures/formats/
lifecycle-report/v1/`, are the engine's verify with its tests left out (`older`) and another brick's failed update,
rolled back, with keys of its own (`newer`); `tests/test_lifecycle.py` reads both. A brain holds no file of it (the
upgrade test's `NOT_STORED`).

**Out: the machines of the read projects.** `machines/v1` ([machines.md](machines.md), wi-brain-inventory-providers) is
what `brain machines --json` prints: the machines the projects the brain only reads declare, from copies pinned at a
commit, published as `schemas/machines.schema.json` (registered in `SCHEMAS`, `machines`; the contract `machines`, an
`output`). Its list of fields is **closed**, in the code and in the schema (`additionalProperties: false` at every
level): no key of a read project passes by itself, and no address, MAC, serial number, port, token, account or path is
in it. `inventory.cpu`, `memory`, `gpus` and `platform` carry the status document's names. It has a top-level `v`; every
key is always there. An additive key, a decision of the engine's, keeps `v`; a rename, a removal, a retype, a new state
or a new verb bumps it. In read mode a later key is a note, never an error. Its fixtures,
`tests/fixtures/formats/machines/v1/`, are the engine's document (`older`) and one with later keys (`newer`);
`tests/test_machines.py` reads both and holds the real output to the schema. A brain holds no file of it (the upgrade
test's `NOT_STORED`); the pinned copy it is read from is a row of « The formats ».

**Out: the read API.** `brain-api/v1` ([serve.md](serve.md), wi-brain-api-serve) is what `brain serve` answers on loopback, published as `schemas/brain-api.schema.json` (registered in `SCHEMAS`, `brain-api`; the contract
`brain-api`, an `interface`): its paths (`$defs.paths`), the envelope `{v, generated_at, project, source_mtime, data}`
and the error `{v, error: {status, code, message}}`. Versioned by its id (`v: brain-api/v1`, an enum so that the
validator's `known_v` reads 1), it allows a key it does not name at every level; `data` is each command's own `--json`
document and follows that command's contract (`queue` v1 for `/v1/queue`). A path or a key added is additive; one
removed or renamed is `brain-api/v2`, served beside v1 for a transition. Its fixtures, `tests/fixtures/formats/
brain-api/v1/`, are an envelope (`older`) and an error with keys of a newer engine (`newer`); `tests/test_readapi.py`
reads both. A brain holds no file of it.

**Out and in: the module catalogue.** `catalogue/v1` ([catalogue.md](catalogue.md), wi-brain-catalogue-contract) is a
catalogue of modules (bricks, modules, distributions, presets) any program may emit and an installer or a settings
tab reads, published as `schemas/catalogue.schema.json` (registered in `SCHEMAS`, `catalogue`). Versioned by its id
(`schema: catalogue/v1`) like the documentation graph, it allows a key it does not name at every level, and a key it
names keeps its type and its values: a new class, status or preset kind is `catalogue/v2`, which `brain catalogue
validate` refuses as a later contract. Its fixtures, `tests/fixtures/formats/catalogue/v1/`, are a first producer's
catalogue (`older`) and another's with keys of its own, a persona, a typology id no catalogue holds yet and a soft
dependency on another catalogue's module (`newer`); `tests/test_catalogue.py` reads both clean. A brain holds no file
of it (`brain catalogue emit` prints one: the upgrade test's `NOT_STORED`).

## The validator's keywords

`brain.schema` validates with the standard library only, so the capture hooks can validate what they write. It
implements the subset of JSON Schema 2020-12 the schemas use: `type`, `const`, `enum`, `required`, `properties`,
`additionalProperties`, `items`, `minItems`, `maxItems`, `minLength`, `maxLength`, `minimum`, `maximum`, `pattern`,
`format` (date, date-time), `$ref` to `#/$defs`, `allOf`, `if`/`then` (as an `allOf` entry of their own). A schema
that uses any other keyword, `if`/`then` elsewhere or `items` as a list is refused when it is loaded, and a test fails on it (`tests/test_formats_compat.py`): a validator in another language (ajv,
jsonschema) enforces the same contract, never a stricter one.

## Fixtures

`tests/fixtures/formats/<format>/v<N>/` holds, per format, an `older` file (as brain 0.2.4 wrote it) and a `newer`
one (a newer brain's additive keys under the same `v`). `tests/test_formats_compat.py` reads both, writes the records
back through the engine and compares them, field for field (AR lines byte for byte), then checks the strict mode and
the refusal of a higher `v`. A new format, or a new version of one, adds its pair; an additive change extends
the `newer` file only (the `projects` one holds an `access: read` entry and a second project at a shared root since
0.3.0).

Beside that pair, **each released engine's own file** (wi-brain-format-fixture-freeze): `<format>/v<N>/<tag>.<ext>`
(`ar/v1/v0.3.1.jsonl`), written by that tag through its own commands and frozen by `installer/freeze_store.py` (« The
old stores » below), never edited. `tests/test_formats_frozen.py` reads each one strict, as CI does: what N-1 wrote,
N reads with no note and no error. ar, config, ddr, event (the first lines of an exec ledger file), packs, projects,
sr and template are frozen from v0.2.4 and v0.3.1, then the last tag's at each version PR; the formats no command
writes (permissions, members, readme, reference, modules, standards, docgraph, catalogue, owner-card, owner-dossier)
keep their hand-written pair
only, as do the queue document (printed, never stored) and the focus ledger (`installer/freeze_store.py` runs no focus
timer), and the status document too: `brain doctor --json` prints the machine's own inventory, which a public fixture
never holds.

### The state files

The files of `$BRAIN_HOME` that `brain.migrations` registers have theirs too (wi-brain-state-formats-fixtures):
`tests/fixtures/state/<format>/v<N>/<tag>.json`, what that tag's own writers leave in an empty home, on an invented
machine. The Python the tag is installed in runs the script, which writes nothing outside a temporary folder and the
fixtures:

```bash
DIR/venv/bin/python packages/brain/installer/freeze_state.py v0.13.0    # DIR: freeze_store.py v0.13.0 --work DIR --keep
```

`tests/test_state_frozen.py` reads each through its owner's reader (the file neither moved nor changed), writes over it
(nothing lost, the backup made) and holds a higher `v` as it was. It fails on a registered file, or a version of one,
that has no fixture. Frozen from v0.2.4 (the files it had, most without a `v`) and v0.13.0; `usage/v1` alone is written
by hand, since no released engine wrote it. A format no release has yet (`blob`) holds `unreleased.json`, written by
the same script run on the checkout that adds it; the first release that has the format freezes its own `<tag>.json`,
and the test then fails until `unreleased.json` is removed. The stores the migrations leave out
(`migrations.EXCLUDED`: the marks of a session, the caches, the logs) have none.

### The old stores

A reader tested on its format alone can still refuse a whole brain an older engine made: brain #33's `brain lesson
add` refused every store made before it, and its tests used only stores its own code wrote. So
`tests/fixtures/stores/<tag>/brain/` holds a brain as a released engine wrote it, through that engine's own commands,
as an invented owner (wi-brain-old-store-fixture): brain init, the first commit, a milestone, three items (one
depending on another, one closed), a decision, a journal line, a lesson where the engine had the type, an AR, an SR
and the generated views. `freeze.json` beside it names the tag, the engine and each step with its exit code (a command
the engine lacked is recorded, not run again). They are frozen, never edited: v0.2.4 (before the Lesson type) and
v0.3.1 to start, then the last tag's at each version PR.

```bash
python packages/brain/installer/freeze_store.py v0.3.2     # installs the tag in a fresh venv and an isolated home
```

`tests/test_old_stores.py` copies each, commits it, moves the pin and runs `brain sync` as `brain update` does, then
runs this checkout strict on it: `brain check` (before the sync, its one failure may be the plugin to render again;
after it, none), `brain record check`, `brain item` (show, add, set, close), `brain items`, `brain lesson` (list, and
add: taken where the store has the Lesson type, refused with the way to add it where it has not), `brain retro`, and
the reads write nothing. The engine is public: the machine's user and host names that brain init writes into
`public.deny` are replaced by invented ones (`host-a`, `ada-l`), and a store that still names one, or the work folder
(an absolute path of the machine that froze it), is refused by the script.

## Migrations

A format whose `v` is bumped ships its migration (wi-brain-migrate): a step per version, in one registry,
`brain.migrations`, which the readers and `brain migrate` both use. It covers the engine's own formats a machine
holds: the brain's `config.json` (the `brain config migrate` of the boundary design is this command) and these
truth-local files of `$BRAIN_HOME`: `schedules/installed.json`, `alerts/state.json`, `vault/state.json`,
`vault/device.json`, `usage/sessions.json`, `tui.json`, `memory-sync/state.json`, `machine.json`,
`spool/spool.json`, `blob/blob.json`, `session-archive/index.json`, `net/breakers.json`, `outbox/queue.json`, `ship/queue.json`,
`owner/pushback.json` and `night/queue.json`
(`brain.migrations.FORMATS`). A log is never rewritten (its reader upcasts a line), a derived file is rebuilt, and a
session's own files live as long as their session: none of them is migrated (`brain.migrations.EXCLUDED` names each
`stateio.load` caller left out, and why). A project's own formats and its database migrations are its own tool's
(« A project's own formats » above: `migrations:` is the scout's glob check, not a step run here).

```bash
brain migrate --plan             # the default: each file's format, its v, the steps from it; nothing written
brain migrate --apply            # run them; exit 1 on the first failure or a file behind
brain migrate --plan --json      # {engine, log, files: [{format, file, v, known, status, steps, why}], pending, unfinished}
```

- **A step** is a pure function, the record at version N (a copy, without its `v`) to the record at N+1, defined in
  `brain/migrations.py` itself (`@step("config", 1, "what it changes")`, below the registry's « the steps » line),
  never beside its reader: a step registered only once its reader's module is imported would be missed by a command
  that does not import it (a test refuses a step anywhere else). One step per format and version, one version up
  each, never past the version the engine reads and writes. A format's `reads` names an older version its reader
  still reads in place (`usage/sessions.json` v1 under `LEDGER_V` 2); every other version below the format's own has
  its step (a test holds the registry to it). A step that renames keys declares them
  (`step("config", 1, "...", renames={"old.key": "new.key"})`, or `rename("config", 1, "...", {...})`, which moves
  each value and the subtree under it): `brain.migrations.renamed(format)` is the rename table, old key to the key it
  is now across the chain, which the Setting nodes follow (« Setting ids » above). The engine ships none yet: no
  format has broken since its `v` was written. The first breaking change adds its step, its `v/N+1` fixture, its `Compat: migration <id>` line and its
  Upgrade line.
- **The readers never save a version their data does not have.** `brain.stateio.load` and `brain.config.load` run a
  file's pending steps in memory when its `v` is below the engine's, so a command that loads it (the cockpit, a hook)
  sees the new shape and its save writes a `v` the data has; the file itself changes only by that save or by
  `brain migrate --apply`, the eager, backed-up and logged version of the same steps. A writer that loaded a file
  before the apply saves the migrated shape too. A file the steps do not reach (a step missing, or one that fails) is
  **behind**: read-only for its reader (« no migration of this engine reaches v N »; a config.json behind is one the
  guards cannot trust, so they fail closed), `behind` in the plan, and refused by `--apply` (exit 1).
- **What is pending is the file's own `v`**: the chain from it reaches the engine's. One above the engine's is a
  newer brain's, never touched (« brain update »); one that is not JSON is left to its own command, which sets it
  aside, and one that cannot be read (a lock) stays read-only (« Machine-local state »). So a step never runs twice:
  a second `--apply` applies nothing.
- **The apply**, file by file, `config.json` first: the file read again and compared with the plan, every step run
  in memory, then a backup (`brain.stateio.backup_home`: a `$BRAIN_HOME` file beside itself,
  `<name>.<UTC stamp>.bak`, its own store and data class; a file of a git work tree under
  `$BRAIN_HOME/backup/<project>-<key>/`, so git status stays clean; the last 10 copies of each), a `started` line in
  the applied-steps log naming that copy, then one atomic write (a temporary file moved over it; its key order,
  indent, line endings and BOM kept, the new `v` first; a `$BRAIN_HOME` file's integrity sidecar rewritten with it,
  `brain.stateio.write_state`), refused when another command wrote the file meanwhile, then one `done` line per step.
  The log is `$BRAIN_HOME/migrate/applied.jsonl` (store `migrate`, class sealed, a log: `{v, at, engine, state,
  format, file, step or steps, from, to, backup}`).
- **A failure stops the run** and leaves its file as it was: a step that raises or returns no record, a record JSON
  cannot hold, a backup that cannot be taken, a write that fails (`BRAIN_FAULT=write@*tui.json:disk-full`). A run
  killed before the move (`:killed`) leaves the file whole at its old version, with a `started` line and no `done`
  one; the plan shows it (`cut`) with its backup, and the next run resumes, since each file says where it is.
- **The way back**: the log names each file's copy (`backup`). To undo a migration, copy that file over the migrated
  one, with no brain running that writes it (the cockpit closed, no session's hooks); an engine that knows the old
  version reads it again at once.
- **A dev engine** (one run from a source folder: a checkout, an editable install, not a release's clone under
  `~/.brain/engine`) never migrates the default home (`$BRAIN_HOME` unset): the installed release would then refuse
  to write the files it moved (« written by a newer brain »). `--apply` exits 2 and says so; set `BRAIN_HOME` to a
  home of its own, or pass `--dev-engine` to migrate this one anyway. The plan always runs.
- **The pinned engine**: `--apply` runs with `config.json` `engine.pin`'s engine only, as `brain sync` (exit 1
  and the way out otherwise; `--force` writes anyway), so no engine ahead of the pin writes a format the installed
  one may not read. A session may apply: the backup and the idempotence make it as safe as a sync.
- **A repo's file** (`config.json`) is migrated in its work tree and never committed: its diff is the migration. One
  with changes not committed is refused (`blocked` in the plan), and so is one whose git status cannot be read (git
  missing, a repo of another owner: fail closed); the status is read with `git --no-optional-locks`, so the plan
  never takes the index's lock.
- **The order across machines**: a brain's machines may run different engines, and an engine refuses a config.json
  above its own `v` (its guards fail closed). So the migrated config.json is committed once every machine of the
  brain runs an engine that reads its new `v`: its pin moved, then installed on each (`brain update`, or the
  installer's `-Apply`); only then `brain migrate --apply` on one machine, its commit, and a pull on the others. The
  plan and the apply say it on a `then` line under the config.json step. The truth-local files are each machine's
  own: each runs its own `brain migrate --apply`, or lets its readers carry them at their next save.
- **`brain update`** prints the migrations pending on this machine (« Migrations pending for brain X's formats: ... »,
  `migrations` in its `--json`), and after an install the line to run the new engine's plan; it applies none.

## At a release

[`docs/release.md`](../../../docs/release.md) says when these are frozen. Its `release-check` job holds the list of each
format's schema files (`SCHEMAS` in `installer/release_check.py`): a version PR that changed one since the last tag and
has no `### Upgrade` in its CHANGELOG section fails, and so does a patch version that changed one at all (a format that
moves is a minor version, « The version policy »). A new folder here adds its entry there, or a test fails.

## The schema diff

`release-check` sees that a schema file changed; `brain schema diff` says what the change narrows, so that a breaking
format change is seen on the PR that makes it, not at the version PR (wi-brain-schema-diff; spec-brain-data-compat
N6). It compares, between a tag and the working tree, every schema the change touches: the JSON Schemas
(`*.schema.json`) and the graph stores' `schema.yaml` (a store's, or a template's), in any repo. A **narrowing** is
what a file valid before would no longer satisfy:

- a JSON Schema: a property removed, a field newly `required`, an `enum` that lost a value (or appeared), a `type`
  that lost one (or appeared), a `const` added or changed, `additionalProperties` closed or constrained, a bound
  tightened or added, a `pattern` or `format` added or changed (a wider pattern cannot be told: it counts), an
  `allOf` entry added, a `$ref` changed, the format's `v` moved, and any keyword it does not weigh (`anyOf`, `oneOf`,
  `not`, `if`, `uniqueItems`...) added or changed. It walks the subschemas: `properties`, `$defs`, `items`,
  `additionalProperties`, `allOf`, `then`, `else` (the engine's records keep their conditional fields there);
- a `schema.yaml`: a node type, an edge type or a status removed, a status of a type removed, a prop newly required;
  an edge prop newly required, a value of an edge prop removed or its values newly listed, a prop newly required by a
  value (`edge_props:`, of an edge type the old schema had);
- either: the file removed or renamed (a reader looks it up by its path), or one it cannot read or compare (said,
  never a crash).

What only widens is no narrowing (an optional property, a type, `integer` to `number`, a status, a value, `false` to
a schema), and prose (`description`, `title`, `$comment`, `examples`) is not compared. A narrowing is resolved by the
PR's **Compat: line**, in its body or a commit message of the range, read as the scout reads `Root cause:`:

```text
Compat: migration mig-ddr-v2          v bumped (properties.v.const) and fixtures/formats/ddr/v2/ in the change's tree
Compat: breaking adr-2026-11-12-x     an adr- id: the decision that drops the reader, for every narrowing of the PR
Compat: additive                      what the PR claims: a narrowing found stays unresolved
```

A `migration` id with no hyphen (`TBD`) or a `breaking` line with no `adr-` id resolves nothing.

```bash
brain schema diff --against v0.3.2 [--pr-body FILE|-] [--strict] [--json]
```

The scout (`brain audit --diff`) shows each unresolved narrowing as a `schema.narrowed` info line, never blocking,
and a resolved one as justified. With config.json `audit.schema_diff_strict: true` (the owner's opt-in) it is a NEW
line, to fix or resolve in the PR, and `brain schema diff` exits 1 on it (or with `--strict`): a release never newly
refuses what passed. CI's advisory `schema-diff` job runs it on every pull request against its target's tip (this
PR's change alone, and its own commits' Compat: lines), with the PR's body as it was at the push (an edited body is
read at the next push, or by re-running the job), into the job's summary. `permissions.yaml`'s keys are constants of
`brain.permissions`; `schemas/permissions.schema.json` describes them (wi-brain-permissions-schema), a test keeps the
two in step, and the diff compares it like any schema. `brain.permissions` still reads the file itself: the schema
refuses nothing at run time.

## The contract registry

A public contract is what a reader outside a change keeps reading across an upgrade or a rollback: a program, an
older engine, a session's bash hooks. `brain.contracts` declares each one once, with its version, and holds every
change to one to that version and a decision (wi-brain-contract-registry). The registry gathers what the formats'
schemas (`brain.schema.SCHEMAS`), the migrations (`brain.migrations.FORMATS`) and the hook files already declared,
and adds what nothing declared. Each part of the engine declares its own in a module of `src/brain/declared/`
(`owner.py`, `queue.py`...), found by listing the folder: a new contract is a new file there, or a line of its part's,
and an id declared twice is refused:

| Kind | The contracts | Its version |
|---|---|---|
| `format` | every record and file schema (`ddr`, `sr`, `ar`, `event`, `config`, `members`, `readme`, `standards`, `modules`, `permissions`, `reference`, `notes`, `personas`, `focus`, `docgraph`, `catalogue`, `owner-card`, `owner-dossier`, `shift`); the store's `schema.yaml` as `brain init` writes it (`store-schema`); `projects.yaml`'s keys (`projects`) and its stacks' (`stacks`); `template.yaml`'s keys (`template`); each machine-local state file of `brain.migrations` (`state-<id>`); research_graph's layer catalogue (`graph-layers`: each layer's version and the digest of its file) | the schema's `properties.v.const`, or its id's `/v<N>` (`docgraph/v1`); a state file's `known_v`; none for the store schema, `projects`, `stacks` and `template` |
| `output` | the documents a program reads: `brain queue --json` (`queue`), `brain doctor --json` (`status`), `brain machines --json` (`machines`), `brain health --json` (`stack-health`), `brain graphs --atlas --json` (`graphs-atlas`: its keys and vocabularies), `brain modules --entries --json` (`modules-entries`: its keys), `brain next --all --json` (`next-all`: its keys), `brain owner sections --json` (`owner-sections`: its keys, the section ids, their floors and extensions, the card's fields and reaches); the workspace document (`workspace`), registered as a `format` since its cache is persisted | the schema's `v`; `brain.status/v<N>`; `brain.atlas.ATLAS`; `brain.hubentries.V`; `next-all/v<N>` (`brain.backlog.V`); `owner-sections`' `v` |
| `interface` | the CLI (`cli`: each command leaf, its positionals and its flags; `research-graph-cli`: the same of `research_graph`; `cli-leaves`: what each command declares it does, [mcp.md](mcp.md#what-each-command-declares)); `brain serve`'s HTTP read API (`brain-api`: its paths, envelope and error, [serve.md](serve.md)); the hook files bash reads (`hook-budget-mark`, `hook-announce-mark`, `hook-node-clis`, `hook-contract`, « The hook contract » above) | none for the CLI; `cli-leaves`' `brain.commands._declare.V`; `brain-api/v<N>`'s `N` (`brain.readapi.API`); a hook file's format line |

Each version is read from its one source, never retyped. A `--json` output the table does not name is the engine's
own: its flag is in the CLI's contract, its keys may change. One is declared, with a schema, a `v` and a contract test
as for the queue (« Out: the queue document »), when a program outside the engine first reads it.

`brain contracts` lists them. **The lock** (lock v2, wi-brain-engine-hot-files) is the folder
`src/brain/contracts.lock/`, one file per contract, so that two PRs which change different contracts never write the
same file:

| File | What it holds |
|---|---|
| `_lock.json` | the layout's version, `{"v": 2}` |
| `<id>.json` | the contract's `kind`, `where`, `v` and `schema` (its schema file, relative to the brain package); for one with no schema file, its `surface` (the keys a loader knows, a format line); for a split one, `"split": true` |
| `<id>/<part>.json` | a split surface (`cli`, `research-graph-cli`, `cli-leaves`), one file per top-level command (`cli/graph.json`: `graph`, `graph export`...; `_root.json` the top level's flags): each leaf and the list of its positionals and flags; for `cli-leaves`, each form and what it declares |

No digest is stored: the check computes a schema's from the schema file of the same tree (without its prose:
`description`, `title`, `$comment`, `examples`), and a surface's from the surface the file holds (lists kept as lists, as the code gives them), so a change to a
schema shows in a PR as the schema's own diff and a change to the CLI as the line of its command. Measured over the
40 PRs that moved the lock v1 (2026-11-26 to 2026-12-11), its 59 pairs of PRs open at the same time all conflicted on
its one file (the CLI's digest line moved with any command); one file per contract alone left 41 (the CLI's file);
the layout above leaves 1, two PRs on the same command's file. `brain contracts --write` writes it, never a hand: it
rewrites what moved, removes an entry no contract gives any more, and removes the lock v1's single
`contracts.lock.json` (the migration); `tests/test_contracts.py` refuses a lock the code no longer matches, a schema or
a migrated format left out of the registry, and a version that is not its source's.

Its readers tolerate and its writer is strict. A `_lock.json` whose `v` is above 2 is a newer engine's: the check
refuses to judge it (exit 2) rather than guess. A file of the folder that is no entry (not `*.json`, a folder no split
entry names) is left out; an entry this engine does not know is a contract like any other, judged added or removed; a
key of an entry it does not know is left out of the judgement (only `kind`, `v`, `schema` and the digest are judged),
and `--write` rewrites the entry without it. A `REF` before the move holds the single file of lock v1: the check reads
it with its digests as stored (lock v1 digested a schema and a surface as lock v2 computes them), so the move itself
judges no contract changed.

**The check**, `brain contracts check --against REF`, compares the engine repo's lock at `REF` with the working
tree's. Every contract added, changed or removed needs a **Contract: line**, in the PR's body or a commit message since
`REF`, that names it, the version it carries after the change and the ADR that decides it:

```text
Contract: queue v2 adr-2026-12-10-queue-v2              a contract with a version: the one in the tree after the change
Contract: queue v1 adr-2026-12-10-queue-held-p90        an additive key: the version kept, the decision still named
Contract: cli adr-2026-12-10-brain-x-renamed            a contract without a version: its ADR alone
```

An additive change (a flag or a command added, an optional key) names the ADR that already allows it, the one that
declared the contract when its Scope says what may grow under its version (the queue's: an additive key keeps `v`); a
change no ADR allows yet gets its own. A line whose version is not the tree's, or whose ADR is not an `adr-...` id,
resolves nothing; a version that goes down is refused whatever the line says. Two branches that move the same
contract's file (the same command of the CLI) can still conflict on it: take either side, then
`brain contracts --write`. The check exits 1 on either, and on a lock that the running engine's code no longer
matches when that engine is the tree's own (CI's editable install: a contract changed without `--write` is not
missed); 2 when `REF` or the repo cannot be read, the change deletes the lock, or a lock cannot be judged (a newer
layout, an entry that is not a JSON object, a key in two parts of a split surface). A `REF` with no lock (before the
registry) has nothing to compare and passes. Rewording a contract's `where` is no change. It holds every change to a contract to a stated
version and a decision; what the change narrows, and so whether it needs a new `v`, a migration or a major, stays
the schema diff's (above) and the version policy's ([release.md](../../../docs/release.md), « After 1.0 »). CI's
`contracts` job runs it on every pull request against its target's tip, with the PR's body as it was at the push, and
fails the run on an unresolved change.

## The upgrade test (`compat-prev`)

The fixtures prove each reader on its own; the upgrade test proves an engine on a real brain, in both directions
(wi-brain-upgrade-test; spec-brain-data-compat N8, COMPAT-2 and COMPAT-3). CI's `compat-prev` job runs it on every
pull request, from the last tag before the commit (`git describe --tags --abbrev=0 --match 'v*' HEAD`; no tag
fails the job), before any tag is cut:

```bash
python packages/brain/installer/stranger_test.py --source . --upgrade-from v0.2.5     # or --upgrade-from <a checkout>
```

1. **The previous engine writes** every registered format into a new brain: brain init, a decision, an AR, an SR,
   the older `permissions.yaml` and `members.yaml` (no command writes them), its own exec events. A format
   registered here (a `<format>/v<N>/` folder) that the test does not place fails it, so the test grows with the
   registry.
2. **This checkout is installed over it**, the pin moved if the version changed, and runs strict (`BRAIN_STRICT=1`):
   the store plan (`brain init` on the existing brain), `brain sync` (the documented step after an upgrade: the
   plugin rendered again), `brain check`, `brain record check` and the stranger test's Lite scenario.
3. **The rollback.** Each `newer` fixture's additive keys are laid over the brain's files (a format they reach no
   file of fails the step), a canary and a drill are put on record (their entries as `vault.canary` and `vault.drill`
   write them; no real seal), and the previous engine is installed back over this one, as the installer does until
   the pin moves. In read mode it runs `brain check`, `brain record check`, `brain permissions check`,
   `brain vault status` (which must show the drill), `brain perf` (the ledger's events) and a newer template's plan.
   An engine with the read mode must pass them, its `brain check` exiting 0, or 1 when its one failure is the plugin
   this checkout's `brain sync` rendered (files under `plugins/`: the hooks carry the engine's `brain_version`, so
   every version is not current under the one before; the rollback renders nothing again, as it writes nothing). One
   before the read mode (0.2.5) may only refuse the newer keys (every `error:`
   line an unknown key or field, no traceback). No file of the brain or of `$BRAIN_HOME/vault` is changed or removed,
   and the ledger's files only grow.
4. **And back.** This checkout is installed again and makes the same reads, all passing, the drill shown; nothing is
   lost over the round trip.

After each install the harness checks that brain's `direct_url.json` names the engine meant: the tag and HEAD can
share a version. The job uploads its report (`compat-prev-report`, every step's command, exit code and output).

### Negative controls

A harness that cannot fail proves nothing (wi-brain-harness-negative-controls: the review of brain #52 found seven
false greens in this one). `tests/test_harness_negative_controls.py` reruns the upgrade test with one fault injected
each (`stranger_test.py --fault NAME`), and requires a no-go failing at the step that guards against it and at no
other, then once without a fault, which must be a go:

| Fault | What it does | The step that must fail |
|---|---|---|
| `rewrite` | `config.json` saved again after the older engine's reads, the same data in other bytes | `no loss` |
| `truncated-ledger` | an exec ledger's first line dropped there (the older engine appended its own after) | `no loss` |
| `unreached` | the `members` format's newer fixture replaced by its older one: its additive keys reach no file | `newer data` |
| `wrong-engine` | the previous engine reinstalled in place of this checkout for the way back | `engine` |

The missing tag needs no seam: `--upgrade-from ""` is refused before any install (a fast test). The plain stranger
test's control installs the last tag and denies the invented owner's name (`--deny "people:Ada Example"`): its leaks
must be found, every step ok. An upgrade rerun installs the engine four times (each on a copy of the checkout: pip
builds one in place, so two runs on the same one break each other): about 10 minutes on Windows. The reruns are
skipped unless selected,

```bash
pytest packages/brain/tests/test_harness_negative_controls.py -m harness -n 3
```

and CI's `harness-controls` job runs them on a pull request that touches `stranger_test.py`, the test fixtures, the
package's `pyproject.toml`, the controls or the workflows. The seams themselves are tested fast in the default suite. A new guard of the harness gets
its fault in `stranger_test.FAULTS` and its rerun here.

`tests/test_ci_workflows.py` checks the engine's own workflows: a step that writes a command substitution to
`GITHUB_OUTPUT` (`>>` or `tee -a`, in bash or pwsh; directly, or through a variable assigned one) must test first that it is not empty (`test -n`, or
`${var:?}`): an empty output is no error to the shell, and compat-prev once went on green with no tag. It also holds
`ci.yml`'s `concurrency` block: a push to a pull request cancels the run of the head it replaced, and no run of main or
of a tag shares a group with another. It reads only this repository's `.github/workflows`, so no user repository is
newly refused.

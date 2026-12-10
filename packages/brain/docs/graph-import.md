# Graph import: decision records into a generated store

`brain graph import ADAPTER` (`brain.mdrecords`) runs an import adapter (a graph adapter of direction `import`,
[tiers.md](tiers.md#graph-adapters)): it reads a folder of Markdown records into a research_graph store of its own.
The records stay the truth. The importer only reads them, and the store it writes is generated: each run replaces it
whole, nobody edits it by hand, and it is never a second source. Its first format is `md-records` v 1
([formats.md](formats.md#the-formats)): Markdown decision records, each opening with a YAML front matter that gives
its id, its type, its status, its title and its typed links to other records.

```text
brain graph import ADAPTER [--from DIR] [--out DIR] [--dry-run] [--json]
```

- `ADAPTER`: the id of an adapter declared in `config.json` `knowledge.adapters` (or in the engine's `tiers.yaml`
  `adapters:`), with `direction: import` and `format: {id: md-records, v: 1}`. A declaration that `brain check`
  refuses, a planned one, another direction or a format this engine does not read is refused (exit 1).
- `--from DIR`: the records' root. Default: the declaration's `select.from`, relative to the brain's root (a clone
  beside it, `../lab`).
- `--out DIR`: the store to write. Default: `$BRAIN_HOME/adapters/<id>/graph` when the declaration's `state` is
  `adapters/<id>`. A declaration with `state: none` needs `--out`.
- `--dry-run`: read and report; write nothing. `--json`: the report as JSON (what `import.json` holds).

Exit 0 once the store is written (or read, with `--dry-run`), whatever the records' own problems: they are reported,
never fixed. Exit 1 on a refusal or an error: no adapter, a select it does not understand, a source that is not a
folder, no record, a target it must not replace, a store that does not load, a write that fails.

## A declaration

```json
"knowledge": {"adapters": {"lab": {
  "genre": "graph", "title": "a lab's decision records, read into a generated store",
  "direction": "import", "exit": "machine", "source": "graph", "key": "id", "owns": [],
  "select": {"from": "../lab", "dirs": ["docs/Q", "docs/DR", "docs/REF"],
             "links": ["motivates", "triggers", "tests", "adopt_for"], "resolve": {"gate": "Q"},
             "names": {"pattern": "^(\\d{3})_", "id": "DR-{:03d}", "type": "DR"}},
  "class_ceiling": "private", "format": {"id": "md-records", "v": 1}, "command": "brain graph import lab",
  "state": "adapters/lab", "class": "extra", "profile": "custom", "provides": ["records graph"],
  "requires": [], "resources": {}, "fallback": "the records themselves, read in their repository"}}}
```

An import owns nothing (`owns: []`): the store it fills is generated, and the source stays the authority for every
field. Its exit is `machine` when the store stays under `$BRAIN_HOME` (a folder classed sealed and derived,
[vault.md](vault.md)).

`select` (the format's, `md-records` v 1; an unknown key is refused):

| key | what it says |
|---|---|
| `from` | the records' root, relative to the brain's root (`--from` replaces it) |
| `dirs` | the record folders under the root, read in this order (the `*.md` files directly in each, by name); never a path outside the root |
| `links` | the front-matter keys whose values are record ids (a list, or one id): an edge of the key's name to each |
| `resolve` | `{key: type}`: a scalar key whose value names the one record of that type that carries the same value under the same key (`gate: Q`: a record's `gate: G1` is an edge `gate` to the Q record whose own `gate` is `G1`) |
| `names` | `{pattern, id, type}`: the id a file without a front-matter id takes from its name (the pattern's first group, a number when it is digits, into `id`); such a record has no links, its title is the rest of its name, `props.named` is true |

## The store

| file | what it holds |
|---|---|
| `schema.yaml` | the node types, edge types and statuses met (`unknown` always) |
| `nodes/records.yaml` | one node per record: `id`, `type` (else `Record`), `status` (as text, else `unknown`), `title`, `props` (every other front-matter key, a date as ISO text; `file`, its path under the root) |
| `edges/records.yaml` | one edge per link: `from`, `to`, `type` (the key) |
| `edges.yaml` | empty |
| `import.json` | `format`, `v`, `adapter`, `engine`, `imported_at`, `source`, `commit` (the source's `git rev-parse HEAD`, null outside git) and `dirty` (uncommitted changes in the record folders), the counts, and what was left out |

What is left out, listed in `import.json` and counted on the command's line:

- a file without a front-matter id (and no `names` match): `no_id`;
- a front matter that does not parse: `unreadable` (its name may still give it an id through `names`);
- an id a previous file already gave: `duplicates` (the first file, in the order of `dirs` then by name, keeps it);
- a link to an id no record has: `dropped_links`;
- a resolve with several candidate records: `unresolved`;
- a second key between the same two records: `collapsed` (research_graph holds one edge per pair; the first key, in
  the order of `links` then `resolve`, keeps it).

Read it with research_graph: `research_graph --store $BRAIN_HOME/adapters/<id>/graph --repo-root <root> check`, then
`query`, `decisions` or `export`.

## The source is only read

The importer opens the record files for reading, and runs `git rev-parse HEAD` and `git status --porcelain` in the
source; it follows no symbolic link out of a record folder. It refuses a target inside the source's root, and a
folder that is not a store it wrote (no `import.json` of format `md-records`): a hand-written store is never replaced.
The same holds for the two folders beside the target it uses, `<out>.new` and `<out>.old`: one that holds any file
but the store's own is refused, never removed. A record folder that is a link or a junction leading out of the root
is refused too.

## A run cut midway

The store is written beside its target (`<out>.new`), loaded by research_graph, then moved into place: the previous
store goes to `<out>.old`, the new one takes its place, the old one is removed. A store that does not load is removed
and the previous one stays; a move that fails puts the previous store back. A run killed between the two moves leaves
`<out>.old`: the next run puts it back before it writes.

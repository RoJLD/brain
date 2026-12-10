# The impact of a change: `brain impact` and `brain code-map`

Before a branch merges, `brain impact` says what its code carries in the graph: which features, items, decisions,
specs, docs and tests rely on the code it touches. Zero token and read-only. It runs from the changed repo (a
worktree of it too), like `brain audit --diff`.

```
brain impact                      # from the merge base with the default branch to the working tree
brain impact --diff main          # from merge-base(main, HEAD)
brain impact --diff A..B          # the commits A..B only (a replay)
brain impact --json               # the whole chain and the checklist
brain impact --markdown           # the checklist as a PR body's section, its tasks ticked by hand
brain code-map [--project P]      # the CodeRefs resolved in the code index, and the coverage
```

## The chain

1. **The change.** The files from the base to the working tree, untracked files included, and their hunks
   (`git diff -U0`), read as the scout reads them. The hunks go through the engine's one diff reader (`brain.diffs`,
   see the guards runbook, « How the guards read a diff »): your `diff.noprefix`, `diff.relative` or
   `diff.suppressBlankEmpty` changes nothing, and a deleted line `-- x` is never a header.
2. **The symbols touched.** GitNexus's code index holds the repo at its indexed commit (`brain index`). The hunks of
   the diff from that commit, on the files the change touches, are matched to the indexed symbols whose lines they
   overlap: the query GitNexus's `detect_changes` runs, sent through its MCP `cypher` tool. `detect_changes` itself
   cannot serve: it diffs GitNexus's own clone, inside its container at the default branch, never this checkout or
   its branch. Then the callers of those symbols, `--depth` levels up (2 by default), along the CALLS edges GitNexus
   resolved; the calls it guessed from a name alone (confidence about 0.5) are left out.
   GitNexus counts lines from 0 (tree-sitter's rows): they are shifted to git's count, from 1.
3. **The CodeRefs.** The code map joins each touched symbol and each caller to the CodeRefs that name it; a file's
   CodeRef is touched by any change to the file, and a symbol the index does not place (an assignment it keeps no
   node for, a file it does not index) is looked up by the AST of both sides. A CodeRef whose file the change deletes
   or moves away is touched whatever the index holds (`removed with its file`, `its file moved to ...`): it now names
   a path that is gone.
4. **The graph.** The nodes relying on those CodeRefs, by research_graph's reliance (`implemented_by`, `part_of`,
   `depends_on`, ...): features, their parent features, the domain layers. Around them: the Doc sections that document
   them or name a changed file, the Test modules that test them or cover the touched code and the CI jobs that run
   those, the ADRs and SDRs linked to them (the current one when a decision was superseded), their specs, the open
   items that deliver them and the DDRs pending on those items.

## The checklist

The demo project of the tests (`tests/test_impact.py`): a change edits `go` in `src/lab/core.py` and adds a test.

```
== impact demo/lab: main@419fa01..worktree, 2 file(s) changed
symbols (GitNexus, index at 419fa01): 3 touched in 1 file(s), 2 caller(s)
CodeRefs touched (3):
  code:lab:lab/cli.py::main  caller: Function:src/lab/core.py:go (depth 1)
  code:lab:lab/core.py::Engine.run  caller: Function:src/lab/core.py:go (depth 1)
  code:lab:lab/core.py::go  symbol
checklist:
[ ] features whose status may change (3):
    feat-all (partial): part of a touched feature; this change may complete it (have) (through its part)
    feat-cli (have): implemented by code:lab:lab/cli.py::main; check it still holds
    feat-go (planned): implemented by code:lab:lab/core.py::go; this change may make it partial or have
[ ] docs to update (2 section(s) in 2 file(s)):
    README.md: CLI (documents feat-cli)
    docs/guide.md: Core (names src/lab/core.py)
[ ] ADRs and specs to re-read (2):
    adr-new (active): New decision (via feat-go)
    spec-go (active): Go spec (via feat-go)
[ ] tests to run (4):
    pytest tests/test_cli.py tests/test_core.py tests/test_new.py
    tests/Lab.Tests.ps1 (pester)
    CI: .github/workflows/ci.yml::test
    and 1 wider test module(s) of these features, covering none of the touched code (--json: wider_tests)
[ ] open items that deliver these features (1):
    wi-go (todo): Ship go
[ ] decisions pending on them (1):
    ddr-go (pending): Which go?
touched symbols no CodeRef names (2; the graph does not see them): src/lab/core.py::helper, src/lab/core.py::go
```

- **Features**: a planned or partial feature may move (`brain features set`); a feature that has it should still
  hold.
- **Docs**: the sections that document a node relying on the code, or that name a changed file (a section of a doc
  the change already edits says `changed here`, one it deletes or moves away `removed by this change`).
- **Tests**: the modules whose covered files meet the touched code (the changed files and the touched CodeRefs',
  a caller's included), the modules the relying nodes are `tested_by` that say nothing of what they cover, and the
  test files the change adds or edits; never a module the change deletes or moves away, so the `pytest` line runs.
  A `tested_by` module covering none of the touched code is one of the features' wider tests, counted apart. The
  `tested_by` edges are those `brain sync` derives (the links of the docs and tests, and, once it is built,
  `wi-brain-test-links-auto`'s from imports and coverage).
- **Malformed CodeRefs**: an active CodeRef whose id the grammar refuses is left out and named on the last lines.
- **Touched symbols no CodeRef names**: code the graph does not see; a CodeRef on them (`brain features link --code`)
  brings them into the next impact.

## The settings a change sets

A change to the brain's own `config.json` or `permissions.yaml` (the repo whose store holds the Setting nodes,
docs/premises.md) adds a section: the Setting nodes whose value differs from the base to the change, key by key
(the values as the nodes show them: a masked key `<masked>`, an object or a long list none; an object that changed
only through its keys is left to them), each with the ADRs it is
`decided_by` (also listed among the ADRs to re-read, `via` the setting) and the choices that rest on it or are
revisited when it changes (its premises, with what they hold).

```
[ ] settings changed (1): the decisions behind them, the choices resting on them
    cfg:alpha:config:engine.pin: "v1.0.0" -> "v2.0.0"; decided by adr-2026-10-30-pin-the-engine
      rests_on by adr-2026-11-01-strict-views (holds v1.0.0)
```

`--json` gives them as `settings`: `{id, key, file, from, to, decided_by, resting: [{id, type, holds, when, then}]}`
(an added key). A side that cannot be read is said under `stores`.

## The decisions at stake

From the change, the entry adapters name the nodes it changes (`brain.decisionimpact`, docs/premises.md « The impact
of a change »): the touched CodeRefs, the Settings above, the Doc sections of a changed file, the ADRs the decision log
gains, the DDRs whose record changes, the nodes the store's hand node files add, change (with their status before
and after) or remove, the Package nodes anchored in a changed lock. One reverse traversal then lists the
decision-bearing nodes they put at stake, grouped by effect, two levels deep:

```
[ ] decisions at stake (3: 1 weakens, 1 enables, 1 review): re-read each; brain decision impact --diff
    weakens (1):
      adr-2026-01-03-meet-on-mondays [ADR active] Meet on Mondays  (rests on adr-2026-01-02-cups, itself at stake (enables))
    enables (1):
      adr-2026-01-02-cups [ADR active] A format for the cups  (revisit when wi-later done: now done; then JSON)
    review (1):
      wi-now [WorkItem todo] Now  (decided by adr-2026-01-02-cups)
```

`--json` gives `changed_nodes` (`{id, how, before, after, source}`) and `at_stake` (the rows of `brain decision
impact`'s `at_stake`), two added keys. `brain decision impact --diff` prints this part alone.

## Where it is read

- **A PR body** (`--markdown`): the same checklist under a `### Impact (brain impact --diff)` heading, each entry a
  task (`- [ ]`) with its details nested under it, every text escaped for GitHub's Markdown (`*`, `_`, `` ` ``, `[`,
  `<`, `&`, `$`, `|`, `~` and the backslash; `@` and `#` followed by an invisible word joiner, so a title never
  mentions anyone nor links an issue or a commit; a list marker at an item's start escaped; a line break folded into
  a space), so a title never turns into markup, math, an entity or a notification. A procedure that opens a PR (the private brain's close-item step, say) appends it to the
  body before `gh pr create --body-file`.
- **The cockpit** (`brain tui`): the Health tab's second view, Impact (`v`), shows `brain impact --diff` of the
  checkout the cockpit runs from: a worktree's branch against the default branch, read at each probe (GitNexus when it
  answers, else the file level, said so). On the default branch with nothing changed it says so; a folder that is
  not a git checkout says why it was not read; any failure of the impact is the frame's own line, never the probe's
  (the alerts, the audit and the health of the same probe go on). It runs the whole impact at each probe (git, the
  store, GitNexus's queries): the probe's interval (`--probe`, the Settings tab) is its cost knob.

## Overlays

A project may read another repo's graph store with its own, read-only: `overlays:` in `projects.yaml` (a path or a
list, relative to the project's root, e.g. `../ops-repo/ops/graph`), research_graph's `--overlay` format (the
overlay's own `schema.yaml`, `nodes/`, `edges/`, and `external.yaml` listing the ids of the project's first store it
points to). `brain impact` walks the first store with its overlays applied, so a feature of the overlay that relies on
a touched CodeRef is in the checklist, and the code map places the overlay's CodeRefs too. An overlay that cannot be
read (no `schema.yaml`, an id it shares with the store, an unknown endpoint) is left out whole, never half applied,
and named on the checklist's last lines (`store: overlay ...`). From a worktree of the project the overlays are
those of the registry's entry, resolved beside the main checkout. Nothing is ever written to an overlay. An engine
before the one that reads `overlays:` takes it for an unknown key (a note, an error under `BRAIN_STRICT`): pin the
engine first.

## On a worktree: codebase-memory-mcp

When codebase-memory-mcp is installed ([`code-index.md`](code-index.md)), `brain impact` on a worktree asks it first,
and it is GitNexus's fallback elsewhere (`--backend gitnexus|cbm` names one). It indexes the checkout in place under
a temporary name, its `detect_changes` against the base gives the touched symbols and their callers, and the
temporary index is deleted. Its second line:

```
symbols (codebase-memory-mcp, this checkout indexed in place): 1 touched in 1 file(s), 5 caller(s)
```

`--json`'s `mode` is then `cbm`, the symbols' and callers' ids CBM's qualified names. A commit range is not asked of
it (it reads the working tree). When it fails, the next backend is tried, and the file level's line gives every
reason, joined by `; `.

## Without GitNexus

When the GitNexus stack does not answer, the repo is not indexed, its indexed commit is not in this checkout, or the
code map of the repo fails (a query that times out), the impact is at the file level and its second line says so
and what to run:

```
FILE LEVEL (no symbol, no caller): gitnexus does not answer at http://127.0.0.1:4747: brain up gitnexus, then brain index brain
```

Every CodeRef of a changed file is touched, a Python symbol's CodeRef narrowed by the AST of the base and of the
change (research_graph's code-check lookup, decorators and body included); no caller is followed. A CodeRef whose
file the change deletes or moves is touched (`removed with its file`, `its file moved to ...`).

When the index is older or newer than the base, the diff from the indexed commit also holds what the default branch
changed in those files since: those symbols count as touched too, and a note says so (`brain index` the repo).

## The code map

`brain code-map` resolves each active CodeRef of the project's stores to its node in the code index, as the code
layer's design (2026-10-17, §3.7) drew it:

| CodeRef | GitNexus |
|---|---|
| `<repo>` | the indexed repo, named after its folder |
| the path, `src/<path>` else `<path>` | a `File` node's `filePath` |
| a top-level name | a `Class` or `Function` no other definition encloses, else a `Variable` (an assignment) |
| `A.b` | a member of class `A` (its `HAS_METHOD` and `HAS_PROPERTY` edges) |
| a symbol the index does not hold | unresolved; its `File` stands in |

It writes `<BRAIN_HOME>/code-map/<project>.json` (derived and machine-local, never written into a store) and prints,
per repo, the indexed commit, the CodeRefs resolved and the coverage: symbols with a CodeRef over all symbols
(`Class`, `Function`, `Method`), files with a CodeRef over the indexed files; then each CodeRef that does not resolve
and why. Exit 1 when GitNexus does not answer (nothing written), 2 when no stack declares `index:`. `brain impact`
builds the same map in memory for the changed repo.

The map lives with the code index in the brain package, not in research_graph: research_graph never calls a service
(the core runs without one), and the stack, its MCP client and the indexed commits are the code index's.

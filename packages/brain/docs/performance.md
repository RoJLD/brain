# Performance: budgets, the bench, what is lazy

The brain runs on every tool call of a session (the guard hook) and at each command a session types. Its speed is
held by budgets, measured by a bench in the repo and guarded by a test of the import graphs
(`wi-brain-perf-budgets`, `wi-brain-cli-lazy-imports`).

## Budgets

| Path | Budget | Measured by |
|---|---|---|
| The guard hook (`hooks/guard.sh`, PreToolUse) | under 100 ms p95 per tool call | `guard-prefilter`, `guard-shell`, `guard-edit` |
| A read command (`brain item show`, `brain next`, `brain queue`) | under 300 ms p95 | `item-show`, `next`, `queue` |
| `brain --version`, the command line's start | under 300 ms p95 | `version` |

The order of the work, from the item: lazy imports first, then a graph index (a parse cache, then an index or the
resident `brain serve`), and a compiled rewrite only for what still breaks its budget (the guard hook:
`wi-brain-native-hooks`). The bench says which.

## The bench: `python -m brain.perfbench`

```
python -m brain.perfbench [--runs 20] [--root REPO [--item ID]] [--case NAME]... [--imports] [--check] [--json]
```

Each case is a fresh process run N times after one warm-up, as a session runs it: `floor` (`python -c pass`, the
interpreter's own start), `version`, `help` (every parser built: no budget), the three guard cases (`bash -p
guard.sh KIND` on a tool call's JSON: `ls`, which the prefilter lets through without Python; `rm`, which the Python
guards judge; an Edit) and, with `--root`, `next`, `queue` and, with `--item`, `item show`. It prints n, the cold
run (the warm-up), p50, p95, max and the verdict against the budget; `--imports` adds each command case's import
time and brain modules; `--check` exits 1 when a case breaks its budget.

It runs with a temporary `HOME` and no `BRAIN_HOME` (a fresh user's: no ledger line in the real `~/.brain`, the
defaults of config.json; `--home` keeps the real one) and without `PYTHONDONTWRITEBYTECODE` (an installed engine has
its bytecode). The figures are the machine's: compare a before and an after on one machine at one load, never two
machines. Keeping them over time, beside the machine's load, is the observatory's job (`wi-brain-perf-observatory`,
not built yet); the bench is the reproducible measure until then.

To compare two versions: a worktree and a venv of each (`pip install -e .` then `pip install --no-deps -e
packages/brain`), then the bench with each venv's Python on the same `--root`.

## What is lazy

- **The command registry** (`brain.commands._registry.module_of`): a command line imports its own command module
  alone, found by its file name (`brain item show X` reads `brain.commands.item` and what it imports, none of the
  other commands). `brain --help`, an alias (`brain lessons`), a project's plugin (`brain <project> ...`) and a typo
  load every module, as before: the epilog lists every command, a plugin is told from a command by the full list,
  argparse's error names every choice. A help before the command word (`brain -h item`) is brain's help.
- **`brain --version`** builds the parser with no command at all and reads no config: `brain`, `brain.cli`,
  `brain.nowindow`, `brain.plugins`, `brain.commands` and its registry, nothing else (no YAML, no graph).
- **`brain.cli`'s imports** are made in the function that needs them; its facade names (`cli.graph`,
  `cli.check_registry`...) are imported when first reached.
- **`brain.commands._common`** imports `brain.projects` alone at its top; `brain.plugins` imports the registry of
  projects only where it reads it.
- **The cockpit** (`brain.cockpit`, the TUI) stays out of `brain next` and `brain queue`: `brain.tidy` and `brain
  queue apply` import `brain.detail` where they use it.

A command module may still import its domain modules at its top: they are the command's own and load only when it
runs. A module shared by many commands keeps its top-level imports to what every caller needs.

## The YAML parse cache

`research_graph.yamlio` memoises each parsed store file per process; a command now keeps that memo on disk too, in
`<BRAIN_HOME>/cache/yaml` (`yamlio.disk_cache`, opened by `brain.cli` around the command's run). A file a command
has not parsed yet is read back from its entry when the entry was made from the same path, size and modification
time by the same parser (the entry's layout version, the loader, PyYAML's and research-graph's versions; a write
within 2 s of the read is checked against the text's digest, as in memory); else it is parsed and its entry written
whole (a temporary file, then a rename). An entry is the memo's pickle, read back by an unpickler that builds the
types a safe YAML load gives and refuses every other class: an entry is data, never code. A cache that cannot be read
or written is skipped, never an error. The cache is disposable (deleting the folder costs one full parse), versioned,
and off under `RESEARCH_GRAPH_YAML_CACHE=0`; nothing opens it but a command (no environment variable names a folder).

**Only files of class private or below go to disk** (`brain.yamlcache`): a file's class is the strictest of
config.json `classes.stores` (its glob read against the config's repo and against the repo that holds the file, so a
worktree of a project's repo is classed as its main checkout; the deepest machine path that holds it, as
`$BRAIN_HOME/...` or `~/...`) and of the class floor of every registered project whose repo holds it, as
`brain.jsonld` reads a store's class. A confidential, sealed, resident, secret or tenant file stays in memory for the
process, and the entry it may have left from before is removed. It fails closed: a config.json named or found but
unreadable, malformed classes, an unreadable registry or scope tree keep every file in memory; a project whose floor
cannot be read keeps its repo's files in memory. On the owner's records, `records/ddr/**` is confidential: `brain
item show` re-parses its 826 DDR files on each run, which is most of what is left of its time.

**The folder is bounded**: the first write of each process sweeps it, removing the entries not rewritten for 30
days, then the oldest ones until it holds at most 256 MiB (`yamlio.DISK_MAX_BYTES`; every worktree of a project adds
its own copy of its stores, since an entry is keyed by the file's path). One process's writes may pass the bound
until the next process sweeps.

It needs the research-graph of the same release (the `brain` package pins its tag): with an older one, the command
runs without it.

## The import-graph test

`tests/test_perf_imports.py` runs each hot path in a fresh interpreter and reads the modules loaded at its exit
(`sys.modules`, no wall clock, so it holds on a slow CI runner): `brain --version` loads the skeleton above and no
YAML; `brain item --help` loads `brain.commands.item` and no other command; `brain next` and `brain queue` leave the
cockpit, networkx, Textual and psutil out; the guard hook (`guard.py shell`, `guard.py edit`) loads no command, no
`brain.cli`, no cockpit, no graph loader and at most `GUARD_MAX_BRAIN_MODULES` brain modules. A module that comes
back into one of these paths fails it: move the import into the function that needs it, or raise the bound in the
same PR, knowingly. `tests/test_cli_lazy.py` checks that each command's parser, built alone, is the full parser's
(help and arguments), and that every `brain ...` line of the README and the docs parses alike either way.

## Measured (2026-12-11)

One Linux machine (16 cores, Python 3.14, load average about 4), the bench with `--runs 10` on the owner's records
(`--root` the Brain repo, 5 registered projects, about 900 store files), p50 / p95 in ms:

| Case | Before (0.11.0) | After | Budget |
|---|---|---|---|
| `version` | 857 / 913 | 62 / 75 | 300: met |
| `help` | 810 / 914 | 791 / 871 | - |
| `guard-prefilter` | 6 / 7 | 8 / 8 | 100: met |
| `guard-shell` | 137 / 140 | 143 / 175 | 100: over |
| `guard-edit` | 160 / 172 | 146 / 169 | 100: over |
| `item-show` | 3,542 / 3,638 | 1,024 / 1,077 | 300: over |
| `next` | 4,551 / 5,026 | 2,222 / 2,282 | 300: over |
| `queue` | 3,902 / 4,127 | 1,731 / 1,895 | 300: over |

The read commands' figures above are from before the class gate on the cache (every file cached). With it, measured
back to back with the base at a lower load (about 2): `version` 706 to 55, `item-show` 3,030 to 2,362, `next` 3,589
to 2,822, `queue` 3,031 to 2,480 (p50, ms): the confidential DDRs, re-parsed on each run, are most of what is left.

The engine's own ledger over the 7 days before (`brain perf --categories`, every session of the machine, under its
real load) gave the guard p95 573 ms for `shell`, 614 ms for `edit` and 32 ms for `prefilter`.

What still breaks its budget, and why:

- **The guard hook** (Python): about 15 ms of interpreter, 60 % importing `brain.guards` and its checks (a 5,400-line
  module, the floor's parsers), and about 300 regular expressions compiled in each process (one alone, the floor's
  environment-assignment pattern, about 45 ms). Lazy imports do not move it: every check runs on every call. Its
  route is the compiled hook (`wi-brain-native-hooks`); the prefilter, which lets most read-only shell calls through
  without Python, is already within budget.
- **The read commands**: the private stores' parsing is gone from the warm path; what is left is the confidential
  records' parsing (826 DDRs, which the class rule keeps off the disk), the command's own work over every store of
  every project (`item show` checks an id across the stores; `next` and `queue` read the decision records, the JSON
  ledgers and the graph through networkx), the domain modules each command imports (`next`: the lots,
  collisions and waves modules, about 130 brain modules), and regex compiles. Their route is a graph index that
  answers a read without loading every store (an index refreshed when the graph changes, or the resident `brain
  serve`, which keeps the confidential records in its memory, never on disk), then the lazy imports of the domain
  modules they need.

# Performance: budgets, the bench, what is lazy

The brain runs on every tool call of a session (the guard hook) and at each command a session types. Its speed is
held by budgets, measured by a bench in the repo and guarded by a test of the import graphs
(`wi-brain-perf-budgets`, `wi-brain-cli-lazy-imports`).

## Budgets

| Path | Budget | Measured by |
|---|---|---|
| The guard hook (`hooks/guard.sh`, PreToolUse) | under 100 ms p95 per tool call | `guard-prefilter`, `guard-shell`, `guard-edit` |
| A read command (`brain item show`, `brain items`, `brain next`, `brain queue`) | under 300 ms p95 | `item-show`, `items`, `next`, `queue` |
| `brain --version`, the command line's start | under 300 ms p95 | `version` |
| A tick of the machine's sampler (`brain sample --tick`, every minute) | under 1,200 ms p95: 2 % of a core | `sample-tick` |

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

## Load or code: `brain perf --engine`

A command that got slower did so because the engine changed or because the machine was busy. The engine's exec ledger
tells them apart without a sampler (`brain.perf.load_split`, `wi-brain-perf-load-split`), for the commands whose median is
1 s or more, the ones that took the most time first:

- **load**: a run's concurrency is the number of other brain runs of 1 s or more alive when it started. The table gives
  the median with 0-1 other (« quiet »), 2-3, 4-7 and 8 or more. The factor compares the loaded runs with the quiet median
  of **their own version**: a slower version that ran on busy days is not taken for load;
- **code**: the quiet median of each engine version, and the factor from the first to the last;
- the **verdict**: `code`, `load`, `code and load`, `steady`, or `unknown` when a side has fewer than 5 runs. A side grew
  when its factor is 1.5 or more and it added 1 s.

`--task TEXT` judges the commands that hold the text, every run still counting as load; `--json` has it under `load_split`.
The commands that stay up waiting (`brain serve`, `brain mcp serve`, `brain tui`, `brain sample`, `brain gate`, `brain
ship`) are neither judged nor load. Only brain runs are seen: what else kept the machine busy is in its history (`brain
sample --tick`).

## What ran at the peak: `python -m brain.perfmachine`

```
python -m brain.perfmachine [--day YYYY-MM-DD | --since 7d] [--host HOST] [--top N] [--json]
```

It answers « what are we doing when the machine is at its highest? »: the samples of `brain sample --tick` joined by
time with the exec, events, guards and token ledgers (`brain.perfmachine`, `wi-brain-perf-machine-join`), for today by
default. Local, read only, at zero token, in UTC. On a loaded machine it takes about 9 s for a day and 10 to 25 s for 28
days: even for one day it reads the last 28 days of the exec ledger and of the raw samples, so it grows with what they
hold.

- **What is known comes first**: the samples, the time they cover, the gaps of more than 15 min, and each ledger. What
  is not known is said, and is `null` in `--json`, never 0: a ledger that is not there (« no guards ledger for
  2026-12 », listed in `missing`), a peak on a day or in a month the ledger has no file for (its `absent`) or before
  its first line, a measure a sample lacks, the tokens after the token ledger's last write (« token ledger as of
  10:30 »).
- **A peak** is the samples within a tenth of the period's highest value, those 5 min apart or less taken as one, for
  the CPU and for the committed memory. The longest come first, and the one with the highest value is always shown. The
  line follows the period, so a quiet day has its peaks too.
- **Its label** says what ran. CPU: the owners of the samples (suites, sessions, brain commands, MCP servers, other
  programs) in % of the whole machine, all its cores, the three biggest and the others' sum, for example `pytest
  (session lot-x) 61 %, brain check x2 12 %, unattributed 9 %`. Memory: what grew against its usual, `mcp node 12.0 GiB
  (usually 1.5)`. Under it: the brain runs of 1 s or more alive in the peak, the sessions active, started and ended, the
  guard's runs and decisions, and the tokens of the hours it touches (the token ledger knows the hour, not the minute).
- **`mostly unattributed`** comes first when more is unattributed than all the named owners hold together. A sample
  names the processes alive when it is taken: one that started and ended between two samples is in the machine's CPU and
  in no owner. A suite's git and Python children are such, so a peak under a suite often reads so.
- **Load or code**, for each command whose median is 1 s or more. `load`: its runs with 70 % of CPU or more, by the
  samples that cover them, over the quiet median of their own version. `code`: the quiet median of the period's
  version over an earlier one's, over 28 days. The words and the thresholds are those of the section above, `unknown`
  under 5 runs included. When the runs the samples cover are too few for a side, the others join them, told by how many
  other brain runs were alive, and its factor carries a `*` (`by: ledger` in `--json`); a run the samples saw on a busy
  machine is never a quiet one. The runs no sample covers are counted, and the slow commands no run of which succeeded.

One machine at a time: the samples and runs of another host are counted and left out (`--host` reads it). The events,
the guards and the tokens name no host, so they are joined with this machine's own samples only. No command line, path
or reason is printed; a session is its short name or the first 8 characters of its id. A run still going is in no
ledger yet, so today's last peak may lack it. Exit 2 on a bad `--day` or `--since`.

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
- **The guards' patterns** (`brain.lazyre`): a guard process judges one call and exits, and most of its patterns are
  for calls it is not judging. `lazyre.compile` keeps a pattern's text and compiles it at its first use; `.pattern`
  is read without compiling. A pattern at the top of a module the guards import goes through it.
- **The guards' imports**: `brain.notes`, `brain.inventory`, `brain.privatecopy` and `brain.fragmenttitles` load in
  the check that reads them.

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

**Only files of class private or below go to disk** (`brain.yamlcache`): a file's class is the strictest of config.json
`classes.stores` (its glob read against the config's repo and against the repo that holds the file, so a worktree of a
project's repo is classed as its main checkout; the deepest machine path that holds it, as `$BRAIN_HOME/...` or `~/...`,
or that holds the same file in the main checkout of its worktree) and of the class floor of every registered project
whose repo holds it, as `brain.jsonld` reads a store's class. Where a project's root, or a store of its own, is in no
git checkout, that folder stands for the repo: the floor holds the files under it, a checkout inside it included, and a
glob is read from such a root too, for a file in no checkout. A link is classed where it leads. A confidential, sealed,
resident, secret or tenant file stays in memory for the process, and the entry it may have left from before is removed
when the file is read again. It fails closed: a config.json named or found but unreadable, malformed classes, an
unreadable registry or scope tree keep every file in memory; a project whose floor cannot be read keeps its repo's files
in memory. On the owner's records, `records/ddr/**` is confidential: `brain item show` re-parses its 826 DDR files on
each run, which is most of what is left of its time.

**The folder is bounded**: the first write of each process sweeps it, removing the entries not rewritten for 30
days, then the oldest ones until it holds at most 256 MiB (`yamlio.DISK_MAX_BYTES`; every worktree of a project adds
its own copy of its stores, since an entry is keyed by the file's path). One process's writes may pass the bound
until the next process sweeps.

It needs the research-graph of the same release (the `brain` package pins its tag): with an older one, the command
runs without it.

The gate's class check is made once per folder for what the folder decides (its resolved path, its repo, the machine
paths that hold it) and once per file for the rest (its store glob, a machine path that is the file itself): a
store of a thousand node files is classed in a few milliseconds, where building every parent path of each file cost
about a second on Windows (`tests/test_read_index.py` checks the answers against the check as it was).

## The read index: snapshots of what a read builds

The YAML cache saves each file's parse, but a read still stats, opens and checks every file of a store, then builds
its graph again: with a store of one file per item, that is most of a read command's time. A command's run keeps
the built results too, in `<BRAIN_HOME>/cache/index` (`research_graph.snapshots`, opened by `brain.cli` beside the
YAML cache, behind the same class gate):

| Snapshot | Built by | Its sources |
|---|---|---|
| `store` | `research_graph.loader.load_store` (a store with its own schema) | schema.yaml, edges.yaml, `nodes/*.yaml`, `edges/*.yaml`; the loader's own module files |
| `foreign` | `brain.crossstore.foreign_nodes` (the other stores' nodes a store's edges name) | the store's files and every other registered store's `nodes/*.yaml`, as the store's checkout sees them (a linked worktree's own, `brain.projects.seen_from`); the registry's list of stores in its key |
| `holders` | `brain.crossstore.engine_args` (which stores hold those nodes: research_graph's `--foreign-store` options) | the same as `foreign` |
| `nodes` | `brain.resume.read_store` (the store's nodes and edges as its files write them, no schema applied: `brain queue`, `brain next`, `brain usage --by`) | the same as `store`; the resume and graph modules |
| `records` | `brain.records.load`, one per kind (`ddr`, `sr`, `ar`) | `records/ddr/*.yaml`, `records/sr/*/*.yaml`, `records/ar/*.jsonl`; the records and schema modules |

- **Valid while unchanged.** A snapshot is read only when its sources' **stamp** is the one it was made from: every
  matching name of each folder with its size and modification time (one `os.scandir` per folder, no file opened),
  and the absence of what is not there. A file edited, added, removed or renamed, a folder created or removed, a
  branch switched (git rewrites the files it changes) all change the stamp: the result is built again and its
  snapshot rewritten. The key holds the snapshot's kind, the store's path, a digest of what else went in (the ids
  of the other stores' nodes given to the loader, the registry's stores), the layout version and the Python,
  research-graph and networkx versions (and brain's, for the records); a module file of the builder is stamped, so
  an engine edited in place rebuilds. A store's snapshot keeps another store's node by its id alone: its type,
  title, status and store are put back from the loader's `foreign` on each read, so no other store's text is
  written with it.
- **The engine's version.** `nodes` keeps it inside the snapshot: another version's is a miss, written over, and a
  store sealed after an upgrade finds the file to remove. `records` and `store` keep versions in the key that names
  the file: what an earlier engine wrote is not found again, and leaves with the sweep.
- **A file that could not be read** (a lock of a moment on Windows): `holders` and `foreign` give the answer without it,
  as before, and do not keep it, since a lock changes neither the size nor the time.
- **Racy writes.** A snapshot is written only when every source is older than 2 s: a later write to a source then
  always moves its time, even on a coarse clock. A result read from younger files is built and used, not written;
  one whose sources changed while it was built is not written either.
- **Data, never code.** A snapshot is one pickle (a temporary file, then a rename) read back by the YAML cache's
  restricted unpickler: builtin containers and scalars and datetime's types, any other class refused. A graph is
  kept as its plain maps (nodes, successors, predecessors, graph attributes) and rebuilt by networkx's own setters;
  paths are kept as text. A result that would not read back is never written; a snapshot that cannot be read or
  written is a miss, never an error.
- **The class rule** (the owner's answer of 2026-12-15: the index may hold confidential stores in the sealed cache,
  as `brain graphs search` does). A result is written only when every source file is of class **confidential or
  below** (`brain.yamlcache.gates`: the YAML cache's gate with `INDEX_CEILING`), and only while the index's folder
  is itself of class sealed or stricter (its declared machine store; undeclared, the engine stores' floor, sealed);
  a folder declared looser brings the ceiling back to private. A sealed, resident, secret, tenant or unknown class
  never goes there, nor anything when the classes cannot be read (fail closed): the result stays in the process and
  the snapshot it may have left is removed. The YAML cache keeps its ceiling, private: a confidential file's parse
  never goes to `cache/yaml`, only the built result to `cache/index`. Every source file is classed when a snapshot
  is written; the snapshot keeps the gate's fingerprint (a digest of the declared classes, the machine paths, the
  floors, the ceiling, the version of the rules that read them (`brain.yamlcache.RULES`) and each source folder resolved
  with its repo), and a read of the same files under the same
  fingerprint takes that verdict instead of classing each file again; any change of the classes classes them anew,
  and a refusal removes the snapshot. When the DDRs' snapshot is refused, `brain
  item show` reads their bytes and parses only the ones that hold the item's id (`brain.records.ddrs_holding`: a
  DDR names an id only where its file holds it). A `foreign` snapshot reads every registered store: one store
  floored past confidential keeps it in memory.
- **Bounded and disposable.** The folder is swept as the YAML cache's (30 days, 256 MiB); deleting it costs one
  build; `RESEARCH_GRAPH_YAML_CACHE=0` turns both off.

The queries `brain item show` runs on the graph walk from the item instead of the whole graph: what it relies on and
what relies on it (`LayeredGraph._relied_on`, `_relying_on`, networkx's descendants and ancestors of the reliance
graph without building it), and the nodes that name it are tokenised only when their texts hold its id.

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
- **The read commands**: see « Measured (2026-12-15) » below.

## Measured (2026-12-15): the read index

One Windows machine (16 cores, Python 3.12, loaded by other sessions throughout), the bench with `--runs 5 --home`
(the real BRAIN_HOME, so the owner's classes) on the owner's records split one file per item (about 3,300 store
files, 861 confidential DDRs), base (0.11.0's main) and branch back to back, the second of two rounds, p50 / p95 in ms:

| Case | Before | After | Budget |
|---|---|---|---|
| `version` | 208 / 218 | 173 / 174 | 300: met |
| `item-show` | 10,676 / 22,178 | 843 / 883 | 300: over |
| `items` | 7,541 / 7,581 | 791 / 805 | 300: over |
| `next` | 11,821 / 12,226 | 3,455 / 3,521 | 300: over |
| `queue` | 20,161 / 20,756 | 7,391 / 8,019 | 300: over |

The base's figures on the split store are mostly the YAML cache's class check (every parent of each of 3,300 files),
now made per folder. What still breaks the budget:

- **A process's start** (`item show`, `items`): about 700 ms of imports on this machine under load (networkx alone
  about 240 ms: every graph read builds a networkx graph, a snapshot's too), the registry read (about 150 ms), the
  command's ledger line (about 140 ms, an append the antivirus scans). The index itself reads in tens of ms. Its route:
  the resident `brain serve` for the command line (a process kept running: the owner's call), or a graph read without
  networkx.
- **`queue`**: the desktop app's session files, parsed whole (about 2.7 s: 592 files, 214 MB, for four keys at their
  head), the spec questions through `research_graph pending` (about 1 s), the transcripts' listing (about 1 s).
- **`next`**: the lots module's imports (about 0.5 s), the merged-PR overlay's git runs (about 0.6 s, now side by side
  across repos), `waves.load` read twice.

## Measured (2026-12-23): what a guard asks of the machine

A guard is a new process for each call, so it derives everything again: on a loaded machine the commit and push guards
ran out of their 27 s (`wi-brain-guard-push-deadline-under-load`). In December's ledger, 23 of 393 did. What cost was
not Python but the processes it started: 131 git runs for one commit, 56 of them about one folder that is not on the
machine. Two changes:

- the checkout of a folder and its main one come from the file system (`brain.paths.git_place`) for a plain checkout
  and a linked worktree; git answers for any other shape, with one of its variables set, or for another account's
  folder;
- the archive guard parses only the records of a transcript that may count (`brain.asks._counts`). It reads the end of
  the file first, and the whole of it when no tail settles the answer: nothing in the last 64 MB sets or clears a
  question, or the last one there closes a turn that a program started.

Cold processes, main and the change in turn, on 22 cores. « Loaded »: 89 % of CPU, beside a suite of 4 workers and
other work; « quieter »: 80 to 83 %, no suite. An idle measure is still to be taken.

| Guard | Load | Before | After | Git runs |
|---|---|---|---|---|
| a commit in a public repo | quieter | 12.2 s | 5.1 s | 131, then 14 |
| the push of a new branch | quieter | 6.4, 7.8 s | 2.7, 2.9 s | 122, then 32 |
| a push refused at once | loaded | 12.3, 14.5, 22.4 s | 1.5, 2.8, 3.5 s | 37, then 3 |
| an archive's question, a transcript of 433 MB | loaded | 12.6, 14.2 s | 0.2, 0.3 s; 2.5, 2.9 s read whole | |

The private ids a public repo refuses are read from the stores' files at each commit (2.6 to 3.6 s of a commit for
1,970 node files), not kept between processes: a session could write such a cache, and nothing after the commit guard
would catch what a forged one hides. What else is left of a commit is gitleaks (1 s, 11 to 16 s loaded) and the guard's
own git runs. The archive guard still read every session file of the desktop app (3.6 s for 234 files, loaded).

Since then (`wi-brain-session-index-connector-configs`) the index of those files no longer parses their connectors'
settings, 94 % of their bytes (`brain.sessions.read_app`): it parses what comes before and after them, and the whole
file when it cannot tell for sure. The file of the session to archive is still parsed whole. On an invented file of
330 KB in the app's layout (one line), on Linux: 2.1 ms, then 0.8 to 1.4 ms; 2.6 ms when no key it reads follows the
settings. Not measured yet on real files. `brain.governor`, `brain.tidy` and `brain.lotcheck` read these files by
themselves and still parse them whole.

## Measured (2026-12-25): what `brain queue` opens

On a loaded Windows machine a queue took 100 to 187 s, and 26 to 66 s of it was CPU: the rest was waiting for files to
open. A profile put 54 to 122 s in `open()` alone, against 5 s in the reads (an open took 4 to 30 ms, by the load).
It opened about 14,000 files at each run:

- **the store**, one file per item (4,269 of them), each through its YAML cache entry. The YAML cache was at its bound
  (256 MiB, 79,000 entries: every checkout of a store has its own), so part of the entries were gone at each run,
  parsed and written again. `research_graph pending` then read the whole store a second time to name the other stores
  its edges reach. Both are snapshots of the read index now (`nodes`, `holders`);
- **the transcripts** of the last 7 days (about 3,050, 4.8 GB with the subagents'), read whole to look for a denied
  call: 77 of them held a denial's marker. `<BRAIN_HOME>/cache/denials.json` keeps the size and time of the others,
  which are not opened again until one of the two changes;
- **the desktop app's session files** (353, 206 MB), parsed whole for two keys: `brain.sessions.app_index`, whose cache
  the queue read already for its questions, answers for both.

Fresh processes, main and the change in turn, each the second run of its engine, on 22 cores (96 % of CPU when first
read; the load moved between runs and is most of the spread: at its quietest `usage` gains nothing, and a
later queue run, more loaded, took 16 s). The outputs were compared byte for byte: the same, but
for the guard refusals counted between two runs.

| Command | Before | After | Files opened |
|---|---|---|---|
| `brain queue --json` | 112, 90, 23 s | 8.3, 6.1, 8.6 s | 9,300 to 17,400, then 1,450 |
| `brain usage --by day --json` | 142, 20, 97 s | 18.7, 19.4, 18.6 s | 6,200 to 14,800, then 1,820 |

What is left:

- **A store that changed is read whole again**: one item edited, or a pull, and the next run builds every snapshot of
  that store (36 to 164 s here, as before the change). Its route: a snapshot that parses again only the files that
  changed.
- **The YAML cache at its bound** still costs every command that reads a store by its files; an entry carries its
  engine's version but not its name, so two versions on one machine rewrite each other's.
- **A queue on unchanged files** (6 to 9 s): the imports (about 3 s, networkx 0.9 s), the listing and stat of 23,000
  transcripts (about 2.5 s), the transcripts that hold a marker (1.5 s), about 30 git runs that place folders outside
  any registered project (1 s).
- **`brain usage`** resolves the path of each transcript, twice (`paths.relative_transcript`), and scans the changed
  ones whole.

`tests/test_queue_work.py` holds it: the same document as a queue that keeps nothing between two runs, and a second run
that opens no file of the store and only the transcripts that hold a denial. It counts files, never time.

## Measured (2026-12-26): what the guard does before it judges

A guard judged by Python paid the same start whatever the call: about 390 patterns compiled, and modules no check of
that call reads. Two checks then did far more than their question asked:

- **an outbound call** (a message, a `curl`, a web fetch) and a commit to a public repo parsed every nodes file of the
  private graph again (about 2,500) to know whether the text names one of its ids. `cache/private-ids.json` keeps the
  hashes per file, and only a text that may hold one is judged by the whole index;
- **a commit** asked `git rev-parse` the same questions several times: the answers are kept for the one call judged.

One call per fresh process, the version before and this one in turn, on a 4-core Linux container (its `git` goes
through a wrapper, which makes the last three rows slower than a plain machine). Medians:

| Call | Before | After |
|---|---|---|
| `rm` of a file | 268 ms | 193 ms |
| a file edit | 189 ms | 122 ms |
| a test command | 205 ms | 140 ms |
| a message sent | 1,640 ms | 191 ms |
| `curl` | 1,686 ms | 263 ms |
| a web fetch | 1,714 ms | 188 ms |
| `git push` | 830 ms | 653 ms |
| a commit | 1,533 ms | 1,344 ms |
| a commit to a public repo | 3,089 ms | 1,439 ms |

The decisions were compared on 23,338 calls built from the commands of the guards' own tests, before and after: the
same answer and the same text for each. What is left above the budget of a hook is Python's own start, the standard
library's `dataclasses` (10 to 20 ms) and, for a commit, one `git` process per question.

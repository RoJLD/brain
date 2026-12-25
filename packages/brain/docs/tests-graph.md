# Tests in the graph and coverage

`brain sync` derives, at zero token, a Test node for each test module and folder of a repo whose store has the `Test`
type, and the `tested_by` edges from the store's nodes to them (`brain.links`, written into
`nodes/_generated_links.yaml` and `edges/_generated_links.yaml`). `brain coverage` measures a repo's line coverage
under its tests and keeps a summary in the store, which the links, `brain audit` and `FEATURES.md` read
(`brain.testcov`).

## Which tests a node is tested by

A node stands for code through a Hook's scripts and through the CodeRefs it is `implemented_by`
(`code:<repo>:<path>[::<symbol>]`). Its tests are, for each file of that code:

1. **brain audit's evidence**, the strongest kind found for the file: a test named after it (`test_<stem>.py`),
   one that imports it, one that imports a name its package re-exports, one that runs it (`-m`, a subprocess, a
   path in its text), a test reaching it through what it imports and naming it. A script's tests are those named
   after it or that run it (a process, `runpy`, a module loaded from its path with `spec_from_file_location`; a
   `.js`, `.mjs` or `.cjs` path counts as a `.py` or a `.ps1` one). This is the evidence `test.module` and
   `test.script` measure, so the graph never calls a unit tested that the audit calls untested. A file a CodeRef
   names that is no unit of the audit (a script under `docs/`, a saved workflow's JavaScript, a `.py` outside
   `scripts/` and `hooks/` that no package root holds) takes a script's tests the same way: the node is `tested_by`
   them, and the file stays out of `test.script`.
2. **The test's own imports**: every Python test that imports the module itself (`import p.mod`, `from p import mod`,
   `from p.mod import name`) or runs it (`-m p.mod`, `"-m", "p.mod"` in an argument list, `run_module("p.mod")`), even
   when a test named after the module exists. Only the test's own statements count, not what they import in turn (a
   test of the audit that runs the inventory through the audit is the audit's test, not the inventory's), and not a
   dotted name a string, a fixture or a comment holds.

A CodeRef of a symbol (`path::name`) narrows its file's tests to those about that symbol:

- with no coverage summary, the tests whose text names it, as a word in any case, or names each of its words, a
  `cmd_` prefix (a subcommand's handler) left out: `main(["record", "ddr"])` names `cmd_record_ddr`, a guard test
  that checks a `production` path names `check_production`;
- with a coverage summary of the repo in the store that measured the symbol: the tests its test contexts saw run a
  line of the symbol's body (a method of it, for a class), those that name the symbol outright, and those the
  summary never saw (a test added or renamed since), by the names rule above.

A summary narrows only what it knows. A symbol it did not measure (added or renamed since; the summary lists every
function of each file it measured), a summary with no test context and an older summary format all keep the names
rule: a stale summary never strips a test.

A whole file keeps every test found for it: execution alone never adds a test to a whole file, since a module that
every command runs (the parser, the config) would then be tested by every test.

The node and edge ids do not change: `test:<repo>:<path>` for a module or a folder, one `tested_by` edge per node and
test module. `brain impact` and the risk register read them.

## Coverage: `brain coverage`

```bash
brain coverage --repo brain --run -n 8 --write    # run the repo's suites under pytest-cov, keep the summary
brain coverage --repo brain --from coverage.data --cwd packages/brain --write    # the CI's data file
brain coverage --repo brain --from-ci --cwd packages/brain --write   # the CI's data file of HEAD's green run
brain coverage --repo brain --run --json          # the summary on stdout, nothing written
```

`--run` groups the repo's Python test modules by the folder of their nearest pytest configuration (a `pyproject.toml`
with `[tool.pytest.ini_options]`, a `pytest.ini`, a `tox.ini` or `setup.cfg` with a pytest section; the repo's root
when none) and runs `python -m pytest <folders> --cov=<package roots> --cov-context=test` there, the package roots
first on `PYTHONPATH`, so the code that runs is the checkout's, whatever the Python has installed. That Python
(`--python`, default the brain's own) needs pytest-cov (and pytest-xdist for `-n`) and the repo's test dependencies.
A test that fails still counts for what it ran; brain coverage says so.
The repo's own `fail_under` is turned off for the run and the report: this measure never fails on the threshold.
`--from` reads a coverage data file (`.coverage`, made with `--cov-context=test`), `--cwd` being the folder pytest
ran in; it is read against the checkout that holds `--cwd`, a worktree of the repo included (one nested in the main
checkout too, under `.claude/worktrees/`), so the paths are that checkout's own, never dropped as outside the
registered one nor prefixed with the worktree's folder. A relative `--cwd`, and the default, are read from the top of
the current folder's checkout of the repo (else the registered root), for `--from` and `--from-ci` alike. A file from
another machine (the CI) needs coverage's `relative_files = true` so that its paths are this checkout's. It is read
against that checkout, whose HEAD is the commit recorded, so read it in a checkout at the commit it measured. A data
file none of whose files is under that checkout (another clone, a wrong `--cwd`) is refused and says so; one in which
no context names a test is refused; branch data (`branch = true`) is read from its arcs. `--run`, `--from` and
`--from-ci` exclude one another.

The statements of each file come from `coverage json`; which test ran which line comes from the data file's own
SQLite tables, read by the brain without the coverage package (the JSON report with its contexts is gigabytes for
this engine's suite). The summary, `<store>/coverage/<repo>.json` (version 2), holds the commit measured (and whether
the tree was dirty), the day, the totals, every test module a context named (`test_modules`), and per file its
statements, covered lines and percent, every function it had (`functions`), and, for each test module that ran a
line of one of its functions' bodies, those functions (`f`, `Class.method`). A nested function counts for the one that
holds it, and a function under a module-level `if`, `try` or `with` counts. The def and decorator lines, and a module
or class body, run at import and count for no test, so the summary does not depend on which test imported a module
first, nor on `-n`. Its keys are sorted: a run that changes nothing writes the same file. Commit it with the store,
like any record: brain sync, FEATURES.md and brain audit read it from there (the checkout's tracked and untracked,
not ignored, files), the same on every machine.

## In the CI

The engine's CI measures the coverage in the run that tests it: the `brain` job on Windows, Python 3.12, runs the
suite from `packages/brain` (`pytest tests -n auto -m "not docker"`) with `--cov=src --cov-context=test`, and
`relative_files = true` (packages/brain/pyproject.toml) names the files relative to that folder. The data file is the
run's artifact `coverage-data` (14 days). To keep it in the store, from a checkout of the engine at the run's commit:

```bash
gh run download <run id> -R RoJLD/brain -n coverage-data -D packages/brain
brain coverage --repo brain --from packages/brain/coverage.data --cwd packages/brain --write
```

**After each merge** the map is refreshed, so that `brain test --changed` reads evidence of today's main: in a
checkout at the merged commit (a worktree at `origin/main`, clean), once the CI of the push to main is green,
`brain coverage --repo brain --from-ci --cwd packages/brain --write` finds that commit's successful run (`gh run list
--commit <HEAD> --workflow ci.yml --event push --branch <default branch>`, `-R` the `origin` remote's GitHub repo;
only a push run of the default branch: a `pull_request` run measured `refs/pull/N/merge`, another tree than HEAD's),
downloads its `coverage-data` artifact to a temporary folder and reads it there. One checkout does it all, the one
that holds `--cwd`: its HEAD picks the run, it must be clean (no modified tracked file), and the data is read against
it. It says when the run is still in progress, and when it failed (re-run it, or download its artifact by hand and
use `--from`). The summary then enters the store by a PR, like any record.

The CI only measures; it never fails on a threshold, and the summary enters the store by the owner's PR, like any
record.

## Targeted tests: `brain test --changed`

```bash
brain test --changed --list               # what the change touches, by the coverage map: printed, nothing run
brain test --changed                      # those test modules run (shadow mode)
brain test --changed origin/main -n 4 -- -x -q    # from merge-base(HEAD, origin/main); -n and pytest's own args
brain test --changed --inert 'packages/brain/changes/*.md'    # paths no test reads, left out
brain test --changed --strict             # a widened answer runs the whole suite
brain test --changed --verdict --deadline 300    # the log to a file, a blocking run, three lines out
```

A session calls it instead of picking the tests by hand. The change runs from merge-base(HEAD, BASE or the default
branch, the scout's base) to the working tree, untracked files included, and also from the commit the coverage map
(`<store>/coverage/<repo>.json`, or `--map FILE`) measured: what changed since the evidence was taken is run again.
Each changed path selects:

- a test module of the suite: itself; a `conftest.py`: every test module under its folder;
- a Python module the map measured: the test modules that ran one of its functions or import it, and the same for
  every module that imports it, transitively (a call made at import time runs in no test's context, so the map alone
  would miss it); a `conftest.py` that imports one of those modules selects its folder (a fixture's lines count for
  the one test that set it up);
- a Python file the map never measured (a new module, a script, a test helper), one outside the package roots, or a
  deleted one: the test modules that import or name it, and the answer **widens**: a module loaded by name, a
  fixture read by path, are invisible to the map;
- any other file (docs, data, configuration, a shell or PowerShell test pytest does not collect): the test modules
  whose text names it, and the answer widens: coverage sees no file a test reads. `--inert GLOB` (repeatable)
  declares the paths no test reads.

The answer also widens with no map, a map measured on a dirty tree, one whose commit this checkout lacks or that
shares no history with HEAD (a map of a newer main is fine: the diff from its commit covers both sides), or package
roots that cannot be read. When the change touches a Python file, three kinds of test modules are selected
whatever the map says: those it never saw (new ones, and those that only start processes), those that start a Python
process (`sys.executable`, `-m brain`): a child's lines carry no test context, and those that read the package's
sources as text (a glob whose pattern ends in `.py`, `.sh` or `.ps1`, `os.walk`, `os.scandir`, `os.listdir`,
`Path.walk()`, or a `# brain: scans-sources` line for one the pattern misses: the rule for a new scanner): a contract test that checks every module (a store declared, a variable read) runs none of them, and
a new module is its very subject. Static evidence (an import, a name in
a test's text) only ever adds a test; nothing is dropped on it alone.

**Shadow mode** (the default, report-only): the selection runs; a widened answer is printed with its reasons and left
to the CI's whole suite, which stays the merge gate. Each run appends a line to
`<BRAIN_HOME>/ledger/targeted-tests.jsonl` (the head, the base, the map's commit, the selection, whether it widened,
pytest's exit), so that a later comparison with the CI's failures measures what the selection would have missed
before it gates anything. `--strict` applies the fail-safe here: a widened answer runs the whole suite. `--list`
prints only, `--json` gives the selection (and the run) as JSON on stdout, pytest's report then going to stderr. The
exit code is pytest's (5, nothing collected, counts as 0).

**The verdict mode** (`--verdict`), for a session: a long run is neither left in the background nor polled. The
selection and pytest's whole output go to a log file (`<temp>/brain-test/<repo>-<head>-<UTC stamp>/pytest.log`, the
newest 20 runs kept, or `--log FILE`); the run blocks until it ends or its deadline (`--deadline S`, 540 seconds by
default: under the ten minutes a shell tool waits), when its process tree (its xdist workers too) is stopped and the
exit code is 124. Three lines come out, and nothing else:

```text
test: FAILED 1 failed, 41 passed (3 test module(s)); log: <temp>/brain-test/brain-4b8063f0-20261117T210000/pytest.log
failed: tests/test_gate.py::test_skip_and_fail_fast
next: python -m pytest tests/test_gate.py::test_skip_and_fail_fast (in packages/brain), fix, then brain test --changed --verdict
```

PASSED, FAILED or TIMEOUT with pytest's counts, the failed and erroring tests' ids (pytest's short summary), and the
next command: the failed tests to run again, a later deadline, or `brain gate` after a pass (a rerun repeats the
run's own flags: its repo, map, scope, interpreter, workers and pytest arguments). An interrupt (Ctrl+C, a kill of
brain) stops pytest's tree too: it never outlives the command. `--json` adds the log, the counts, the ids and the
three lines to the selection's JSON.

The selection is only as fresh as the map: refresh it from the CI's `coverage-data` artifact of a recent `main` run
(above, « In the CI »); a map far behind main still answers, but its diff is wide and so is the selection.

### The machine's test-worker pool (`brain test --slots`)

Many sessions running suites on one machine slow each other down: 432 ms a test with three sessions or fewer, 779 ms
with thirteen or more, and on 2026-11-24 seven suites at `-n 12` on sixteen logical processors made process creation
fail (0xC0000142) while the memory guard read the machine as fine (wi-brain-test-semaphore, spec-brain-parallel-lots
G7). The suites now take their workers from one pool for the machine (`brain.testpool`), counted in workers, not in
suites:

```bash
brain test --slots                 # the pool and who holds each slot: session, pid, start, workers, what
brain test --changed -n 8          # takes 8 workers before pytest starts; waits or shrinks when the pool is full
brain test --changed --slot-wait 600    # wait 10 minutes at most for the workers, then exit 124
```

- **The pool**: config.json `usage.guard.test_workers` workers (absent or `null`: the machine's logical processors;
  `0`: no pool, nothing taken nor waited for).
- **A run** asks for its `-n`: `-n N` is N workers, `-n auto` the logical processors (xdist may start fewer: counted
  high), no `-n` one; a `-n` among pytest's own arguments (`-- -n 8`, `-n8`, `--numprocesses 8`) counts the same, the
  last one winning as in pytest. A `-n` in a repo's pytest `addopts` is not read: such a run counts one. It holds them while pytest runs, as a file under `<BRAIN_HOME>/locks/tests/` that names its pid,
  its agent session (`CLAUDE_CODE_SESSION_ID`), its workers and when it started, removed when the run ends.
- **Full**: when fewer workers are free than asked, the run starts with what is free once that is half of what it
  asked or more (its `-n` lowered to it, said on stderr: `(asked 8: -n 6)`); otherwise it waits, says who holds each
  slot, and tries again every 2 seconds, saying the holders again when they change and every minute. `--slot-wait S`
  ends the wait (1800 seconds by default, half of `brain gate`'s and `brain ship`'s test step), exit 124 with the
  holders named. With `--verdict` the wait counts in the deadline: a run that waited 100 s of its 540 gets 440 for
  pytest, and a wait that reaches the deadline is a TIMEOUT that says it waited for a test slot. The wait the verdict
  says is the rounds that found no slot free, not the claim that took one (its lock and files, which a loaded Windows
  machine may take a second over); the deadline counts both.
- **Stale**: a holder whose pid is gone (a run killed before it could give its workers back), or is now another
  process, is reclaimed by the next taker or by `brain test --slots`; so is one its run marked `released` when Windows
  would not let it delete the file.
- **No queue**: takers poll; a large ask (at least half of `-n 12` free) can lose to small ones until its wait ends.
- **Who takes**: `brain test`; `brain gate` and `brain ship` through it (their tests step runs `brain test`), and
  `brain ship`'s full suite every N takes its own (half the logical processors, 8 at most). A pytest
  started by hand takes nothing.
- **Fails open**: a pool that cannot be used (BRAIN_HOME on a network share, a folder that cannot be written) runs the
  tests without a slot, said once.

`brain wave plan` sizes its rounds by the same pool (`usage.guard.test_workers` over the workers a lot uses).

## What the audit measures

- `test.links` (P2, never in the scout): a test module no graph node is `tested_by`. A test that checks data no
  module stands for (the CI's workflow files, the licence, the suite's own configuration) cannot get one: the
  repo's `waive` globs in `projects.yaml` (`{glob: reason}`, the reason 15 characters or more) take it, as they take
  a doc of `doc.links` (a template a new brain copies) and a module or a script; the report lists it as waived. A
  test that runs a file by its path (a trial's script, a workflow's JavaScript) needs no waiver: a CodeRef of that
  file, `implemented_by` from its item or feature, links it. A JavaScript or TypeScript file of a test folder that is
  not named as a test (`*.test.js`, `*.spec.ts`) and declares no case (`it(` or `test(`) is a helper the tests run (a
  harness, a fixture module), not a test module: no Test node, and no `test.links`.
- `waive.stale` (P2, never in the scout; ruleset 13): a glob of a repo's `waive` that matches no file of its tree (the
  file renamed or removed since). It waives nothing, keeps a reason no unit carries, and would hide the next file that
  takes its name: remove it from `projects.yaml`, or fix the glob to the files it means. The finding's unit is the
  glob; a glob that matches a file is never stale, whether or not that file has a finding to waive. The trend leaves
  it out of its past weeks: today's globs against a past week's tree would count a file added since as stale then,
  and its fix as a fall of the debt.
- `screen.drawing` (info, on a touched sheet; ruleset 16; `brain.drawings`): a repo that describes its screens as files
  (`screens/<screen>.screen.json`, a trial format, `v` 0) says in each sheet's `drawing` which picture the owner
  validated (`views`, each an `image` of the repo and its `sha256`), what the screen has not taken from it (`gaps`,
  `[]` when nothing) and the comparison (`compared`: `on`, `by`, `verdict` `proposed` or `accepted`, and per view the
  `drawing`'s hash, the screen's `image` and `sha256`; `drawn`, `{path: sha256}`, the files that draw the screen as they
  were then, hashed with LF line ends), or `{none: why}`. The check says what is missing: no drawing named, a picture
  absent or not the one hashed, no list of gaps, no comparison, one a session proposed and nobody accepted, one the
  drawing or the files that draw the screen have outlived. A screen not built (`written`, `missing`) is asked for its
  pictures alone, one being redone (`redo`) for its gaps too. It is a signal: never counted as debt, never refused. It
  does not judge the pictures, and the scout says it on a touched sheet alone: the full audit reads them all. A picture
  kept in Git LFS is judged by the hash its pointer names, its content not fetched. A picture or a drawn file over
  32 MiB, and a sheet over 1,048,576 characters or nested too deep, are said and not judged.
- `feature.tests` (P2, never in the scout): a `have` or `partial` feature with code in the repo (a module or a
  script its CodeRefs name, whichever repo owns the feature; a data file is no code a test imports) that no test
  module of the repo is `tested_by`, by the links derived now.
- `test.coverage` (P2, never in the scout): a Python module of the repo its tests run under 50 % of
  (`audit.COVERAGE_FLOOR`), by the store's summary; a module the summary does not know (added since) is not counted,
  and without a summary the check is listed as not measured. The trend reads today's summary for every past week,
  as it reads today's code layers: the week a summary is first committed is no rise of the debt.
- `FEATURES.md`: each feature's Tests cell gives the percent of its files' statements the tests run (its whole-file
  CodeRefs, by the summary of each one's repo; a symbol's file figure would say nothing of the symbol), then its
  `tested_by` tests.

# The review before the report

A session that opens a PR carrying code, a procedure, a hook, the installer, a schema or the engine's docs reviews it
itself, before it reports and before the PR merges (the owner's decisions RETRO-1, RETRO-2 and RETRO-9 of 2026-11-03,
`wi-brain-review-step`). A data PR of a brain (its graph, journal, decisions) gets the scripts only: `brain check` and
`brain audit --diff`.

## 1. The packet, at zero token

```bash
brain review prep 123            # a PR (gh), or BASE..HEAD; default origin/main..HEAD
brain review prep --item ID      # the item's « Invariants and failure modes to test » join the packet
```

It writes `<BRAIN_HOME>/reviews/<head>/` (or `--out DIR`):

| File | What it holds |
|---|---|
| `diff.patch` | the PR's diff against its merge base |
| `files/` | each touched file as it is at the head (a deleted, binary or very large one is listed, not copied) |
| `scout.txt` | `brain audit --diff BASE..HEAD`'s output (`--no-scout` leaves it out) |
| `packet.json` | the base, the head, the files and the lenses |
| `README.md` | the lenses, the invariants and failure modes to test, and these steps |

The lenses are chosen from what the diff touches: **correctness** and **scope** always; **security** for a guard, a
hook, a secret or public path, the permissions; **compatibility** for a schema, a format, the state files, the registry
or a template; **install and upgrade** for the installer, `brain update` or the release; **procedure** for a procedure
or the rules (its packet's notes name the texts a touched one restates, docs/overlap.md); **tests** for the tests; **docs** for Markdown, the docs and the changelog fragments. A repo of a project
that declares `standards:` (projects.yaml) also gets a **standards** lens: one question per applicable `review-lens`
standard, does the change keep it (`brain standards lenses`, docs/standards.md).

The **scope** lens (`wi-brain-review-scope-lens`, the owner's TR-3 of 2026-11-11) asks what the item does not need:
a changed line beyond it, a refactor or a rename on the way, a flag or an option nobody asked for. Such a change leaves
the PR as a follow-up item (`brain item add`), unless the item cannot be done without it, which the finding's answer
says.

The README's « Invariants and failure modes to test » is the section `brain brief` writes for the item's session
(`wi-brain-brief-failure-modes`, `brain.failuremodes`): the author's tests and the review read one list. Without
`--item` it comes from the diff alone: its files' paths (a test or a doc is not the module it names) and the tests it
removes for good (a `def test...` removed and not added back under its name). With `--item ID` (the item of the
repo's registered project), the item's predicted surface, title, props and own `props.invariants` join it. The
public engine's line is there when the reviewed repo is in config.json `public.repos`, with or without `--item`.
`--json` carries the section as `failure_modes`, and the item as `item`. Each lens checks that the PR's tests hold
the lines that concern it; a line no test holds is a finding.

## 2. The agents, then the skeptics

1. One agent per lens, in parallel (the Agent tool or a workflow), each given the packet and asked for findings with
   a file, a line and a concrete failure scenario. Three or four lenses are enough; more is waste (RETRO-9).
2. Deduplicate: the same defect at the same place, from two lenses, is one finding.
3. Two skeptics per distinct finding, each asked to refute it. A finding both refute is dropped; one either upholds is
   kept.
   **The evidence rule** (TR-3): a negative claim, from a lens or a skeptic, such as « nothing calls it », « it is
   untested », « no other reader » or « never reached », stands only with the query that shows it (the grep, the
   `brain impact` or code-index call, the test run) and that query's coverage: what it searched and what it could not
   see (dynamic dispatch, another repo, a generated file). A clean result of a narrow query is no proof of absence; a
   negative claim without its query is unproven, and neither keeps nor refutes a finding on its own word.
4. Each kept finding is fixed with a test that fails before the fix, or contested with evidence in a PR comment. A
   scope finding is fixed by taking the change out of the PR into a follow-up item. A low one may be filed instead
   (« A low finding becomes a task », below).

**Copies and mutants** (`wi-brain-review-scratch-swept`). Whatever a review copies, breaks or runs on the side goes
under one folder, `~/.cache/brain-tmp/review-<pr>/<owner>-<repo>/` (`$XDG_CACHE_HOME/brain-tmp` when set), never in the
session's scratchpad: that one lies in `/tmp`, often a tmpfs in RAM, and a live session's folder is never swept.

```bash
R=~/.cache/brain-tmp/review-123/acme-eng
mkdir -p $R/head $R/tmp
cp -r src tests pyproject.toml $R/head/                  # a plain copy of what you need: break it as you like
git worktree add --detach $R/tree HEAD                   # when the tests need git: leave it clean
cd $R/head && TMPDIR=$R/tmp python -m pytest tests/...   # TMPDIR on that command alone, never exported
```

`brain review stamp --pr 123` sweeps it once the review is recorded, with no idle rule: a second round makes its
copies again. A git worktree in it goes by git, when it is one of the repository stamped, clean, detached on the stamped
head or on a commit a branch holds, and holds nothing git ignores that a command does not rebuild. The whole folder stays, and the stamp says why,
while a process works in it or has it as its `TMPDIR`, the stamp's own shell included (leave it first), while no process
table can be read (Windows, macOS), or when it holds such a worktree that must stay, a clone with work of its own, a
`.env`, a key, a database, or the stamp's own note (keep that one in the packet's folder). What lies in `review-<pr>/`
beside it (another repo's review) is left and named. A repo that tracks a file of such a name (a fixture's `app.db`, a
test key) keeps its plain copies too: remove those by hand, or use the worktree. Two reviews of one PR on one machine share the folder: the first
stamp sweeps both's copies. A review never stamped leaves its folder to `brain tidy`, as any lot's copy (48 h without a
write). A review's worktree made elsewhere, detached on the PR's head, goes with `brain tidy --apply` once the PR is
merged or closed (README.md, « The temp folders »).

## 3. The stamp

```bash
brain review stamp HEAD --note <packet>/review.md --pr 123 --item ID   # the counts from the note's lines
brain review stamp <head> --findings N --fixed M --contested K --note review.md --pr 123 --item ID
brain review check <head>        # exit 0 once that head is reviewed
```

With `--note` and no `--findings`/`--fixed`, the counts are the note's finding lines' (below): the findings are its
confirmed lines (a `refuted` one is recorded as `refuted`, never a finding, never open), `fixed` and `contested` its
lines of that outcome, and a line without an outcome (or `open`) stays open; a note with no finding line is refused
(`--findings 0 --fixed 0` says a review found nothing). `--findings` and `--fixed` go together and win over the note.
The stamp is refused, and nothing written, while the worktree holds a change HEAD lacks (a fix not yet committed is
not what the stamp names) when the head stamped is the checkout's HEAD, and, with `--pr` in a repo whose origin is on
GitHub, unless the head is the PR's pushed head as `gh pr view` reads it (gh that cannot say refuses too)
(`wi-brain-review-stamp-from-note`). So the order is: commit the fix, `brain review stamp HEAD --note FILE` (no
`--pr` yet: `brain gate`, before the push, asks the stamp of HEAD), `brain gate`, push, then `brain review stamp HEAD
--note FILE --pr N` on that same head (the stamp file is the head's: it gains the PR) before `brain merge-ready` or
`brain ship`. Keep the note outside the checkout (the packet's folder, the shared notes): an untracked note in the
worktree counts as a change HEAD lacks.

The stamp is keyed by the head's full sha, in `<BRAIN_HOME>/reviews/stamps/`: a push after the review is a new head,
reviewed again. That file is one machine's; with `--pr` in a repo whose origin is on GitHub, the stamp is also posted
on the PR's head as the commit status `brain/review` (`gh api`), so that a merger on another machine reads it
(wi-brain-ship-stamps-across-machines, the multi-seat design's one merger judging every PR). The status says the
counts only, « reviewed: 3 finding(s), 3 fixed, 0 contested, 0 open », with `success` when none left open holds the merge
(« A low finding becomes a task », below) and `failure` otherwise: the note, the lenses and the item stay on the
machine, as a public repo publishes the status.
When gh cannot post it, the command says so and exits 1, the local stamp written. The merge gate reads the status only
when it holds no stamp of its own for the head (« The review » in [merge-driver.md](merge-driver.md)), and trusts the
latest one posted by a login of `config.json` `merge.review_signers` (default: the repo's owner, a user's login: a
repo an organization owns names its signers there, or no status is trusted). Only a user with write access to the
repo can post a commit status, the same right as pushing to it: forging one costs what forging a local stamp costs.
With `merge.review_proof` `signed`, the gate reads a signed line in its place (« The signed review », below).
The status is never a CI check (`brain.mergeready.ci_checks`): the CI's green, its wait and the train's proof leave it
out. A later stamp of the same head that is not posted (no `--pr`, or gh failing) leaves the earlier status as it
was: stamp again with `--pr` so that the status says the latest review. The local stamp's counts are the error
score's record (`wi-brain-review-error-score`), and `brain review check` is the question the merge gate asks of this
machine's stamps (`wi-brain-merge-gate`): it does not read the status, which only the gate does. `--pr` names the PR (with the repo's `owner/name` from its origin
remote, else its folder's name), so that a PR stamped on several heads counts once, by its latest stamp: a head
stamped again after a fix carries the whole review's counts, not what is left of it. A stamp without `--pr` is one
review of one head (the command says so when `--item` comes without it). `--item` names the item it delivers, whose
wave (`brain.waves`, in the repo's registered project) places the stamp, else `--wave X.Y.Z`; `--stream` the lot or
stream it belongs to. The stamp keeps the wave's release as stamped (`wave`), its stable id (`wave_id`) and its project, and
`brain review score`, the cockpit and the wave retro count a stamp in its wave's release now (per project): a label moves when an earlier wave ships as a higher
version (wi-brain-wave-ids-decoupled).

With `--pr N` (or `--body FILE`), `brain review check` also refuses while a pinned decision the change touches is
neither kept nor overridden in the PR body (`docs/pins.md`).

### The signed review (`merge.review_proof`)

`config.json` `merge.review_proof` says what makes the gate of another machine believe a review
(`wi-brain-review-stamp-proof`, `brain.reviewproof`):

- `login`, the default: the commit status `brain/review`, by a login of `merge.review_signers`, as above;
- `signed`, as is any other value, and a `config.json` that cannot be read: a line signed by the machine that recorded the review, on the seat stream ([messages.md](messages.md), « The
  stream »), for this repo and this exact head. The status is still posted, for a person to read; the gate does not
  read it.

Under `signed`, `brain review stamp HEAD --note FILE --pr N` also writes that line and pushes the stream. Without
`--note` the command refuses, and writes nothing. The line holds the counts and the note's sha256, never the note. When
it cannot be signed or sent, the command says why and exits 1: the local stamp stays, and this machine's gate reads it.

The gate fetches the stream and reads the lines that name this repo and this head. Of one machine, a stamp replaces an
earlier one when it stands after it in the file and is dated after it. When the two orders disagree (a clock set back, two
stores of one machine merged), both stand, and the one that leaves the most findings open decides. Then:

- a line dated more than 5 minutes ahead, malformed, or of a later version may leave findings open: the gate blocks and
  names it, until that machine stamps again, dated after it. Or push a new head;
- between two machines, the newest line decides. When they are 5 minutes apart or less, two clocks cannot tell which
  came first: the one that leaves the most findings open decides;
- a line unsigned, or signed by another key than the one `coordination.stream.keys` declares for its branch's machine,
  counts for nothing. The gate says so, and carries no first parent's review past it;
- a head no line names blocks, unless it only merges the base into a head one names
  ([merge-driver.md](merge-driver.md));
- a stream that cannot be read blocks. So does a machine's branch that no longer holds every line this machine has read of
  it: `brain msg push` on that machine puts it back. A branch started again on purpose: forget the earlier reading here with
  `git --git-dir ~/.brain/stream/<key>/repo.git update-ref -d refs/brain-review-seen/<machine>`.

When `BRAIN_CONFIG` names another file than the brain's own `config.json` and the brain's own says `signed`, its word,
its keys, its stream and its `merge.repos.<owner/name>.review_exempt` hold.

The signature says which machine recorded the review, on which head and with which note. It does not say that the note is
true: compare the digest with the note when in doubt (`sha256sum review.md`).

**To turn it on**: every machine that reviews or merges runs an engine that knows the key and has its own key declared
(`brain msg key init`, `brain msg key add`), and the stream syncs. Then a reviewed change of `config.json`. An open pull request
reviewed before on another machine is stamped again there. An engine that does not know the key keeps reading the status.

### The note's finding lines

One line per confirmed finding, so that the score counts them by severity, lens and root cause at zero token:

```markdown
- high correctness A.b fixed: a rotation cut between two writes leaves a plain copy
- medium docs A.e contested: the runbook says the command refuses; it never did (a documented limit)
- low tests C fixed after covered: a test read the owner's git config; a script now refuses it
- low scope refuted: the rename is the item's own
```

The words before the colon, in any order (or as `key=value`): the **severity** (`high`, `medium`, `low`: required);
the **lens** (its first word: `correctness`, `scope`, `security`, `compatibility`, `install`, `procedure`, `tests`,
`docs`, `standards`); the **root-cause family** of the waves retro of 2026-11-03 (`A.a` data from before the change,
`A.b` failure and degraded paths, `A.c` an invariant held in one path only, `A.d` a contract assumed, `A.e` text
against code; `B` shared append points; `C` the environment; `D` the child-coordinator blind spots; `E` unsafe write
defaults; `F` hand-typed facts and coarse controls); the **outcome** (`fixed`, `contested`, `open`, `refuted`: a
refuted line is kept in the note but not counted); **when** it was found (`before` the merge, the default, or
`after`); whether a script now **covers** that family (`covered`, `uncovered`). A finding line is a bullet at the
line's start with the severity and at least one other word; a nested bullet, a lone severity (`- Low: ...`) or a
line with any other word before its colon is prose. `key=value` takes the same values (`lens=install`, `when=after`);
the family's letters may be written in either case (`a.b` is `A.b`). `brain review stamp` says when the note's
confirmed lines and `--findings` differ.

### A low finding becomes a task

An open **high** or **medium** finding holds the merge until it is fixed or contested. An open **low** one does not,
once it is filed (`wi-brain-mergeready-low-follow-up`): add it to the backlog (`brain item add`; one item may hold
several lows of the same review), then leave its line open and start its text with the item's id,
a comma or a colon after it:

```markdown
- low tests open: wi-lab-empty-note, no test reads an empty note
```

`brain review stamp` says how many lows are filed and names each open one that is not; `brain gate`, `brain merge-ready`,
`brain ship`, the night queue and the alert of the green pull requests then go on.
These let no low go, and the stamp says why:

- an open low whose text does not start with an item's id;
- a note whose open lines are not as many as the stamp's open findings;
- a note with a bullet that names a severity before its colon and is not read as a finding (`- high: ...`);
- a `--high` larger than the findings that are not filed lows.

Counts given with `--findings` and `--fixed` win over the note: when they leave nothing open, the review passes, even if a
line of the note says `open` (the stamp says that the two differ).

Nothing checks that the item exists (its own pull request may still be open): name the one you filed.
The `brain/review` status counts such a low among the findings and not among the open ones, « reviewed: 3 finding(s),
2 fixed, 0 contested, 0 open », so that a merger on an older engine reads the same answer; the item's id stays on the
machine. The signed line (« The signed review », above) counts these lows apart, as `filed`, and they hold no merge there
either. The local stamp keeps it `open`, for the rounds and the error score.

### Merged without its review

```bash
brain review-owed add wi-x --pr "lab #12" --why "merged on the owner's word, the guard refused the review agents"
brain review-owed                                                    # the open ones; brain next ends with them
brain review-owed settle wi-x --pr "lab #12" --evidence "review run 7: 3 findings, 0 high, fixed in lab #15"
```

A PR merged before its review round owes one. The session that merges it marks it on the item the PR delivers
(`props.review_owed`), and `brain next` shows it, the item closed or not, until the review run after the merge is
recorded (`props.review_settled`: the PR, the day, the evidence). The mark is in the graph, so every machine reads it.
It is given, never guessed: a stamp is one machine's file (and a status, on GitHub, only with `--pr`), and a
missing one does not say that a PR was not reviewed.
`settle` refuses a PR the item does not owe.

### The rounds and the stop rule

```bash
brain review stamp <head> --findings N --fixed M --high H --pr 123   # each round, on the head it reviewed
brain review rounds 123            # the rounds of PR 123 and whether they converge
brain review rounds 123 --rounds 4 --json
```

Each head stamped with `--pr` is one round of that PR's review, in the order stamped (the stamp's `at`, then its
`seq` for the stamps of one second; a head stamped again moves to the last round), but a stamp whose note is the
round before's same note is a re-stamp of that round on the PR's next head (a catch-up merge, a pushed fix): the
round takes its head and counts and says `re-stamped N time(s)`; a stamp without a note is a round of its own: its
findings, its **high**
findings (`--high`, else the note's confirmed `high` lines, 0 when its finding lines hold no confirmed high; a round
of 0 findings has 0), fixed, contested and open. The stop rule (the owner's,
2026-11-17): over the last three rounds (`--rounds N`), the latest round's high findings are at most half the
first's, else the rounds **do not converge**: the next step is a structural decision put to the owner (a DDR: split
the change, change its design, accept a known limit), not another round. `brain review rounds` says it and exits 0
(it never refuses); fewer rounds than needed, or a round whose high findings were not said, give no verdict. A review
workflow that counts its rounds itself (its `round` and `highs_before`) follows the same rule.

### The error score

```bash
brain review score               # every PR reviewed, the trend per wave, the rule's verdict
brain review score --wave 0.4.1 --json
```

Each PR counts once, by its latest stamp: its confirmed findings (`--findings`), and its finding lines by severity,
lens and root cause, those found after the merge and those a script now covers. Per wave, in release order, the
findings per PR. The owner's rule (2026-11-03): the reviews stay complete, three or four lenses and two skeptics per
finding, until the findings per PR fall over two waves in a row (the last three scored waves, each lower than the
one before, or at zero); `brain review score` says which holds. Every scored wave counts, the one in progress too:
the coordinator reads the verdict at a wave's retro. The totals count a stamp without `--pr` once per head (the
stamps written before `--pr` existed), so their findings per PR read low; the waves' trend counts only placed
stamps. `brain retro --wave W` prints the wave's score and the trend, and
the cockpit's health tab the totals, the last three waves and the verdict.

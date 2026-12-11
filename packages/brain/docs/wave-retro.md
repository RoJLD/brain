# The wave retro

`brain wave retro WAVE [--repo NAME]... [--repo-dir D]... [--since DAY] [--until DAY] [--seen] [--all] [--json]`
measures how a wave went, at zero token, from git and the graph alone (`brain.waveretro`, `wi-brain-wave-retro`). It is
run when a wave closes; the coordinator's deep retro (`brain retro --wave W`, docs/lessons.md) reads its output instead
of gathering the same numbers by hand. It writes nothing but, with `--seen`, the lessons it marks seen again.

## The window

`WAVE` is a wave's id (`wave-s15`) or its release (`0.11.0`). Its window is a span of days, the end exclusive:

- from the day the wave before it was reached (the day its `props.reached` starts with, `2026-12-08: closed by brain
  wave close ...`);
- to the day it was reached itself, or tomorrow while it is pending.

A PR merged on the day a wave closes counts in the next one, so two waves never share a PR. `--since DAY` and `--until
DAY` (`YYYY-MM-DD`) replace either end; a wave with no wave before it needs `--since`; a dropped wave is refused (nothing to
measure). A dropped wave was never
closed: the wave after it counts from the wave before it, and it is never « the wave before ».

The repos are the project's (each repo of its registry entry), or the checkouts `--repo-dir` names (`--repo` names
them, in order). Each is read on its default branch as last fetched (`origin/HEAD`, else `origin/main`): run `git
fetch` first. A repo that cannot be read is said (`not read: ...`), and the command exits 1 when none could be.

## What it measures

The PRs merged in the window are the commits of the default branch's first-parent line that merged one: a merge commit
`Merge pull request #N from ...` or a squash commit `Title (#N)` (as `brain wave close-merged` reads them).

| Measure | How |
|---|---|
| **Rounds** | A commit of the PR's branch (`M^1..M^2`) that merges the default branch in: one of its parents is on the default branch's first-parent line. A squash merge keeps no branch: its rounds are not known, counted apart. |
| **What a round resolved** | The files the merge of its two parents leaves conflicted when plain git replays it (`git merge-tree --write-tree`, git 2.38 or later, with each merge driver the repo's config names replaced by git's own text merge, `git merge-file`): a person or a merge driver resolved them. A file git merged alone (distinct hunks) is not one, and a file a merge driver merges locally still is (a hosted merge that does not run the driver marks the PR conflicting). With an older git, the files `git diff-tree --cc` lists instead, which counts clean merges of one file's distinct hunks too. |
| **File classes** | `log` (a CHANGELOG, a decisions log, a journal, a changelog fragment folder), `graph` (a graph store's YAML: a `graph/` folder), `generated` (a lock, `_generated_*`, `FEATURES.md`, `AGENTS.md`, a `*_graph.md` view, `decision_queue.md`, `docs/reference/`), `registry` (`VERSION`, a `run-tests` script), `doc` (Markdown, `docs/`), else `code`. |
| **Round kinds** | `source` (only log, graph and generated files: a hot file to remove at its source), `doc` (a doc or a registry, no code), `code`, `nothing` (a merge for freshness). |
| **Against the wave before** | The same counts over the window of the wave before it (not with `--since`). |
| **Hot files** | The files resolved by the most PRs' rounds (10 shown, `--all` for every one). |
| **Monolith candidates** | A code file resolved in the rounds of 4 PRs or more: split it, or converge its items into one lot. |
| **CHANGELOG rounds, ADR renumbers** | The rounds that resolved a CHANGELOG; the commits of the window whose message renumbers an ADR (it says « renumber », or it names an ADR number and another one `took`, `taken`, `claims`, `holds`, `becomes`, or `, not ADR-N`). |
| **Surfaces** | Each item a wave PR delivers (its `props.pr` names the PR, as `repo #N` or `owner/repo#N`, or the PR added its changelog fragment): its predicted surface (`brain.collisions.weighted`, strong and weak entries, as the graph reads now) against the files its PRs touched. Precision: the predicted entries a touched file matches. Recall: the touched files that an entry matches, log, graph and generated files left out (no surface predicts a fragment). |
| **Stale startable items** | The store's startable items (todo, nothing they wait on) created more than 14 days before the window's end, by priority. |
| **Decided but not applied** | The DDRs answered more than 7 days before the window's end whose linked items of this store are still todo (an item of another store is not counted). |
| **Stale placements** | The open items a reached wave left behind, as the graph reads now (`brain.staleplacement`, docs/placements.md « Stale placements »): a placement (`props.place` or a wave prop) that names a reached wave while the item is in no wave and its placement is settled nowhere else, or an item whose wave now is a reached one (`part_of` it and not carried, or carried to it); only those whose reached wave is the wave measured or one before it. Each names its fix (10 shown, `--all` for every one). |

## Thresholds and lessons

| Key | Crossed when |
|---|---|
| `rounds-per-pr` | more than 1 round per PR read |
| `source-rounds` | 25 % or more of the rounds resolved only log, graph or generated files |
| `changelog-rounds` | a round resolved a CHANGELOG |
| `adr-renumbers` | a commit renumbered an ADR |
| `monolith` | a monolith candidate |
| `surface-precision` | the predicted surfaces' precision under 20 % (over 3 items measured or more) |
| `stale-startable` | a stale startable item |
| `decided-not-applied` | a DDR decided but not applied |
| `stale-placement` | an open item a reached wave (the one measured or one before it) left behind; its value counts the items |

A lesson watches a threshold by its `props.retro_check` (one key, or several comma-separated: `brain item set
<lesson> retro_check=changelog-rounds,adr-renumbers`); an archived lesson watches nothing. Each threshold crossed is
listed with the lessons that watch it. `--seen` marks each of them seen again from the wave (`brain lesson seen <id>
--from <wave>`: `seen` + 1 and a `learned_from` edge to the wave), which files its fix item, or raises it, once the
lesson recurs (docs/lessons.md, « Recurrence »). A lesson already seen from that wave (its `learned_from` edge is there)
is not counted again: a second run, or a second threshold it watches, leaves it as it is. `--seen` is refused with
`--since` or `--until`: a window of one's own is not the wave's. A `retro_check` key that is no threshold is listed
(« unknown retro_check: <lesson>: <key> »), never matched.

## The JSON (format 1)

`--json` prints `format`, `wave`, `release`, `status`, `window` (`since`, `until`, `previous`), `ranges` and `skipped`
(per repo), `summary` (`prs`, `squash`, `with_round`, `rounds`, `max_rounds`, `rounds_per_pr`, `kinds`, `files`),
`before` (the same, for the wave before, or null), `prs` (each with its `rounds`: `sha`, `kind`, `files`), `hot`,
`monoliths`, `renumbers`, `changelog_rounds`, `surfaces` (per item: `prs`, `predicted`, `strong`, `touched`, `hits`,
`found`, `precision`, `recall`), `surface_totals`, `stale` (by priority), `decided`, `stale_placement` (each:
`item`, `kind` prop or part_of, `wave`, `key`, `text`, `current`, `carried`, `fix`), `crossed` (`key`, `value`,
`means`, `lessons`, `seen`, `already`) and `unknown_checks`.

The rule for what format 1 does not know: a reader ignores a key it does not know and treats an enum value it does
not know (a round `kind`, a file `class`, a threshold `key`) as unknown, never as an error; a change that adds keys or
values keeps `format` 1; a change that renames or removes a key, or changes what a value means, bumps `format`, and a
reader refuses a `format` it does not know.

## Limits

- The replay tells which files a merge left conflicted, not who resolved them (a person or the merge driver), nor
  how; a git older than 2.38 cannot replay it, and `diff-tree --cc` stands in (clean merges of one file's distinct
  hunks counted too).
- The surfaces are measured with the graph as it reads now: an item's props may have grown since it was started.
- A rebase merge leaves no trace of its PR on the default branch and is not read.
- The thresholds are first values, from a replay of 15 days of merges over three repos (838 PRs, 787 rounds) that
  decided the command; the trial periods of the lot parameters read them, and they move by a PR.

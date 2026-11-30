section: Changes

- **`brain check` no longer scans the worktrees for its hygiene line** (`wi-brain-check-hygiene-cache`): the « N
  stale worktree(s), M merged branch(es) » line is read from the last measure, cached with its age in
  `<BRAIN_HOME>/cache/hygiene/<project>.json` (derived, local: losing it costs one measure) by `brain tidy` (its plan,
  or what an `--apply` left), `brain refresh`'s tidy, the alerts pass (`brain alerts --notify`: one project per pass,
  never measured first, then the oldest line 6 h old or more, within the pass's time limit) and `brain check
  --hygiene`, which measures it now. The record names the main checkout it was measured for (two brains sharing a
  `BRAIN_HOME` keep their own); an `--apply` that failed or kept a step forgets it. A line older than a day says it is stale; none measured
  says so (`brain check --hygiene` or `brain tidy`). That scan was 370 git calls over ~99 worktrees, about 40 % of a
  check: on the owner's brain a quiet check went from 106 s and 504 git calls to 42 s and 78.
- `denylist._own_root` keeps each folder's `git rev-parse --show-toplevel` for the process, as
  `paths.main_checkout` does (`wi-brain-git-toplevel-memo`): 50 git calls of a check become 5.
- `brain resources` and the cockpit's band read the process tree from one parent map (psutil's `_ppid_map`, with
  `process_iter`'s ppid as the fallback) instead of asking each process its parent (`wi-brain-resources-ppid-snapshot`):
  `brain resources` 16-18 s to 9.6 s, `--quick --json` 10-11 s to 3.6 s on 545 processes.

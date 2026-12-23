section: Changes

- `brain sync` and `brain features sync` on a branch other than the default one, or on a detached HEAD, leave each
  feature's status, `status_pr` and `status_merged` as they are, and say so in one line: every open branch stamped
  them, and its merge met main's own stamps. The default branch's writer still writes them: `brain views --pr` (or
  `--write`, while HEAD is at that branch's tip), and `brain sync` on the default branch. A store with no remote takes
  main, else master, as the default branch; a checkout where none is found, or outside git, writes them as before
  (`wi-brain-sync-branch-feature-stamps`).

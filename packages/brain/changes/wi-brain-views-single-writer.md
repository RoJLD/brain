section: Added

- `brain views --pr [--no-merge] [--json]`: the one writer of the default branch's views end to end, for whoever
  merges, from any checkout of the repo: a worktree of its own at `origin/<default>`'s tip, `brain views --write
  --commit` there, its commit pushed on `chore/views-<date>-<tip>`, one PR opened and merged at that head
  (`gh pr merge --match-head-commit`), written again from the new tip when a merge lands meanwhile (three rounds at
  most), the worktree and its branches removed. `brain ship --run` runs it once per repo with a graph store after its
  merges (`views` in its report; one not written makes its exit 1), and so does `brain decision answer --captured`
  once its PR merged. Their own commits carry no view: ship's catch-up puts the views back as main has them
  (`brain.views.take_base`), the answers lane unstages them (docs/views.md, « The merger's step »;
  `wi-brain-views-single-writer`).

section: Changes

- A lot's branch keeps its generated views out of its commits by default (`wi-brain-lot-views-unstaged`): on a
  branch of a repo with a graph store, `brain gate`'s clean step runs `brain views --unstage` on the views `git add`
  staged and fails on one still staged, no longer counts a view changed in the working tree only as left out of
  HEAD, and names the views the branch committed since the base; its views step passes when `brain refresh`
  rewrote only views; a branch behind its base is told `brain views --reset && git merge BASE`. `brain collisions`
  hides a branch or worktree idle 7 days with no live session behind a count (`--stale` shows it; `--json` lists it
  under `stale`), and `brain brief` with it.

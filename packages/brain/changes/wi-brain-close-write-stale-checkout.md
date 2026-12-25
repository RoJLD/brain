section: Fixes

- `brain close` says where `--write` would record the close: from the repo's main checkout, or from a checkout behind
  origin's default branch (fetched first, ten seconds at most), the plan opens with a WARNING and the commands of the
  way out, as typed. From the main checkout, they record the close in a fresh worktree; when the default branch does not
  hold the item yet, there is no command, and the plan says to merge the pull request that adds it first. In a linked
  worktree that is behind, they merge the default branch into it, then record the close there. `--write` still writes,
  and says what it left there. An item already closed, whose run only tidies, warns of nothing. `--json` has it under
  `checkout` (`wi-brain-close-write-stale-checkout`).

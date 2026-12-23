section: Fixes

- `brain close` says where `--write` would record the close: from the repo's main checkout, or from a checkout behind
  origin's default branch (fetched first, ten seconds at most), the plan opens with a WARNING and the commands that
  record it in a fresh worktree instead, as typed; `--write` still writes, and says what it left there. An item
  already closed, whose run only tidies, warns of nothing. `--json` has it under `checkout`
  (`wi-brain-close-write-stale-checkout`).

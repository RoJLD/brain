section: Fixes

- `brain decision answer --captured` (with or without `--no-merge`) commits the DDRs it answered and nothing else. It
  committed every file its `brain refresh` rewrote but the views: the plugin's rendered `hooks.json` and
  `contract.txt`, the generated settings edges. What the refresh rewrote besides the views is now put back, so the
  asking checkout stays clean for the next run. It refuses before anything is written when the running engine is not
  the `engine.pin` its refresh checks, naming the `config.json` it read; and it says, instead of « not on the
  default branch yet », that an answer whose DDR the default branch removed or renamed cannot be recorded there: that
  one alone is left captured, its DDR named (`wi-brain-captured-no-merge-scope`).
- `brain render`, `brain sync` and `brain views --write` run in a linked worktree of the brain render the same plugin
  as its main checkout. With `$BRAIN_PERSONAL` set to the main checkout, the worktree's own `config.json` was taken
  for another brain's: the hooks it turns on (the egress guard, the token guard, the read hint) left `hooks.json` and
  the rules left `contract.txt` (`wi-brain-captured-no-merge-scope`).

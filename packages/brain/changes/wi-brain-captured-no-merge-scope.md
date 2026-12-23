section: Fixes

- `brain decision answer --captured` (with or without `--no-merge`) commits the DDRs it answered and nothing else. It
  committed every file its `brain refresh` rewrote but the views: the plugin's rendered `hooks.json` and
  `contract.txt`, the generated settings edges. What the refresh rewrote besides the views is now put back, so the
  asking checkout stays clean for the next run. It refuses before anything is written when the running engine is not
  the `engine.pin` its refresh checks, naming the `config.json` it read (`wi-brain-captured-no-merge-scope`).
- `brain decision answer --captured` no longer records an answer whose DDR the default branch removed or renamed. Run
  on the asking branch, which still held the DDR, it committed it there; run elsewhere, or once that branch had merged
  the default one, it said « not on the default branch yet » for ever. The answer is now said once, with its DDR and
  what was answered (exit 1), and its capture retired, the answer kept in the ledger's line
  (`wi-brain-captured-no-merge-scope`).
- `brain render`, `brain sync` and `brain views --write` run in a linked worktree of the brain render the same plugin
  as its main checkout. With `$BRAIN_PERSONAL` set to the main checkout, the worktree's own `config.json` was taken
  for another brain's: the hooks it turns on (the egress guard, the token guard, the read hint) left `hooks.json` and
  the rules left `contract.txt` (`wi-brain-captured-no-merge-scope`).

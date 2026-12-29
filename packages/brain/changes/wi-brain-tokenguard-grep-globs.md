section: Fixes

- `guards.refuse_token_read`: a Grep over the brain's home is judged on every pattern of its `glob` (several patterns,
  classes such as `[^a]`, several or nested groups of braces), read wider than ripgrep does; a glob the guard cannot
  decide counts as one that reaches the machine's token (`wi-brain-tokenguard-grep-globs`).

section: Fixes

- The guard of the texts written to a public repo reads what follows a `${...}` whose heredoc holds an apostrophe, and,
  where bash and dash disagree on an apostrophe in a quoted default, what each of them runs
  (`wi-brain-message-guard-lows`).

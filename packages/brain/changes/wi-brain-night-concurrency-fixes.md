section: Fixes

- The night queue keeps both edits when two writers change it at once: `brain night add` and `remove`, and the run that
  takes a finished lot out, each edit `night/queue.json` under a lock (`locks/night-queue.lock`). A lot queued again
  with another brief while it runs stays queued. A queue another writer holds for 30 s is said, tried again at the end
  of the night, and named in the digest if it still could not be edited; where no lock can be trusted (a `BRAIN_HOME`
  on a network share), it is edited as before, with a warning (`wi-brain-night-concurrency-fixes`).
- A night that meets the account's usage limit stops for the `quota`, and one that finds Claude Code's login ended stops
  `blocked` and says who logs in: neither is a failed lot any more, and the lot stays queued. A session that wrote its
  result before the limit cut its last words is done: its PRs are gated, and the night stops there.
- `brain usage guard` and the refusal of a session past the cap say how many headless sessions run beside those the
  desktop app shows: a `claude -p` or SDK session running now, and the lot a night is running. The cap
  (`usage.guard.sessions`) does not count them: no start that passed is refused.

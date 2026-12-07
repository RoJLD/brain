section: Added

- The planner reads claims (`wi-brain-claims-planner`): with `coordination.claims` on, `brain next`, `brain wave plan`
  and `brain brief` read the project's claims through `brain claims`' cached list (`brain brief` fresh). An item another
  worker holds (another seat, or another session of this seat) whose lease runs is skipped: out of the startable
  items, the quick wins, the quick-win slot and the lots, listed as « claimed by another worker » with its seat, lot and
  lease; a lot whose item waits on it waits too. A stale claim leaves the item planned, named with `brain claim --break
  ITEM`. `brain brief` refuses a held item (exit 1), says the claim and the `brain claim` line the lot runs first, and
  fails closed when the claims cannot be read (exit 2); `brain next` and `brain wave plan` then show the plan degraded
  with the reason. `--json` carries `claims` (`brain brief`: `claim`). Off (config.json `coordination.claims` off, or
  unset at one seat), nothing is read and the text printed is unchanged; the `--json` keys are there, off or empty.

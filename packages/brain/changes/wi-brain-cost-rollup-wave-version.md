section: Added

- `brain usage --by wave` and `--by version` (`wi-brain-cost-rollup-wave-version`): a wave's cost is that of its items'
  sessions, plus the sessions that serve it without an item (coordination, reviews): by the wave their title names, else
  their sub-sessions' waves, else those of the session that started them. A version adds the waves that shipped as it,
  or are planned as it. A session on two waves is shared between them, never counted twice, and what no wave holds or
  nothing says is a row of its own, so the rows add up to the window's cost.

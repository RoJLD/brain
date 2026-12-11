section: Added

- `brain wave plan` keeps a starvation slot beside the quick-win slot (`wi-brain-starvation-slot`, LC-4): config.json
  `wave_plan.starvation_share` (default 0.1, 0 none) of the wave's places for the oldest startable items (created over
  14 days ago): the wave's old open items that fill it and, while a place is free, the oldest startable items outside
  the wave, with their age and the command that moves them (`--json`: `starvation`).

section: Added

- `brain check` warns of each open item a reached wave left behind (`wi-brain-wave-stale-placement`,
  `brain.staleplacement`): it is in no wave and its `props.place`, `wave_planned`, `planned_wave` or `wave` names a
  reached wave (unless a wave still ahead, an « out » or a place that names no wave settles it). Each line names the
  item, the wave and the fix (`brain item link ... part_of <current>`); a warning, never an error (docs/placements.md
  « Stale placements »). An item still in a reached wave stays on the waves' own line, not repeated. `brain wave
  retro` lists both, for the waves up to the one it measures, with a new threshold `stale-placement` and the JSON key
  `stale_placement` (format 1, a key added). So a wave can no longer read 100 % while items planned for it fell out of
  it unseen.

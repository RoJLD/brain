section: Added

- `brain check` warns of each open item a reached wave left behind (`wi-brain-wave-stale-placement`,
  `brain.staleplacement`): it is in no wave and its `props.wave_planned`, `planned_wave` or `wave` names a reached
  wave (unless a `props.place`, an « out » or a wave still ahead settles it), or its wave now is a reached one
  (`part_of` it and not carried, or carried to it). Each line names the item, the
  wave and the fix (`brain item link ... part_of <current>`, `brain item set ... props.carried_to=<current>`); a
  warning, never an error (docs/placements.md « Stale placements »). `brain wave retro` lists those of the waves up to
  the one it measures, with a new threshold `stale-placement` and the JSON key `stale_placement` (format 1, a key
  added). So a wave can no longer read 100 % while items planned for it fell out of it unseen.

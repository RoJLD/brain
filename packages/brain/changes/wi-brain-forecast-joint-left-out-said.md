section: Fixes

- `brain forecast --scope <node>` names each project of the scope it did not simulate, with why: its folder is not on
  this machine, no graph store, or a hosted project (its items are read only as its host's). They are in the text and
  first in `joint.left_out` of `--json`. A partial scope no longer reads as the whole one. A store that two projects
  list is simulated once, under the first, as `brain next --all` counts it; its items counted twice before, and a link
  that names the second project is still resolved. `--critical <milestone>` takes a milestone's short name there too,
  and asks for `<project>:<id>` when two projects have it. An item whose `after_external` is longer than 80
  characters, or is followed by words without a parenthesis, is dated after the item it names
  (`wi-brain-forecast-joint-left-out-said`; docs/gates.md, « What reads them »).

section: Fixes

- `brain forecast --scope <node>` names each project the brain loads in the scope and did not simulate, with why: its
  folder is not on this machine, no graph store, or a hosted project (its items are read only as its host's). They are
  in the text, on stderr with `--critical`, and first in `joint.left_out` of `--json`. A store that two projects list is
  simulated once, under the first (its items counted twice before): the second gives its next store, a link that names
  it is still resolved, and a store not simulated is named. `--critical <milestone>` takes a milestone's short name
  there too, and asks for `<project>:<id>` when two projects have it. An item whose `after_external` is longer than 80
  characters, or is followed by words without a parenthesis, is dated after the item it names
  (`wi-brain-forecast-joint-left-out-said`; docs/gates.md, « What reads them »).

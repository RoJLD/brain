section: Added

- `brain usage --by tree`: each session with its own cost, its sub-agents' and its children's, its tokens, time and failed
  commands, at every level, where `--by family` puts them all in the root (`wi-brain-tui-family-view`, the usage half).
  `--top N` shows the N costliest at each level and sums the others; the roots add up to the window's cost.

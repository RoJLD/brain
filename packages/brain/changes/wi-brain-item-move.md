section: Added

- `brain item move ID... --to PROJECT [--prop KEY[=TEXT]]... [--to-store STORE] [--write] [--json]` moves work
  items, specs or milestones from a store to another registered project's, ids and keys kept: a plan first, nothing
  written without `--write`. An edge whose source moves goes with it, an edge from a node that stays is left and
  names the other store's node, a generated edge is left to `brain sync`; a node in its own file arrives in its own
  file, text kept. Everything is refused before a write (an unknown or generated node, an id or an alias the other
  store answers to, a type, a status or an edge its schema lacks), and a run cut midway is resumed by the same
  command (`wi-brain-item-move`).

section: Added

- `research_graph layers --by-speciality [--json]`: the catalogue grouped by the speciality each layer serves
  (development, decisions, operations, research, knowledge, in that order; a word outside them as written, sorted;
  then the layers that say none); `--json` adds `by_speciality`, a list of `{speciality, layers}`, beside the
  unchanged `layers` rows. `research_graph.layers.speciality_groups` is the grouping both commands share. The docs
  call the package the graph engine (research_graph); its name and command are unchanged (`wi-brain-graph-specialities`).

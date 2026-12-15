section: Added

- `brain perf --engine` tells load from code (`wi-brain-perf-load-split`): for each slow command, the median by how many
  other heavy brain runs were alive at its start (0-1, 2-3, 4-7, 8+), the quiet median per engine version, a factor for
  each side and a verdict (`code`, `load`, `code and load`, `steady`, `unknown`). The load factor compares a run with the
  quiet runs of its own version. `--json` has it under `load_split`; `--task` narrows what is judged, not what counts as
  load.

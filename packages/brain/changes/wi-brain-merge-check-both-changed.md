section: Fixes

- `brain merge-check` tells a node field both main and the branch changed from one the resolution lost: a group of its
  own, « check it by eye », that fails nothing (exit 0; `--json` keeps its row in `lost`, marked `both`). A field main
  alone changed still fails. `brain gate` reads it the same way and says how many there are in its verdict's second
  line; until `brain merge-ready` tells them apart too, it says that merge-ready still refuses such a head
  (`wi-brain-merge-check-both-changed`).

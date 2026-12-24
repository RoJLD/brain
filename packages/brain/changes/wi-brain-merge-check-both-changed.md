section: Fixes

- `brain merge-check` tells a node field both main and the branch changed from one the resolution lost: a group of its
  own, « check it by eye », that fails nothing (exit 0; `--json` keeps its row in `lost`, marked `both`). `brain gate`
  and `brain merge-ready` read it the same way: they say how many there are, name the first ones and stop on none, and
  `brain ship` says so with the merge when its catch-up chose one. A field main alone changed still fails them all
  (`wi-brain-merge-check-both-changed`, `wi-brain-mergeready-loses`).

section: Added

- A decision record whose title starts with a short label (`GE-3 : ...`) answers to it: `brain sync` writes it as its
  node's alias, so `brain item show GE-3` finds it. A label several records share, or that another node answers to, is
  left out, and `brain sync` names the shared ones (`wi-brain-ddr-label-aliases`).

section: Fixes

- A night's session may run `brain views --pr --no-merge`, in that order too: a denied command's rule stopped it, though it
  merges nothing. The engine still refuses each form of `brain views --pr` that merges
  (`wi-brain-night-views-pr-no-merge`).

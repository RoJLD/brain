section: Fixes

- What `gh` or `brain merge-ready` says on an error is searched for secrets whole, then cut, before it reaches the night's
  digest: the merge gate still cut first, and half a token matches no pattern (`wi-brain-night-digest-scan-first`).

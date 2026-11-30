section: Changes

- `brain audit`'s `features.md` check (ruleset 14) compares a repo whose FEATURES.md is rendered from another repo's
  store with its coverage figures masked, and reports a file behind its Feature rows P2 (it lags: a release renders
  it again) instead of P0; the store's own repo, which `brain sync` renders, is still compared exactly, and a file
  that is not generated or is a render of a kind the check does not accept stays P0 (`wi-brain-engine-debt`, batch 6).

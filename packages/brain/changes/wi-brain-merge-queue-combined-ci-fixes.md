section: Fixes

- `guard.sh` starts the guards on `gh.exe`, `"gh"` and `GH` too: a call that spelled gh so, and held nothing else the
  guards look for, was not judged by any gh check.
- `gh api -X PUT .../pulls/N/merge?x=y` is read as a merge by `merges:merger`, as the same path without a query is.

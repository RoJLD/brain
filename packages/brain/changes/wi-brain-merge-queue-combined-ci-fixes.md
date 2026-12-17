section: Fixes

- `guard.sh` starts the guards on `gh.exe`, `"gh"` and `GH` too: a call that spelled gh so, and held nothing else the
  guards look for, was not judged by any gh check.

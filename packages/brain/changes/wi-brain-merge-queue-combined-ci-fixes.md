section: Fixes

- `guard.sh` starts the guards on `gh.exe`, `"gh"` and `GH` too: a call that spelled gh so, and held nothing else the
  guards look for, was not judged by any gh check.
- `merges:merger` reads more spellings of the same merge: `gh api` with `-X=PUT`, joined letters (`-iXPUT`), a query after
  the path, a repo, a number or a method in a variable, graphql's auto-merge and merge-queue mutations, and a `--help` that
  is an option's value.

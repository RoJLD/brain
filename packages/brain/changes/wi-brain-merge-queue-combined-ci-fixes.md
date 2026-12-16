section: Fixes

- `guard.sh` starts the guards on `gh.exe`, `"gh"` and `GH` too: a call that spelled gh so, and held nothing else the
  guards look for, was not judged by any gh check.
- `merges:merger` reads more spellings of the same merge: `gh api` with `-X=PUT`, joined letters (`-iXPUT`), a query after
  the path, a repo or a number in a variable, and a `--help` that is an option's value.
- The guards read a command they used to miss or cut short: PowerShell's `$out = git push` and `return git push`, bash's
  backticks, and a word that holds `${n}` or `{owner}` without quotes, whole with the options after it.

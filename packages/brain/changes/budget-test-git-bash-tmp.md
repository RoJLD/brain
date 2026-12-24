section: Fixes

- The test of the budget hook's fast path no longer fails when Git Bash warns, as it starts, that it could not find
  `/tmp` (seen once on a Windows runner): that exact line is Git Bash's, and any other word on stderr still fails it.

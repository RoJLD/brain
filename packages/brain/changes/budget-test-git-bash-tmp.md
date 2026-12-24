section: Fixes

- The tests that want a hook silent on stderr no longer fail when Git Bash warns, as it starts, that it could not find
  `/tmp` (seen once on a Windows runner): that exact line is Git Bash's, and any other word on stderr still fails them.

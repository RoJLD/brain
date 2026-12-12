section: Fixes

- The archive gate (`guards.archive_waits`) and the guard's archive case no longer refuse an archive for a PR GitHub
  already shows merged or closed while the desktop app's file still holds it open: each PR the file holds open is
  confirmed once per guard run with a bounded `gh pr view` (3 s each, 4 s together, ending before the call's soft
  deadline), GitHub's `MERGED` or `CLOSED` winning; gh absent, slow, failing or answering garbage keeps the refusal,
  and gh is never taken from the working directory (`wi-brain-archive-waits-stale-pr-state`).

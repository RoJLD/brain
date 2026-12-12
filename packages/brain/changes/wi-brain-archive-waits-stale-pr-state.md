section: Fixes

- The archive gate (`guards.archive_waits`) and the guard's archive case no longer refuse an archive for a PR GitHub
  already shows merged or closed while the desktop app's file still holds it open: each PR the file holds open is
  confirmed with one bounded `gh pr view` (4 s each, 8 s together), GitHub's `MERGED` or `CLOSED` winning; gh absent,
  slow, failing or answering garbage keeps the refusal (`wi-brain-archive-waits-stale-pr-state`).

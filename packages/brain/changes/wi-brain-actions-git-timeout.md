section: Fixes

- `brain record backfill` no longer loses a commit, or a commit's items and ADRs, on a loaded machine: a git lookup
  that did not end within 5 s read as "nothing found". A transcript's lookups now have 120 s each (after three in a row
  that used all of it in one folder, the usual time again, so that a disk gone does not hold the run for hours). One
  that still does not end leaves its action out whole and its session's SR unwritten, for a week at most (an action
  found later joins the SR), and the report counts both and names the lookup: `git too slow: 1 action(s) and 1
  session(s) left to the next run (run it again): git show in ...`. The live capture shares 20 s between a call's
  lookups; a commit it knows is recorded without the items git was too slow for, said in `ledger/errors.log`, and the
  backfill completes it. The lookups a session waits on keep their 5 s (`wi-brain-actions-git-timeout`).

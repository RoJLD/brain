section: Fixes

- `brain record backfill` no longer loses a commit, or a commit's items and ADRs, on a loaded machine: a git lookup
  that did not end within 5 s read as "nothing found". A transcript's lookups now have 120 s each (after three that
  used all of it, the usual time again, so that a disk gone does not hold the run for hours). One that still does not
  end leaves its action out whole and its session's SR unwritten, and the report counts both and names the lookup:
  `git too slow: 1 action(s) and 1 session(s) left to the next run (run it again): git show in ...`. The live capture
  shares 20 s between a call's lookups and logs what it left out in `ledger/errors.log`; the backfill finds a commit
  again in the transcript. The lookups a session waits on keep their 5 s (`wi-brain-actions-git-timeout`).

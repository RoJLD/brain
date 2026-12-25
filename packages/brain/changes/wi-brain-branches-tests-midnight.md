section: Fixes

- The engine's tests: eight tests of `test_branches.py` and `test_handoverclaim.py` no longer fail when a run crosses
  midnight UTC; the day is fixed for each file's tests. The engine itself was right: a hand-over note written again
  after midnight is a second file, and the note already taken still allows no second successor
  (`wi-brain-branches-tests-midnight`).

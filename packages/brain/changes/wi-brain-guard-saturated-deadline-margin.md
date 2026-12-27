section: Fixes

- On a saturated machine the guard answers before `guard.sh` stops it: its longest deadline is 24 s, 4 s under that stop
  (`shell:commit` and `shell:push` had 25 s), and what it reads to decide out of time is waited for 1 s each at most. A
  `guards.deadlines` value over 24 is still accepted and held at 24 (`wi-brain-guard-saturated-deadline-margin`).

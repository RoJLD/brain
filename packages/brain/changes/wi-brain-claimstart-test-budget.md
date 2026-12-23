section: Fixes

- The tests of the claim a session's first prompt takes no longer fail on a slow or loaded machine: they ran its git
  calls against the claim's real budget (6.5 s, by which its pushes and fetches must all be done), so a push to the
  test's bare remote that answered late read as a claim not taken; Windows CI was red twice from it on 2026-12-21. A
  new test checks the claim's budget on a clock of its own, with no slow git and no wait
  (`wi-brain-claimstart-test-budget`); the claim itself is now taken detached, its budget one no prompt waits on.

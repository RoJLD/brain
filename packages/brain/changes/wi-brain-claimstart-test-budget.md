section: Fixes

- The tests of the claim a session's first prompt takes no longer fail on a slow or loaded machine: they ran its git
  calls against the claim's real budget (6.5 s, by which its pushes and fetches must all be done), so a push to the
  test's bare remote that answered late read as a claim not taken; Windows CI was red twice from it on 2026-12-21. They now run under a budget of their
  own, and a new test checks the real budget on a clock of its own, with no slow git and no wait. The budget itself is
  unchanged (`wi-brain-claimstart-test-budget`).

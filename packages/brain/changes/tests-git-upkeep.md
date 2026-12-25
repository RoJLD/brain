section: Fixes

- In the brain suite, git's background upkeep is off in every repository, the clones included: with a recent git
  (2.56) it could write in a clone after the commit had returned, and a test of `brain tidy`'s temp folders failed.

section: Added

- The engine's dependencies are locked by hash (`wi-brain-dependency-lock`, threat T27): `packages/brain/locks` holds
  one lock per group (`base`, `tui`, `lint`, `ci`), every package pinned with the sha256 of each of its files, for
  Windows and Linux and Python 3.10 and later. `install.ps1 -Apply` and `brain update` (in place and into a slot) read
  the lock at the tag they install (at the commit its signature verified), install it with
  `pip install --require-hashes`, then research-graph and brain from git with `--no-deps --no-build-isolation`, then
  run `pip check`; the plan says `lock     ...`. The stranger test's harness (`installer/stranger_test.py`, which the
  CI's `compat-prev` and `harness-controls` run) installs the same way, from the lock at its ref or of its checkout.
  A tag before v0.9.0 carries none and installs as before, said unlocked; from v0.9.0 on a tag without its lock is
  refused, whatever `engine.verify_tags` says. The CI's actions are pinned by commit sha with their tag in a comment,
  every CI install comes from the lock, and the new `supply-chain`
  job (`installer/deps_lock.py --check`, the standard library alone) refuses a PR that adds an unpinned action, a
  `pip install` outside the lock, or a dependency the lock does not hold; `deps_lock.py --refresh` (uv) rewrites the
  locks (docs/release.md, « 1. Before the version PR »; docs/install.md).

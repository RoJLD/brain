section: Fixes

- The engine's tests: the invented account that `test_nightqueue.py` puts in a git key is marked as one, so
  `brain check --public` passes on a checkout of the engine again.

section: Changes

- The engine's CI: a pull request runs the Windows suite once, on Python 3.12, in four parts (`pytest --shard K/N`); the
  whole suite on 3.10 and 3.12, coverage included, runs each night, on a tag and on the pull request that moves the
  version.

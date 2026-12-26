section: Changes

- The engine's CI: a pull request runs the Windows suite once, on Python 3.12, in four parts (`pytest --shard K/N`); a
  push to main runs it whole on 3.12, with the coverage; each night, on a tag and on the pull request that moves the
  version, it runs whole on 3.10 and 3.12.

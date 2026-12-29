section: Fixes

- The GitHub token that `brain launch`, `start.sh`, `preflight.sh` and [`docs/launch.md`](docs/launch.md) tell you to make
  has Commit statuses read and write, beside Contents and Pull requests: without it `brain review stamp --pr` ended with 1
  on that machine. On a token made before, add the permission on its GitHub page; nothing is pasted again
  (`wi-brain-launch-token-commit-statuses`).

section: Added

- `installer/start.sh`, the first start on a bare Linux machine, run from the engine's public clone: it installs
  PowerShell and `gh` in your home, starts the GitHub login in your browser, clones your private brain, verifies the
  engine's tag against your brain's `allowed_signers`, starts the Claude login when Claude Code is there without one,
  then prints the preflight's remaining gestures. A plan without `--apply`; no `sudo`, and the installer stays yours to
  run ([`docs/launch.md`](docs/launch.md), « The first start »).

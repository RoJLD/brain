section: Added

- The cockpit can show the coding agents and the shell sessions of [shell-hub](https://github.com/RoJLD/shell-hub), in a
  `Shells` tab: who waits for an answer first, and the command that reaches each. A project turns it on with
  `plugin: "brain.shellhub:main"` in `projects.yaml`; without it, nothing changes. It reads `hub sessions --json` and
  `hub agents --json`, which need a shell-hub after 0.7.0 (`brain.shellhub`).

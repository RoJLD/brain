section: Fixes

- `brain doctor` reads the report of an infra agent that is not the engine (`inventory.agent_json`, the `infra-node`
  capability, off by default): a `brain.status/v1` document with no `brain` block was refused, and is now dated by its
  file when it holds no date. A report no longer replaces what it does not measure: a missing disk, container,
  Kubernetes or GPU measure read as 0 or false and hid the local probe's value. A report taken on another system than
  this machine's (a virtual machine's, a WSL's) is refused, and `brain doctor` says so.

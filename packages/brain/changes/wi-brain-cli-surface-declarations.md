section: Added

- `brain mcp tools --all [--plugins] [--json]` lists every command, what it does (read, write, the owner's...) and
  whether an MCP tool runs it, could, waits or never will, and why. Each command module says it in a table, `DECLARE`:
  the commands of the core and the graph (`next`, `items`, `check`, `wave`, `milestone`, `features`, `tech`...),
  `queue`, `usage`, `update` and `mcp` have theirs, the others read « not declared » until they do
  (`wi-brain-cli-surface-declarations`).

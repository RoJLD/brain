section: Changes

- A code index 500 commits or more behind its branch is an alert at `warn`; it stayed at `info` however old it was. A
  project's `alerts: levels: {code-index: ...}` still replaces the level. docs/code-index.md says how to declare
  `brain index --stale` every night (`wi-brain-code-index-refresh`).

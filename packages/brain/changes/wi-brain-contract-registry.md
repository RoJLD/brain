section: Added

- `brain contracts`: the public-contract registry (`brain.contracts`). Every public contract is declared once with
  its version, read from its one source: each persisted format (the record and file schemas, the store's
  `schema.yaml`, `projects.yaml`'s and `template.yaml`'s keys, the machine-local state files of `brain.migrations`, research_graph's layer catalogue),
  the `--json` outputs a program reads (`brain queue`, `brain doctor`), the commands, positionals and flags of `brain` and `research_graph`, and
  the hook files bash reads. `contracts.lock.json` holds each one's version and the digest of its surface
  (`brain contracts --write`; a test refuses a lock the code no longer matches), and `brain contracts check --against
  REF` (CI's new `contracts` job) refuses a change to a contract with no `Contract: <id> v<N> adr-<id>` line naming the
  version it carries and its ADR, and a version that goes down (`wi-brain-contract-registry`; docs/formats.md, « The
  contract registry »).

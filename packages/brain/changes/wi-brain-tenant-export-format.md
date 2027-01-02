section: Added

- The tenant export has a written, versioned format: `schemas/tenant-export.schema.json` (`v` 1, the contract
  `tenant-export`) and its page, `docs/tenant-export.md`: a closed list of keys (state, metering of a month, alerts as
  codes), what a writer and a reader each do, and two documents to test them against. The command that writes one and
  the reader in `brain status` are still to come (`wi-brain-tenant-export`).

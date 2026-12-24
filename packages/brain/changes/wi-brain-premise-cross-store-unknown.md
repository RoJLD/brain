section: Fixes

- A premise on a node of another store of the registry is evaluated there: `brain decision premise add` took it, then
  its trigger read unknown for good, or was not listed at all (`rests_on` an Assumption or a Setting), so the decision
  looked watched and its question was never asked. A node no store on this machine holds stays unknown, and the
  evidence names the projects that are not here. The next `brain sync` may file a revisit question for a premise that
  was met all along (`wi-brain-premise-cross-store-unknown`).

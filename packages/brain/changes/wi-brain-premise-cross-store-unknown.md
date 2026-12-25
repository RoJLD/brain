section: Fixes

- A premise on a node of another store of the registry is evaluated there: `brain decision premise add` took it, then
  its trigger read unknown for good, or was not listed at all (`rests_on` an Assumption or a Setting), so the decision
  looked watched and its question was never asked. A node no store on this machine holds stays unknown, and the
  evidence names the projects that are not here. Of a node of the personal sphere, the records of a project outside it
  get only its id and whether the premise's condition is met: its status, value and text are not written there. The next
  `brain sync` may file a revisit question for a premise that was met all along
  (`wi-brain-premise-cross-store-unknown`).
- A premise that rests on a masked Setting reads unknown: the mask was compared as if it were the value, and a revisit
  question filed. A measure of a node's prop that is no number no longer prints its text.

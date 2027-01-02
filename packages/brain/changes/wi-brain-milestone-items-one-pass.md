section: Fixes

- `brain status` and the cockpit's Milestones tab read a large graph several times faster: the items under a milestone
  are found in one pass over the edges, not one pass per node (`wi-brain-api-reads`).

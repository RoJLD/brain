section: Added

- A finished session can be archived without the owner's card along the whole chain of coordinators: config.json
  `automation.archive_scope: "chain"` lets a coordinator archive, and turn Remote Control off on, a session that a
  coordinator it relieved started, through any number of hand-overs. Each link is read in the desktop app's own files,
  and every condition of the archive case holds, a question that waits and a point left included. The default,
  `"children"`, is today's behaviour; the key is the owner's, and `session-archive` at `auto` still decides that no
  card shows. `brain automation explain session-archive` and the cockpit's settings show it
  (`wi-brain-archive-auto-never-seen`).

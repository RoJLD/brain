section: Added

- `brain alerts` and `brain status` name a child session stalled mid-lot (source `child`, key `child:<id>`,
  `brain.childwatch`): not archived, silent 3 hours or more (at most 7 days), waiting on no one, with work unfinished
  (modified files, commits pushed nowhere, a PR open); warn when its process stopped mid-turn or its turn ended on an
  API error or a usage refusal, info when it ended cleanly. The coordinator's `brain resume` lists its own stalled
  children in its last section. Zero token, read only; on a remote host a child's `SessionEnd` counts as its archive.
  So a lot stopped by a full temporary folder or a usage refusal reaches its coordinator within hours, not the next morning.

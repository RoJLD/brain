section: Fixes

- In a linked worktree of the brain, `notes/scopes_graph.md` is written by `brain sync` and checked by `brain check`
  from that worktree's own files (`wi-brain-worktree-own-config`).
- A claim taken in the background whose job dies without a word is said not taken once its time is past
  (`wi-brain-claim-job-watchdog`).
- The archive guard's question to gh ends at its bound also when gh runs behind a launcher that holds its output, and
  a PATH entry without its drive is no longer searched for gh or git on Windows (`wi-brain-archive-gh-hardening`).

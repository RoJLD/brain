section: Added

- A new guard, `search` (`search:root`), refuses a file search or a recursive grep from the root of the machine or of
  a drive (`find /`, `grep -r x /`, `rg x /`, `fd x /c`, `ls -R /`, `Get-ChildItem C:\ -Recurse`, a `cd /` before
  one too) and names a bounded path; a depth bound of 3 or less lets it through; `BRAIN_GUARD_ALLOW=search` lifts it
  (`wi-brain-orphan-process-watch`, docs/guards.md).
- The capture hook records each Bash or PowerShell call run in the background with its process
  (`<BRAIN_HOME>/sessions/<session_id>.background.jsonl`, a new append-only file, `v` 1 per line; a new PostToolUse
  hook on every shell call, which bash builtins skip unless the response names a `backgroundTaskId`), and the
  SessionEnd hook stops the session's own recorded processes still alive, with their process group, and lists them
  on its `session_end` event (`stopped`). Linux finds the pid through `/proc`, macOS through `lsof`; Windows records
  none yet.

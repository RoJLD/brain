section: Fixes

- `brain close --write` no longer removes the PR's lot copy under `~/.cache/brain-tmp` while a worktree on the PR's head
  stays (one kept for an open session, a dirty tree or the shell), and judges that copy by brain tidy's idle rule
  (nothing written in it for 48 h) instead of none, as the lot may still be working in another repo; its plan says
  which. The session folders of the worktrees it removed still go with no idle rule. `brain tidy` on Linux sees an
  open but idle session through the `CLAUDE_CODE_SESSION_ID` its processes' environment names (its MCP servers), so
  its temp folder stays after 48 h idle and when its start folder is gone. The search guard's pre-filter now starts
  the Python for PowerShell's current-drive root (`Get-ChildItem \ -Recurse`, `\*`, `\.\`), a root with dot parts (`/./`, `C:\.\`) and backslash `..` paths, where
  the search went through unread; `-Recurse:$true` (or a variable) reads as recursion, `-Recurse:$false` as none; rg's
  `-g` is read as a glob, not the pattern (`rg -g '*.py' / src` passes, `cd / && rg -g '*.py' foo` is refused; ag's
  and ack's `-g` still give it). The backgrounded call's record scans the command's first 4096 characters for secrets
  before cutting it to 200, rather than cutting first (`wi-brain-tidy-guard-review-fixes`).

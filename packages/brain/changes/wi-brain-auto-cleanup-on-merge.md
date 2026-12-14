section: Added

- `brain tidy` sweeps the space a finished session leaves outside its worktree: the Claude Code session temp folders
  (`$CLAUDE_CODE_TMPDIR/claude-<uid>`, else `/tmp/claude-<uid>`, `<slug>/<session id>`) and the lot copies under
  `~/.cache/brain-tmp`, listed after the repos and removed with `--apply` once no process holds them (read from
  `/proc`: command line, working folder, open files, TMPDIR; nothing is swept without it), the app does not say the
  session is open and nothing in them was written for 48 h, or at once when the session's folder is gone; `brain close
  --write` sweeps the PR's own with no idle rule. A stale worktree is no longer kept for the app's own
  `.claude/settings.local.json`; a merged `claude/<folder>` branch stays while its worktree does; a worktree a process works in stays.
  `brain doctor` warns on a temp filesystem past 70 % of its space or inodes and on a full swap
  (`wi-brain-auto-cleanup-on-merge`).

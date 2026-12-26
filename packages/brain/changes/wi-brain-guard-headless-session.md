section: Changes

- The owner guard refuses, as `security-settings`, a session's `claude` command that would start a session with fewer
  guards than its own: the permissions skipped, a wider permission mode than the owner's default, or the hooks dropped
  by `--bare`, `--safe-mode`, `--restricted`, `--setting-sources`, `--settings` or a variable set in the same call
  (docs/guards.md, « A session that starts another »; `wi-brain-guard-headless-session`).

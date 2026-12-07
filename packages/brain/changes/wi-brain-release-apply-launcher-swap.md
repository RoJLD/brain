section: Fixes

- `brain release apply` no longer stops at the installer's link step on Windows
  (`wi-brain-release-apply-launcher-swap`; seen at 0.7.1 and 0.8.1). pip's launcher is a zip archive Python runs
  from `sys.path[0]`, and the first `importlib.metadata` lookup kept it open for the process's life, so a brain
  started from `<BRAIN_HOME>/bin/brain.exe` (the apply, `brain update`, an MCP server, the cockpit) held the very
  launcher the installer swaps: neither replaced nor renamed, Set-Launcher failed after its retries. `brain` now
  drops the launcher from `sys.path` on import, and Set-Launcher (and `brain update`'s own swap) leaves a launcher
  still held, by an older engine, as `brain.exe.new` and says `pending` instead of failing: the one in place runs
  the same venv, and the next `-Apply` swaps it in (docs/release.md, « 4. The pin and the machines »).

section: Added

- The workspace at session start (`wi-brain-workspace-session-start`): a new `workspace.sh` hook, after
  `inject-rules.sh` on SessionStart and SubagentStart, injects one banner line (the project, its typologies, stage and
  packs) and only the active packs' rule deltas, each pack's within 40 lines, read from the cached workspace; nothing
  outside a registered project or from an engine without `brain.workspace`. `brain lint rules` lists each pack's
  delta, its lines against its budget. No guard switches by the workspace: it only adds or tightens.

section: Added

- The workspace resolver (`wi-brain-workspace-explain`): `brain workspace explain [--project P] [--item I] [--agent A]
  [--machine M] [--refresh] [--json]` prints, at zero token, what a session of a project gets — its typologies (an
  item's `props.typology` narrows the node's), stage (none declared reads as `build`), profile, the active packs of
  `source/packs.yaml` and their rules, guards, procedures, MCP servers and gates, its standards, its definition of
  done, its data class floor, folder, machine and agent — each with where it came from. First cut: the node's own
  axes, no merge of its ancestors. Cached in `<BRAIN_HOME>/cache/workspace/` by its inputs' hash; `--json` prints the
  `workspace/v1` document, a new public contract (`schemas/workspace.schema.json`).

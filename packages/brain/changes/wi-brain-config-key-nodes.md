section: Added

- **Setting nodes** (`wi-brain-config-key-nodes`, `brain.settingnodes`): `brain sync` writes one node per key of the
  brain's `config.json` and `permissions.yaml`, `cfg:<project>:<file>:<dotted.path>`, into
  `nodes/_generated_settings.yaml` and `edges/_generated_settings.yaml` of the brain's own store whose schema declares
  `Setting` (the decisions layer v3; `brain init` declares it, an older store opts in with `research_graph layers
  upgrade decisions --write`): props `key`, `file`, `source`, `value`, and `decided_by` the ADRs the PR that last set
  the key appended to the decision log. A premise can name a setting (`brain decision premise add ADR --rests-on
  cfg:...`); `brain check` says when the files are stale; a branch carries them (`brain.views.CARRIED`). A config
  migration that renames a key declares it (`brain.migrations.rename`, `step(..., renames=...)`; the rename table is
  `brain.migrations.renamed`), and the Setting keeps its edges: its old id in `aliases`, the hand edges that name it
  rewritten by `brain sync`. `brain impact --diff` lists the settings a change sets, with the ADRs behind them and
  the choices resting on them (`settings` in `--json`, an added key). docs/premises.md, docs/formats.md
  « Setting ids ».

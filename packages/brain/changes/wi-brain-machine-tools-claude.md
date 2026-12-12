section: Added

- `config.json` `hosts.<name>.tools.claude` says where a machine's Claude Code CLI lives, and `install.ps1` reads it
  when `-Claude` is not passed, before its own lookup (`wi-brain-machine-tools-claude`,
  ADR-2026-12-12-machine-tools-claude): `channel` `path`, `desktop` or `desktop-remote` (looked for there only;
  `version` takes that version's desktop copy, a prefix on a dot boundary), or `path`, the file itself, which wins.
  Nothing where the entry points stops the installer with the reason; a value it does not know (a later channel, a
  wrong type) is a `note` line and its own lookup runs. The key is optional; `brain config --check` refuses a tool or
  a key it does not know, and an engine before this one refuses `tools` itself there (a note outside CI): write it
  once every machine runs this engine. The `cli` line names the entry it read.

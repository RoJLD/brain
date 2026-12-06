section: Added

- `brain config list | get | set | unset` (`wi-brain-config-settings-contract`): `config.json`'s settings contract,
  the shape of the apps hub's `hub.ps1 config`, for a settings app that reads and writes the brain's settings only
  through the engine. `list` and `get` give each key of `config.schema.json` its value, default, source, kind,
  allowed values and purpose, a personal value masked; `set` is a plan, `--apply` types the value, checks the whole
  file as it would be (`brain config --check`), writes `config.json` in its own layout (key order, indentation, line
  endings, BOM, non-ASCII) and logs the change to `<BRAIN_HOME>/ledger/config-<yyyy-mm>.jsonl`; `unset` puts a key
  back to its default. Scalar keys only; the owner-only keys (`identity`, `floor`, `guards`, `secrets`, `vault`,
  `public`, `engine.pin`...) are refused, listed as data in `schemas/config.settings.json`. `brain config`,
  `--json`, `--keys` and `--check` are unchanged.

section: Added

- `brain machines [--json]` gives the machines the projects the brain only reads declare, as the versioned document
  `machines/v1`: names, family, roles, model, hardware, system, lifecycle, zone, what is planned and what can be asked
  from afar. `config.json` `inventory.providers` says which project, which file and which field means what;
  `brain machines pin PROVIDER --from CLONE --ref REF` reads the file at a commit and keeps a closed list of fields. An
  address, a MAC, a serial number, a port, a token, an account or a path never comes out, whatever the file holds, and
  what is dropped is counted by field, never shown. `brain doctor` says each provider on its `inventory` line, and its `--json` names
  the machines ([docs/machines.md](docs/machines.md); `wi-brain-inventory-providers`).

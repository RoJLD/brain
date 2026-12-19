section: Fixes

- `install.ps1` no longer creates another machine's Claude project folders: a memory note is copied only into a project
  folder this machine has (or the one `BRAIN_MEMORY_MAP` names), the others said on a `skip` line. A folder an earlier
  installer created stays; delete it when it holds only `memory/` and no project of this machine has that path
  (`wi-brain-installer-foreign-memory-keys`).
- `install.ps1 -ExportMemory` follows the memory sync's rules, and so needs the brain command installed: only the projects the brain knows, each note after the
  secret scan (one with a hit stays on the machine, its line and pattern named, and the run exits 1), and a note of the
  brain is replaced only when this machine alone changed it since its last sync; otherwise its version goes beside it as
  `<name>.conflict-<machine>.md` (`wi-brain-installer-foreign-memory-keys`).

section: Fixes

- The DDR id `brain queue add` derives from the title now carries the project (`ddr-<date>-<project>-<title>`), so
  that two projects putting the same command to the owner on one day no longer get one id: two projects'
  guard-refused `install.ps1 -Apply` (« <owner>'s alone (install) ») did, and the registry's check
  (`brain check --all`) refused it. A name that is the start of another registered name, or started by one, adds a
  short hash of itself; a folder outside the registry, its name and a short hash of its path. Both paths the guard
  gives, `--guard <ref>` and the hint's `--title`, pass the same id builder; `--slug S` keeps naming the id as given,
  and the ids already written are kept (`wi-brain-guard-ddr-id-scope`).

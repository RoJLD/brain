section: Fixes

- `brain decision ask` and `brain record ddr --title` give a record an id that carries its project
  (`ddr-<date>-<project>-<title>`), as `brain queue add` does: two projects asking the same title on one day no longer
  collide. `--slug` is taken as given, and the ids already written stay (`wi-brain-decision-ddr-id-scope`).

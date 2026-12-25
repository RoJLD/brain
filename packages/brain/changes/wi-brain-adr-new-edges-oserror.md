section: Fixes

- `brain adr new` writes its edges in one pass per layer file, one `adr new` at a time on a store, where it wrote one
  edge at a time: with fifteen `--decides`, Windows once refused the sixth write (OSError 22) and ten edges were
  missing without being named. A layer file is written beside itself, then put in its place in one move, or in place
  when a reader holds it open; what the system or an interrupt cuts short is put back. A refusal that lasts a moment
  is tried again for about two seconds a file, ten in all (putting a cut file back comes on top), and an edge that still
  cannot be written is named with the command that adds it (exit 1, the ADR kept in its log). A `--decides`,
  `--rests-on`, `--revisit-when` or `--affects` given twice is written once; given twice with two values, or beside an
  edges file that does not read, the command stops before the log is written (`wi-brain-adr-new-edges-oserror`).

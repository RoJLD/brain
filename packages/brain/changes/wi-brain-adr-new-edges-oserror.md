section: Fixes

- `brain adr new` writes its edges in one pass per layer file, one `adr new` at a time on a store, where it wrote one
  edge at a time: with fifteen `--decides`, Windows once refused the sixth write (OSError 22) and ten edges were
  missing without being named. A refusal that lasts a moment is tried again for about two seconds, a write cut short is
  put back first, and an edge that still cannot be written is named with the command that adds it (exit 1, the ADR kept
  in its log). A `--decides`, `--rests-on`, `--revisit-when` or `--affects` given twice is written once; given twice
  with two values, it is refused before the log is written (`wi-brain-adr-new-edges-oserror`).

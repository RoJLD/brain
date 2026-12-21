section: Fixes

- The test of `brain loops`' table no longer fails from 2026-12-21 on: its fixture's weekly loop was last run on
  2026-12-07, so two missed periods later the command printed the missed-loop warning first, and the warning names
  `weekly-digest` before the table does. The test now compares the table's rows only. Every CI run on main was red
  from that day.

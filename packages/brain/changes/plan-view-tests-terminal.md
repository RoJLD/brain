section: Fixes

- Five tests of the plan views (the item chart, the milestone path, their text twins) no longer fail when the suite
  runs under `TERM=linux`: each one that expects glyphs now sets its terminal. `brain` still gives words to that
  console, as intended.

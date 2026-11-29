section: Fixes

- A shell call the guard judges in Python no longer imports the stale-merge check's modules unless it pushes
  (`wi-brain-guard-timing-by-category`): measured in-process, a plain shell call's `main()` went from 0.42 s to 0.23 s;
  the step `merges:stale` of the new exec events showed it.

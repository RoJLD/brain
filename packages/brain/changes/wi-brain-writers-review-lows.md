section: Fixes

- `brain adr new` names the copy of an edges file that an earlier run left behind when it was killed
  (`edges/.work.yaml.<pid>.tmp`), and removes it when the layer already holds all of it. It writes in place when the
  edges folder takes no new file, says when the trouble is the temporary folder's, takes away a new layer that was cut
  short instead of leaving it empty, and no longer brings back an edge that another writer removed while the file
  could not be opened (`wi-brain-writers-review-lows`).
- `brain record backfill` no longer holds for good a commit that the live hook recorded without its items, when a
  registered repo never answers: once the commit is over seven days old, it is looked up twice, then recorded as it is,
  if its repo is known. An action already recorded is no longer counted as left to the next run.
- The capture hook gives each git operation of a call four seconds at least, while time remains, so a call with a
  dozen of them on a slow machine records some, where each had too little time and none was recorded. When git is too
  slow to name a repo, its own files no longer do if `insteadOf` in the user's git configuration may change the name.
- `brain decision answer --batch`: a blank answer no longer names an option whose label is the marker alone, and two
  options that the marker alone tells apart are refused when their label holds a comma, where they could be read as two
  smaller options.

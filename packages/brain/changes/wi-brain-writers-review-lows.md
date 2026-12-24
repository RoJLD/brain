section: Fixes

- `brain adr new` names the copy of an edges file that an earlier run left behind when it was killed
  (`edges/.work.yaml.<pid>.tmp`), and removes it only when the layer already holds all of it. It writes in place when
  the edges folder takes no new file, says when the trouble is the temporary folder's, takes away a new layer that was
  cut short instead of leaving it empty, and no longer brings back an edge that another writer removed while the file
  could not be opened (`wi-brain-writers-review-lows`).
- `brain record backfill`: a commit that the live hook recorded without its items no longer waits for good on another
  repo that never answers. When git does not name a repo in time, the repo's own files do. A commit still waits for a
  checkout that may hold it, and none is recorded without its items because git was slow. An action already recorded
  is no longer counted as left to the next run.
- The capture hook, on a slow machine, records more of the tags and pushes of a call that has many. One that is late
  puts off those like it in the same folder; they are then looked up with four seconds each at least while time
  remains, and git is asked for a repo's name once. Of twelve tags at two seconds a lookup, none was recorded; eight
  are now. A commit made in a folder of the repo is captured with its items and its ADRs, which were looked for under
  that folder only.
- When git is too slow to name a repo, the capture hook applies the `insteadOf` of the user's git configuration (and of
  the files it includes) to what the repo's own files say, and gives no name when it may be another one.
- `brain decision answer --batch`: a blank answer no longer names an option whose label is the marker alone, and two
  options that the marker alone tells apart are refused when their label holds a comma, where the answer could be read
  as other, smaller options.

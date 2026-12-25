section: Fixes

- `brain adr new` names the copy of an edges file that an earlier run left behind when it was killed
  (`edges/.work.yaml.<pid>.tmp`), and removes it only when the layer already holds all of it. It writes in place when
  the edges folder takes no new file, says when the trouble is the temporary folder's, takes away a new layer that was
  cut short instead of leaving it empty, and never brings back an edge that another writer removed while the file
  could not be opened (`wi-brain-writers-review-lows`).
- `brain record backfill`: when git does not name a repo in time, the repo's own files do, so that one that never
  answers does not hold back another repo's commit that the live hook recorded without its items. Such a commit waits
  for a checkout that may hold it, and none is recorded without its items because git was slow. An action already
  recorded is not counted as left to the next run.
- The capture hook, on a slow machine, records more of the tags and pushes of a call that has many. One that is late
  puts off those like it in the same folder; they are then looked up with four seconds each at least while time
  remains, and git is asked for a repo's name once. Of twelve tags at two seconds a lookup, none was recorded; eight
  are now. A commit made in a folder of the repo is captured with its items and its ADRs, which were looked for under
  that folder only.
- When git is too slow to name a repo, the capture hook applies the `insteadOf` of the user's git configuration (and of
  the files it includes) to what the repo's own files say, and gives no name when it may be another one.
- `brain decision answer --batch`: two options that the marker alone tells apart are refused when their label holds a
  comma too, and in an answer that joins several labels: the answer is never read as other, smaller options. A blank
  answer names no option.

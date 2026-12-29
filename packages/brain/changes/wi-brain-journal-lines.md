section: Fixes

- `brain journal add @FILE` (and `-`) writes one bullet for each line of the file, no longer one bullet of them all; an
  indented line still continues the one before (`wi-brain-journal-file-one-bullet`).
- `brain journal add` without `--title`, and the line of `brain close`, no longer continue another stream's entry of
  the day in a journal kept one file an entry: on a branch, the lines go to the branch's own last entry, else
  `journal add` asks for `--title` and `brain close` starts its own (`wi-brain-journal-add-appends-elsewhere`).

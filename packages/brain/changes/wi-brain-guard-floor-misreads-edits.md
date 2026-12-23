section: Fixes

- The locked floor no longer takes `w-read-alike` or `read-only` for the shell's `read` (nor `export-x`, `declare.py`...)
  in a Bash call of plain characters alone, where bash cuts words at blanks and changes none of them
  (`wi-brain-guard-floor-misreads-edits`). A quote, an expansion, a brace or an escape anywhere in the call: refused as
  before.
- `git merge-tree` passes in the checkout that holds config.json: it writes no file of it and moves no ref.

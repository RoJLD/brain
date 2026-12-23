section: Fixes

- `brain retro` no longer counts the close procedure's own pushes as rework: in a pull request of the repo that holds
  the item's store, a push whose every commit touches only the project's stores and journals (the item ticked, the
  retro, a lesson) is left out, so the friction of an item without rework can reach 0. A mixed commit, a merge of
  main, an empty commit and a push whose commits this checkout does not hold still count
  (`wi-brain-retro-own-pushes`).

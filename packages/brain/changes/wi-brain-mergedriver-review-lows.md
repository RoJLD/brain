section: Fixes

- `brain refresh` keeps the merge driver's mark of views it does not write: all in a main checkout it only checks,
  all when the project that owns the root is not in its scope, the audit's (`brain audit --write` clears it),
  a public reference page's (`brain reference --write`) and a view held back because a project is not on this
  machine; it names each with its command. `brain collisions` counts the merge driver's files as any other in a repo
  whose git config does not define the driver, and a renamed file by both its names
  (`wi-brain-mergedriver-review-lows`).

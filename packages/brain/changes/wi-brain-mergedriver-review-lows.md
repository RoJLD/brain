section: Fixes

- `brain refresh` clears the merge driver's mark of the views it wrote only: none in a main checkout it only checks,
  none when the project that owns the root is not in its scope, not the audit's (`brain audit --write` clears it), nor
  a public reference page's (`brain reference --write`), nor a view held back because a project is not on this
  machine; it names each with its command. `brain collisions` counts the merge driver's files as any other in a repo
  whose git config does not define the driver, and a renamed file by both its names
  (`wi-brain-mergedriver-review-lows`).

section: Fixes

- A message's subject, thread and item are screened at read like its body (the secret scan and the owner's guard)
  wherever a reader shows them without opening it: the SessionStart notice, `brain msg inbox`, `list`, `read` and
  `thread`, and `brain queue` with the cockpit. A header held back reads `(subject held back)` (`null` in `--json`,
  with a new `held_back` key saying why) and is never printed. The SessionStart notice counts only the lines whose
  signature is verified here, and the owner's queue entry of a message names its thread (`wi-brain-msg-header-screen`).

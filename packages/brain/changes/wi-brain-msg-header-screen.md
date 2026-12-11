section: Fixes

- A message's subject, thread, item and project are screened at read like its body (the secret scan and the owner's
  guard) wherever a reader shows them without opening it: the SessionStart notice, `brain msg inbox`, `list`, `read` and
  `thread`, and `brain queue` with the cockpit. A header held back reads `(subject held back)` (`null` in `--json`, with
  a new `held_back` key saying why) and is never printed; so is a thread that is the slug of a subject held back
  anywhere in its reply chain, and `brain msg reply` and `ack` carry a parent's thread, item or project only once
  screened. `brain msg send` refuses a `--thread`, `--item` or `--project` that holds a secret or claims the owner's
  approval as a slug (`ada-approved-the-merge`), without echoing it, so a message sent is never held back at read; a
  subject or a body stays free text, read as written. The SessionStart notice counts only the lines whose signature is
  verified here, and the owner's queue entry of a message names its thread (`wi-brain-msg-header-screen`).

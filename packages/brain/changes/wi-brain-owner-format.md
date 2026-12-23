section: Added

- `brain owner`: the owner's card and dossier, two formats at version 1 (`brain.owner`, docs/owner.md,
  `wi-brain-owner-format`). The card, `notes/owner/card.yaml` in the personal brain, says what a session knows of its
  owner (level, way of working, priority, push-back, goals, constraints, sources), each field with a reach:
  `everywhere` (an employer's project included), `own` or `personal`. The dossier, one file per section under
  `notes/owner/dossier/`, has 14 frozen section ids, each with its floor class and the Anthropos extension it maps to.
  `brain owner show --reach R` prints the card as a session there receives it, and never a confidential section's
  lines; `brain owner check` refuses what breaks a format, an amount of money in a constraint, a class under its floor
  and a confidential section git tracks in clear; `brain owner sections --json` gives the ids, floors and reaches to a
  program (contract `owner-sections`). The capability `owner` is core, in every profile. Nothing is injected into a
  session, and no command writes either file yet. An older engine does not read them.

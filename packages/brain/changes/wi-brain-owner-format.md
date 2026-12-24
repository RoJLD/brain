section: Added

- `brain owner`: the owner's card and dossier, two formats at version 1 (`brain.owner`, docs/owner.md,
  `wi-brain-owner-format`). The card, `notes/owner/card.yaml` in the personal brain, says what a session knows of its
  owner (level, way of working, priority, push-back, goals, constraints, sources), each field with a reach:
  `everywhere` (an employer's project included), `own` or `personal`. The dossier, one file per section under
  `notes/owner/dossier/`, has 14 frozen section ids, each with its floor class and the Anthropos extension it maps to;
  its reach is `personal`, the sessions of the owner's personal sphere only (`wi-brain-owner-dossier-reach`).
  `brain owner show --reach R` prints what a session there receives, on stderr too: below `personal` no key nor value
  the schema does not know and nothing of the dossier; `brain owner check` tells a section's errors without its
  values, and `brain spec show` (`brain_spec_show` too) refuses both files. No command that reads the dossier prints what a
  confidential section's file holds beyond its id, class, state, number of lines and a valid `home` and `updated`.
  `brain classes --check`, the outbound guard and the generated views hold a section to its own class, not to the store
  that holds its folder. `brain owner check` refuses what breaks a format, an amount of money in a constraint, a class under its floor, a
  confidential section git tracks in clear (a comment alone counts), a file of the dossier's folder that is no section's
  and a secret (nothing of a file that holds one is read); a file whose `section` key names another section is held to
  the stricter floor of the two; `brain owner sections --json` gives the ids, floors and reaches, the dossier's
  included, to a program (contract `owner-sections`). The capability `owner` is core, in every profile. Nothing is
  injected into a session, and no command writes the dossier yet (`brain owner set` changes the card). An older engine
  reads neither file.

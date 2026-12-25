section: Added

- `brain owner set`, `brain owner pushback` and `brain owner propose` (`brain.owneredit`, `brain.pushback`,
  docs/owner.md, `wi-brain-owner-commands`). `set FIELD VALUE...` changes one field of the owner's card in place, its
  comments and layout kept, and refuses a change that would break the card, bring a secret or, in a constraint, an amount of money, or
  not read back as that one change; naming the priority, or `priority.set today`, confirms it. `pushback on|off|snooze
  [DURATION]` is the push-back's switch for one machine (`$BRAIN_HOME/owner/pushback.json`, no commit), over the card's
  own default; `brain owner show` prints the state that holds. Both are the owner's gestures: the guard and the command
  refuse them in an agent's session, which runs `propose` instead of `set`: the same change, or a line for a section of
  the dossier, asked as a pending decision (accept, edit, reject) and never written; a confidential section and the
  push-back's switch are refused.
  `brain check` warns when the card's priority was set more than 14 days ago. Nothing is injected into a session yet.
  An older engine does not read the new state file.

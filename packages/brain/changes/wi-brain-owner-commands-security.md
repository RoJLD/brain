section: Fixes

- `brain owner propose` refuses a value that a terminal would not show as it is, and names the character (a control
  character, a line break, a bidirectional or an invisible mark): the Accept line the owner pastes is the one they read.
  `--%` alone is refused too: PowerShell 7 drops it even between quotes. docs/owner.md says that nothing refuses a
  session's own edit of the card's file, which goes through a pull request the owner merges
  (`wi-brain-owner-commands-security`).

section: Fixes

- `brain owner propose` refuses a value, a `--why` and an `--item` that hold a character a terminal acts on or does not
  show (an escape sequence, a line break, a bidirectional or an invisible mark), and names it: nothing recorded beside
  the line the owner pastes rewrites it on the screen. `--%` alone is refused as a value: PowerShell 7 drops it even
  between quotes. The value and the line stand in Markdown code spans; when bash and PowerShell need a line each,
  PowerShell's comes first. docs/owner.md says where to copy the line from, and that nothing refuses a session's own
  edit of the card's file, which goes through a pull request the owner merges (`wi-brain-owner-commands-security`).
- `brain decision view`, `pending` and `batch`, the questions `batch` gives the question tool, the cockpit's details and
  dialogs and the command that `brain queue apply` asks to confirm write such a character as its code (`[U+001B]`)
  instead of sending it to the terminal, whatever command recorded the decision (`brain.termtext`). The records keep
  what was written, and a queue page without such a character does not change.

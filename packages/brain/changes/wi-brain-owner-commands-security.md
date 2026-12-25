section: Fixes

- `brain decision view`, `pending` and `batch`, the questions `batch` gives the question tool, the cockpit's details and
  dialogs and the command that `brain queue apply` asks to confirm write a character a terminal acts on or does not show
  (an escape sequence, a bidirectional or an invisible mark) as its code (`[U+001B]`) instead of sending it to the
  terminal, whatever command recorded the decision (`brain.termtext`). The records keep what was written, and a queue
  page without such a character does not change (`wi-brain-owner-commands-security`).

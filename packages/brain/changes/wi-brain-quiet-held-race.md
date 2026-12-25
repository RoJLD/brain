section: Fixes

- A notification held by a quiet while a pass, or `brain quiet`, sends the sum-up is no longer lost: only what was
  summed up is taken off the held messages, and the rest waits for the next sum-up. When what was summed up cannot be
  taken off the held file, the pass says so in its lines, goes on, and the next one sends the sum-up again; before, the
  pass stopped there. A held text that holds a line separator (U+2028) is no longer dropped. Of an alert, the sum-up no
  longer says anything older than a message about it that left during the quiet, and when it is too long it names the
  alerts still open first (`wi-brain-quiet-held-race`).

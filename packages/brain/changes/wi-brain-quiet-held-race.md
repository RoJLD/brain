section: Fixes

- A notification held by a quiet while a pass, or `brain quiet`, sends the sum-up is no longer lost: only what was
  summed up is taken off the held messages, and the rest waits for the next sum-up. A held file that cannot be written
  is said in the pass's lines and no longer stops the pass. A held text that holds a line separator (U+2028) is no
  longer dropped. The sum-up no longer ends on an older word than a message that left during the quiet, and when it is
  too long it names the alerts still open first (`wi-brain-quiet-held-race`).

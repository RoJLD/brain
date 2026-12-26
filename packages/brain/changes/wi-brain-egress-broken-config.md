section: Fixes

- The egress guard no longer turns itself off without a word when `config.json` cannot be read (a trailing comma is
  enough). Until the file is repaired, an outbound call that carries what the guard stops (a secret, a private id, a
  passage of the notes, a private file) is refused, never shown as a card, and the message names the file, the line of
  the error and the repair. Every other call passes: a broken file stops no other work. A brain that never turned the
  guard on gets the same refusal in its shell calls while its file cannot be read, since such a file does not say;
  `"on": false`, or no key, in a file that reads stays off (`wi-brain-egress-broken-config`).

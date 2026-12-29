section: Fixes

- The egress guard no longer turns itself off without a word when `config.json` cannot be read (a trailing comma is
  enough). Until the file is repaired, an outbound call that carries what the guard stops (a secret, a private id, a
  passage of the notes, a private file) is refused, never shown as a card, and the message names the file, the line of
  the error and the repair; the others pass, so the web keeps working. `guards.egress.allow` and `local` cannot be read
  then: a call there is judged as if they were empty. A brain that never turned the guard on gets the same refusal in
  its shell calls, since such a file does not say; `"on": false`, or no key, in a file that reads stays off. A render
  (`brain sync`) made while the file is broken keeps the guard's hook (`wi-brain-egress-broken-config`).

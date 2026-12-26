section: Fixes

- The egress guard no longer turns itself off without a word when `config.json` cannot be read (a trailing comma is
  enough). Until the file is repaired, every outbound call it sees (`WebFetch`, `WebSearch`, a connector, `curl`,
  `wget`, `Invoke-WebRequest`, `gh gist`) is refused, not shown as a card, and the message names the file, the line and
  the fix. What stays on the machine passes. A brain that never turned the guard on gets this refusal in its shell calls
  too, since a file that cannot be read does not say so; `"on": false` in a sound file stays off.
  A render (`brain sync`) made while the file is broken keeps the guard's hook (`wi-brain-egress-broken-config`).

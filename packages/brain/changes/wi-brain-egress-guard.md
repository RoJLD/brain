section: Added

- The egress guard (`brain.egress`, `wi-brain-egress-guard`, threat T20; docs/guards.md, « Egress »): under config.json
  `guards.egress.on: true` (off by default), an outbound call that carries the brain's private content to a
  destination outside `guards.egress.allow` gets the owner's card (`guards.egress.mode: ask`, the default), a refusal
  (`refuse`; override `BRAIN_GUARD_ALLOW=egress`) or a note (`warn`), each recorded in the guards ledger (guard
  `egress`, check `content` or `repo`). Outbound: `WebFetch`, `WebSearch` and the MCP tools of no local server
  (through the new opt-in hook `egress.sh`, registered only when the key is on), and in a shell call `curl`, `wget`,
  httpie, `xh`, `Invoke-WebRequest`, `Invoke-RestMethod` and `gh gist create|edit`, with the files they upload; a
  `git push` of a registry repo to a remote outside the registry. Private: a secret, an id of the personal graph or an
  ADR's title (`brain.privateids`), a passage of 8 words of the owner's rules or notes (`brain.privatetext`), a file
  whose store's class keeps it from the `third-party` exit (`brain.classes`). New config.json keys `guards.egress`
  (`on`, `mode`, `allow`, `local`) in `config.schema.json`.

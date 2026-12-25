section: Added

- `usage.guard.allow_scope` (config.json, default `machine`: nothing changes): with `account`, one `brain usage allow
  --check NAME` holds on every machine of the brain for the checks that measure the account's quota (`critical`, `warn`,
  `wave_quota`; never `memory`, `sessions` and `brainstorms`, which are what it lifts without `--check`, nor `streams`),
  each until its own end, the same everywhere, 24 hours at most, and `--hours 0` ends it on all of them, whichever
  machine it is typed on; a machine that has read an end, or on which it was typed, keeps it
  (`usage/allow-ended.jsonl`): nothing allowed before it holds there again, whatever becomes of its line, its key or its
  branch, and whichever later line carries it. The lift travels on the seat stream
  as a line of its own (`brain.allow/v1`, contract `allow-line`), signed with the machine's declared key; it names the
  account of the machine's default seat, and a machine of another account ignores it. The command says which machines
  will see it, or why it could not be sent and that it holds on this machine only. The usage guard's texts, `brain usage
  guard` and the guards ledger name the machine a lift came from, its reason and its end. Without a network, a stream or
  a key, the machine's own allow decides as before, and the hook's look is bounded at 5 seconds, git included, a ledger
  that another process holds locked apart. After an end typed elsewhere, the first call that looks may still go through:
  it starts the fetch. The signature proves the machine, not the owner: what a carried lift can do is bounded, and the
  guards refuse `brain usage allow`, and a write that names one of the files that say what is lifted, to a session
  (docs/guards.md, « One lift for the account's machines »). Install this engine on every machine before setting the
  key: an older one does not know it (`wi-brain-usage-allow-across-machines`).

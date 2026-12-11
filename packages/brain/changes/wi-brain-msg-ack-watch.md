section: Added

- Cross-session acks, token-free (`brain.acks`, docs/messages.md « Acks between sessions »): a message sent by
  SendMessage that carries `id: m-<sender>-<n>` asks for an ack; its reader answers `ack m-...`. A PostToolUse hook on
  SendMessage writes one `sent` line per message (the ids it asks, its recipient, the app's delivery and message id,
  its length; never its text) and the Stop hook one `ack-in` line per message from another session that acks ids, in
  `<BRAIN_HOME>/ledger/acks-<yyyy-mm>.jsonl` (the new format `ack`, `schemas/ack.schema.json`, v 1). An id with no ack
  past config.json `coordination.ack_minutes` (default 30), or not delivered, is listed by `brain queue` under its
  sender's project (`ack-<id>`, `unacked` in `--json`) and in the sender's end-of-turn report (`unacked`, shown by
  `brain sessions tree`); `brain queue done ack-<id>` clears one read another way. A brief's coordinator line states
  the convention. The rendered hooks change: run `brain sync` (or `install.ps1 -Apply`) and restart the sessions.

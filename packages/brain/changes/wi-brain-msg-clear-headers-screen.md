section: Fixes

- `brain msg` screens who wrote a message, where it goes and when like its subject (threat T30): every field of
  `from` (the sender's seat and agent printed by the SessionStart notice, `brain msg inbox`, `list`, `read`, `thread`
  and `brain queue`), each recipient's kind and id, `via`, `reply_to`, `at` and the keys its body is sealed to,
  through the secret scan and the owner's guard (`brain.msgguard.screen_identity`, each read as a slug). One held back
  is said so (`from (seat held back)`, `role:(held back)`, `(time held back)`; `null` in `--json`, `held_back` keyed
  `from.seat`, `to`, `at`...), never printed; a recipient whose kind is not text no longer stops `list`; `brain
  msg send` refuses what every reader would hold back, its value not echoed; `brain msg reply` to a seat held back
  asks for `--to`, `brain msg ack` goes to `all` (docs/messages.md, « The screen at read »;
  `wi-brain-msg-clear-headers-screen`).

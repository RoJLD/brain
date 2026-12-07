section: Added

- The seat, `{machine, harness, account}` written `<machine>/<harness>/<account>` (`wi-brain-seat-identity`):
  `machine.json` gains an additive `seats` list (each `{account, harness, provider, plan, default}`, the account an
  alias, never an e-mail address); a session takes the default seat unless `BRAIN_SEAT` picks another. `brain seat`
  prints this machine's seats and the session's; `brain seat set ACCOUNT` prints the plan and `--apply` writes
  `machine.json`, the owner's gesture (refused from an agent's shell). Session records gain `seat` and fill `account`
  from the seat (after `BRAIN_ACCOUNT`, before config.json `usage.accounts`); quota readings gain `account`; a record or
  a reading from before seats reads as the machine's default seat.

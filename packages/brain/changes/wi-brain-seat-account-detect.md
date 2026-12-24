section: Added

- **The seat follows the Claude account in use.** `brain seat set ALIAS --login cli|DIGEST` keeps a seat's Claude account
  in `machine.json`, as a sha256 of its id, never the id; a session then takes the seat of the account it runs on
  (`BRAIN_SEAT` still wins), and its records, quota readings, claims and messages follow; a session whose seat moves
  keeps the claims it took and the answers to its questions, and a claim is released by name from either account of the
  machine. In a session of the desktop app, `brain seat` prints the line to run in your own terminal. An account no seat keeps is
  refused nothing: a session's start says it, once a day, with that line, and `brain seat`, `brain doctor` and
  `brain launch` say when the default seat is not the account in use. A seat that keeps no account reads as before
  (`wi-brain-seat-account-detect`).

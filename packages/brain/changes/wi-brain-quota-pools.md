section: Fixes

- **The quota forecast reads one account.** On a machine that moved to another Claude account, `brain usage quota` set
  the new account's reading against the dollars both had spent: a conversion several times too low, a pace of several
  hundred percent, and « open no new wave » from the old account's spending. The forecast, its conversion and its pace
  now read the readings and the sessions of the session's account; an `account` line says what was left out, and what
  names no account, which still counts. An account with too few readings says so and borrows nothing. One name over two
  weekly windows, or whose percent falls inside one, is said too (a seat that keeps no login). The usage governor takes
  a forecast's percent for a reading of the same account only, and never a lower one through an account it does not
  know. With one account the figures are the same; those two warnings and that last rule hold there too
  (`wi-brain-quota-pools`, a first slice).

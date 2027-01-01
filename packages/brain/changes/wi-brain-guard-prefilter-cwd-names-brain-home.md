section: Fixes

- Under `guards.refuse_token_read`, `guard.sh`'s pre-filter also starts the guards for a call made from the brain's home,
  or that names it by a variable of the environment; an ordinary call still starts no Python. Update as soon as you can
  (`brain update`).

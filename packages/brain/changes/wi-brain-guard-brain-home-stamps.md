section: Fixes

- A session can no longer give itself a green light by hand: a tool edit or a shell call that writes, moves, removes or
  links the proofs the guards and the merge gate read in `<BRAIN_HOME>` is refused by the owner guard (check `override`):
  `public-check/`, `reviews/stamps/`, `merge-ready/`, and in `cache/` what a guard or a gate reads as an answer. Reading
  them, copying out of them and naming them in a text stay free, and the engine's own commands (`brain check --public
  --history`, `brain review`, `brain merge-ready`) go on writing there. It holds on a floor-only machine, and in
  `guard.sh` when no Python can judge. What it does not stop, a program the session writes and runs first of all, is in
  `docs/guards.md`, « The proofs of the brain's home » (`wi-brain-guard-brain-home-stamps`).

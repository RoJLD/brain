section: Fixes

- A clone made by `brain launch --apply` gets the pre-push hook at once, and a checkout of the machine without it is to do,
  with `brain prepush install`: « settled » was said with neither. When the brain's own installer has still to set up the
  engine's clone, the step gives its lines (`wi-brain-launch-clone-hooks`).
- `brain prepush install` leaves a pre-push hook that is a program or a text of another encoding as another tool's, and
  writes its own again when git would skip it, not executable (`wi-brain-launch-clone-hooks`).

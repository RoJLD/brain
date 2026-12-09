section: Added

- A machine's repos root and `brain projects clone` (`wi-brain-projects-clone`): `config.json`
  `hosts.<machine>.repos_root` (absolute or `~`) declares the folder a machine keeps the registry's checkouts in,
  undeclared the folder the registry's checkout is in. `brain projects clone [--project P] [--json]` plans each
  project's root and repo resolved against it: here (left alone, whatever the folder holds), to clone (its remote:
  the registry's `origin` with the folder's name; never printed with a user or password) or skipped (a path that
  leaves the root, an absolute one, no origin); a production checkout is not planned. `--apply` clones them, the
  shallowest first, each a normal clone on its remote's default branch (never shallow, never at a tag: the engine's
  too), into a temporary folder beside the target renamed into place, so that a cut run leaves no half checkout;
  exit 1 when a clone failed, 2 when the root is not usable or the registry's checkout is not in it
  (`docs/partial-machine.md`). An older engine reads `repos_root` as a newer brain's key (a note; an error under
  `BRAIN_STRICT`, in CI): declare it once every machine runs this release.

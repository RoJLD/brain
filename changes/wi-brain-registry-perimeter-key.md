section: Added

- A registry project says whom it mainly serves and who uses it: `perimeter` (life, career, enterprise, institution,
  gov, foundation) and `distribution` (own, distributed) on a project's entry of `projects.yaml`, a read-only one too,
  and on a container of `scopes.yaml` as the default of its subtree; a project without its own value carries the
  nearest one along its scope chain, its own value winning. `brain check --all` refuses a value that is not a word and
  names an unknown one (a note; strict, CI: an error), which readers keep as written. `brain projects --json` and
  `brain scopes --json` carry each entry's `perimeter`, `perimeter_effective` and `perimeter_from` (and the same for
  `distribution`); `brain projects --perimeter P` filters by the value, own or inherited (with `--keys`, `--absent` or
  `clone`, an error). The value lists are in the contracts lock (`wi-brain-registry-perimeter-key`).

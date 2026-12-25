section: Fixes

- A project under a class floor (`classes: {floor: sealed}`) whose root is in no git checkout no longer has its store
  written in clear in `<BRAIN_HOME>/cache/yaml` and `cache/index`. The floor was looked up by git checkout only, so the
  project's titles and texts were cached as private ones. The floor now holds the files under the project's root and
  under each of its stores, and a glob of `classes.stores` (`records/ddr/**`) is read from that root as from a repo's.
  With such a project, delete the folders `<BRAIN_HOME>/cache/yaml` and `<BRAIN_HOME>/cache/index` once after the
  upgrade: the engine removes the old copy of a file only when it reads that file again. It costs one slower read
  (`wi-brain-sealed-caches-without-git`).

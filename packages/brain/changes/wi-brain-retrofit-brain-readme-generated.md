section: Fixes

- `brain sync`, so the one writer `brain views --write`, writes the root's generated README again with the other views
  (`wi-brain-retrofit-brain-readme-generated`): an opted-in README's facts (the features recap, the graph's specs,
  ADRs and milestones) move with the graph, and `brain check` holds it to the render on the default branch, an error
  under `views.strict` that nothing regenerated. A hand-written README is never replaced (its first render stays
  `brain docs render --write --force`), a `readme.yaml` that breaks its schema writes nothing, and another repo's
  README is still written with `brain docs render --repo`.

section: Fixes

- `brain features link|add --code <path>` makes the CodeRef in the repo that has the file, the one of the feature's
  code first: a feature listed by the planning repo and written in the engine's got `code:<planning repo>:...` for a
  path of the engine. A file no checkout has yet (its PR still open) goes to the repo of the feature's code
  (of two, the one that has the most of its folders), or, for a feature with none, to the checkout that has the most
  of them; the feature's own repo keeps the path when it is not cloned here. Both come with a warning that names the
  id made; an explicit `code:<repo>:<path>` is kept as it is (`wi-brain-features-link-repo`).

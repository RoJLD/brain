section: Fixes

- `brain wave close-merged` proposes only what a merged pull request finishes: the open items a changelog fragment is
  named after. It leaves open, and says, an item that still holds work (`props.left`, `props.open`,
  `props.external_blocker`, their dated forms, a `progress` record that says « left: », a standing item), and lists apart
  those that a title alone names (« named by a merged pull request, not closed »; `--json`: `kept`, `named`). Before,
  `--write` closed every item a merged title named, the pull request that only filed it included. `brain wave plan`,
  `propose` and `next` keep open the same items that hold work, a question included; `wave plan` and `next` name the
  ones close-merged will not close (`merged.titled`) (`wi-brain-wave-close-merged-finished-only`).

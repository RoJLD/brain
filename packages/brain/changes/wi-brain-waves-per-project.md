section: Added

- `brain next --all` and `--scope REF` add up the projects' open waves at every node of the scope tree (« Waves by
  scope »; `--json`: the key `scopes`, `next-all/v1` unchanged otherwise): each project plans its own waves in its own
  store, and a folder, an app with its sub-projects or the whole registry reads them together, each item once,
  computed and never a second plan. A project with no wave yet says so in `brain wave plan --open`, in place of « not
  a release X.Y.Z » (`wi-brain-waves-per-project`).

section: Changes

- `brain tidy --remote --apply` reads each merged remote branch again before deleting it (one whose tip the default
  branch no longer holds is kept) and archives it first, in the same atomic push, its tip leased: a ref
  `refs/archive/<date>/<branch>` on origin unless config.json `branches.archive.mode` says `bundle` or `none`; its
  plan says what the archive step keeps (`wi-brain-repo-auto-delete-branches`).

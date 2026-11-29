section: Changes

- `brain tidy --remote --apply` reads each merged remote branch again before deleting it (one whose tip the default
  branch no longer holds is kept) and archives it first, in the same atomic push, its tip leased: a ref
  `refs/archive/<date>/<branch>` on origin unless config.json `branches.archive.mode` says `bundle` or `none`; its
  plan says what the archive step keeps (`wi-brain-repo-auto-delete-branches`). A remote that refuses refs outside
  `refs/heads` needs `mode: bundle` or `none`; a machine still on 0.7.1 deletes without the archive; the archives
  stay until the owner's `brain branches prune --apply`. Declare `alerts: levels: {branch: ...}` in projects.yaml only
  once every machine and CI run 0.7.2: an older engine refuses the unknown source.

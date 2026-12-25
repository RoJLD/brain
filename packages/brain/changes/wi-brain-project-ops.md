section: Added

- `brain item rename ID NEW [--write]` gives a hand-written node (an item, a spec, a feature, a milestone, a rule...)
  another id, and `brain project rename OLD NEW [--apply]` gives a project another registry key: a plan first, then the
  references the brain owns rewritten. The old name stays as an alias: it still resolves, no other node or project may
  take it, and its own may take it back. The docs, logs and records that name it are left as written, and `brain sync`
  still links them; the ledgers of answers, alerts and notifications written under a project's old key stay its own.
  No format changes (`wi-brain-project-ops`).

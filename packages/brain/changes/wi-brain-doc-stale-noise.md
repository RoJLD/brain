section: Changes

- `doc.stale` names the docs worth a re-read, not every doc whose cited node moved: a cited node counts as changed only
  when its status, its title or its existence did (a priority or a progress note no longer does; a removed node
  does, until `brain sync` drops its citation), and a doc under a dated folder (`docs/trials/2026-11-03-x/README.md`) is `dated-spec`, so exempt, as a dated
  file is. `brain audit --diff`'s `doc.reread` follows the same rule. The first `brain sync` rewrites
  `notes/docs_graph.md` accordingly (`wi-brain-doc-stale-noise`).

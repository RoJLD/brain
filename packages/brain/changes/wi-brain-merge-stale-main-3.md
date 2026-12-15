section: Fixes

- `brain merge-check` and the push guard `merges:stale` follow a node or an edge line moved to another file of its
  store: a store split into one file per node (`nodes/work.yaml` to `nodes/<id>.yaml`), by the branch or by main, no
  longer reads main's nodes and edges as lost, and a field main changed on a node the branch moved is now compared
  where the node went (it was never compared, so a resolution could drop it unseen); a node the branch moved that the
  result holds nowhere is a lost id. The fragments of a journal or decision log kept as one file an entry
  (`notes/journal/` beside `notes/journal.md`) are watched too: a dropped entry was not seen. The guard also reads a
  push the call runs through a nested shell or a wrapper (`bash -c 'git push'`, `timeout 60 git push`), which went
  around it. `brain lesson seen --caught` records a catch, when a guard's refusal or a failing check stopped the
  lesson before any harm: counted apart (`caught`, `last_caught`), never a regression nor an item proposal; the
  close-item procedure says when to use it (`wi-brain-merge-stale-main-3`).

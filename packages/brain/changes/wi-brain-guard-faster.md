section: Changes

- The guard answers sooner and refuses the same calls: its patterns are compiled at their first use (`brain.lazyre`),
  the modules one check needs load in that check, and `git rev-parse` is asked once per question for a call. An
  outbound call and a public commit no longer parse the whole private graph: `<BRAIN_HOME>/cache/private-ids.json`
  (hashes only, refused to a session's writes) says which texts cannot hold a private id, and any other text is judged
  by the whole index as before (`wi-brain-guard-faster`).

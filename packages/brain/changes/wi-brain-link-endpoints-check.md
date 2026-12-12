section: Changes

- The commands that write an edge now refuse, before anything is written, one whose source or target type is outside
  the pairs the store's `schema.yaml` `endpoints` allow its type, the edges `brain check` refuses afterwards:
  `brain item link` (a `raised_by` from a WorkItem to a WorkItem, say), `brain item add`, `brain features add|link`,
  `brain adr new` (its `--decides`, `--reverses` and premise edges; the decision log left as it was), `brain decision
  premise add`, `brain decision apply` (a `refused:` line), `brain tech add|limit`, `brain lesson add|seen` (seen's
  counters left as they were) and a recurring `brain task done` (checked before the close). An affects edge that
  `brain adr new` computes outside the endpoints is said in a `note:` and listed to review, not written. An edge type
  the schema gives no endpoints, an end of another store and a store without `endpoints` keep today's behaviour
  (`wi-brain-link-endpoints-check`).

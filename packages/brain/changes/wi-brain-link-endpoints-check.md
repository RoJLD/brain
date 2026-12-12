section: Changes

- The commands that write an edge now refuse, before anything is written, one whose source or target type is outside
  the pairs the store's `schema.yaml` `endpoints` allow its type, the edges `brain check` refuses afterwards:
  `brain item link` (a `raised_by` from a WorkItem to a WorkItem, say), `brain item add`, `brain features add|link`,
  `brain adr new --decides|--reverses` (the decision log left as it was) and `brain decision apply` (a `refused:`
  line). An edge type the schema gives no endpoints, an end of another store and a store without `endpoints` keep
  today's behaviour (`wi-brain-link-endpoints-check`).

section: Added

- `brain review-owed`: a PR merged without its review round is marked on the item it delivers (`add ITEM --pr "repo #N"
  --why W`, `props.review_owed`) and `brain next` ends with it (`--json`: `review_owed`) until a review run after the
  merge is recorded (`settle ITEM --pr "repo #N" --evidence E`, `props.review_settled`). The mark is in the graph, read
  on every machine (`wi-brain-post-merge-review-queue`).

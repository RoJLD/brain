section: Fixes

- `brain msg` seals a body to post-quantum age keys (`age1pq1...`) beside classic ones: age refuses to mix the two
  classes in one file, so the classic keys' file stays in `seal.data`, the post-quantum keys' file goes to a new
  optional `seal.parts`, and a salted `seal.sum` makes every reader read the same body. Such a body is only as safe
  against a quantum computer as its classic copy, until every key, the recovery key included, is post-quantum
  (`wi-brain-msg-pq-recipients`).

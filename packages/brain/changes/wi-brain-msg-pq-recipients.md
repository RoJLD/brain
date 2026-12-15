section: Fixes

- `brain msg` seals a body to post-quantum age keys (`age1pq1...`) beside classic ones: age refuses to mix the two
  classes in one file, so the classic keys' file stays in `seal.data`, the post-quantum keys' file goes to a new
  optional `seal.parts`, and a salted `seal.sum` makes every reader read the same body. Such a body is only as safe
  against a quantum computer as its classic copy, until every key, the recovery key included, is post-quantum
  (`wi-brain-msg-pq-recipients`).
- The secret scan knows a post-quantum age identity (`AGE-SECRET-KEY-PQ-1...`) as it knows a classic one, so a message
  or a memory note that holds one is refused; the vault's key prompt takes one; an age that cannot start or runs out
  of time while a body is sealed or opened is said, no traceback.

section: Fixes

- `brain merge-check` reads the merge commit beside the head: a field both sides changed whose merge holds the merge
  base's value again is lost, and a field the merge kept as main has it, moved on to a new value by a later commit of
  the branch, is to check by eye, where it was said lost and its push refused; it stays lost when that commit goes back
  to the value before main's change, or does not keep what main did in a list, a mapping or a text of several parts
  (docs/merge-driver.md). An entry main alone added to a list is lost when the branch wrote the field as a text that
  does not name it; two rewordings of one entry joined in a new one, a base's text that became an entry, a date the
  merge driver wrote again with quotes are no loss. A node whose `props` is no mapping, or a date that does not exist,
  no longer ends the check in a traceback (`wi-brain-merge-check-both-lows`).

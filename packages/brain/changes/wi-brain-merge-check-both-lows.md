section: Fixes

- `brain merge-check` reads the merge commit beside the head: a field both sides changed whose merge kept neither value
  (the merge base's again, or another one than the value both set) is lost, and a field the merge kept as main has it,
  moved on by a later commit of the branch, is to check by eye, where it was said lost and its push refused. An entry
  main alone added to a list is lost when the branch wrote the field as a text that does not name it; two rewordings of
  one entry joined in a new one, a base's text that became an entry, a date the merge driver wrote again with quotes are
  no loss. A node whose `props` is no mapping, or a date that does not exist, no longer ends the check in a traceback
  (`wi-brain-merge-check-both-lows`).

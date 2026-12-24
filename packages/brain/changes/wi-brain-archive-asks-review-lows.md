section: Fixes

- The archive guard and the queue no longer miss a closing question in a long transcript whose last part a program
  drives (`claude -p`, an SDK run) when the owner wrote earlier in it: the end of the file alone looked like a
  session that asks no one. More of the file is now read until its end settles the answer. A broken character (half
  of an emoji) in a tool's id no longer makes the guard find nothing, and one in a question no longer empties the
  queue of every session's questions. A tool's or a record's name spelled with a JSON escape is read
  (`wi-brain-archive-asks-review-lows`).

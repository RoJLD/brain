section: Fixes

- The archive guard reads a long session's transcript inside its deadline. It holds one record in memory at a time and
  parses only those that may set or clear a question to the owner: a 433 MB transcript, four fifths of it copies of
  the requests sent to the model, takes 0.3 s instead of 13, and 3 s at worst, when its only owner's message is the
  first line. The question it finds is the one a read of the whole file finds
  (`wi-brain-archive-gate-transcript-scaling`).

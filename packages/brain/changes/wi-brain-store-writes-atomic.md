section: Fixes

- The writers of the graph, the journal, the decision log, the specs' answer tables and the records replace a file in
  one step: each emptied it before writing it, so a full disk, a kill or an interrupt there left half a file, whose
  content might be in no commit. The new text goes to a temporary file beside it, synced, then moved over it: cut
  anywhere, the old file is whole. It keeps its mode, its group and its line ends, and a symbolic link is written
  through. Where the file cannot be replaced, as on Windows while another program holds it open, and for a decision's
  record already there, it is written in place as before, and its old content put back if an error or an interrupt
  cuts that write (a kill still can leave half of it). A disk with no room for a second copy of the file now stops
  the write with an error, the old file whole (`wi-brain-store-writes-atomic`).

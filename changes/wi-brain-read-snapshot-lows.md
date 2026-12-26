section: Fixes

- A snapshot is not kept when a folder of the store could not be listed for an instant while it was built
  (`snapshots.listing`), and the one of a loaded store no longer has networkx's version in its file name: another
  version writes over it, and a store sealed since removes it (`wi-brain-read-snapshot-lows`).

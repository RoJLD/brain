section: Fixes

- A decision record that another program held for an instant (a Windows lock, an antivirus) comes back at the next read:
  its absence is said, never kept. The records' snapshot of an older engine is written over, and removed once the records
  are sealed (`wi-brain-records-locked-file`, `wi-brain-read-snapshot-lows`).

section: Changes

- An open low review finding no longer holds a merge once it is filed: leave its line open in the review's note and start
  its text with the item's id (`- low tests open: wi-x, ...`). `brain gate`, `brain merge-ready`, `brain ship`, the night queue and
  the green pull requests' alert go on; an open high or medium, and a low that names no item, still hold.
  `brain review stamp` says which lows are filed and which are not, which lines name a severity and are not read as
  findings, and when the note and the counts differ. No stamp, status or key changes shape
  (`wi-brain-mergeready-low-follow-up`).

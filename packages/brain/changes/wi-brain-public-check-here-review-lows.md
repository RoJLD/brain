section: Fixes

- The check `brain merge-ready` runs on a pull request's head reads as text the lines a merge itself adds to a file git
  calls binary; a comment of a `.gitattributes`, and the base's own `.gitattributes` over no new file, no longer refuse
  the PR as Git LFS (`wi-brain-public-check-here-review-lows`).

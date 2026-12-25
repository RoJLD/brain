section: Fixes

- The capture hook reads a `HEAD` that is a symbolic link (git's `core.preferSymlinkRefs`) as the branch it names: the
  commit lost its branch, and a push that printed nothing was dropped without a word. In a session's folder that is
  gone, a push no longer takes the commit of the checkout around it, another repository's
  (`wi-brain-writers-review-lows-2`).

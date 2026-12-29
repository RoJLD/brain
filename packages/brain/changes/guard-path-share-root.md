section: Fixes

- On Windows with Python 3.10, a PATH entry that is a network share's root (`\\host\share`) is searched for `git` and
  `gh` again: it was passed over as a folder with no drive.

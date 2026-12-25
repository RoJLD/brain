section: Fixes

- `brain tidy` keeps a submodule's folder that was moved by hand out of its clone: its `.git` file names a repository
  that is not there, so the changes in it may be nowhere else (`wi-brain-tidy-git-config-lows`).

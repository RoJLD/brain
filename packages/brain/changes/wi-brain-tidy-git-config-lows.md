section: Fixes

- `brain tidy` keeps a submodule's folder that was moved by hand out of its clone: its `.git` file names a repository
  that is not there, so the changes in it may be nowhere else. A repository whose `HEAD`, `index`, `packed-refs`,
  `shallow`, a ref or a file git reads in `info/` is a pipe, a device or a link is kept at once, git not run; a filter of your
  own `~/.gitconfig` written `python -m MODULE` takes no module lying in the found folder (Python 3.11 and later). A
  clone made by `git init --shared` goes as any other (`wi-brain-tidy-git-config-lows`).

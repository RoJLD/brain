section: Fixes

- `brain tidy` keeps a submodule's folder that was moved by hand out of its clone: its `.git` file names a repository
  that is not there, so the changes in it may be nowhere else. A repository in which a file git
  may read (`HEAD`, a ref, `info/attributes`...) is a pipe, a device, a link or far too big is kept at once, git not run; a filter of your
  own `~/.gitconfig` written `python -m MODULE` takes no module lying in the found folder (Python 3.11 and later). A
  clone made by `git init --shared` goes as any other (`wi-brain-tidy-git-config-lows`).

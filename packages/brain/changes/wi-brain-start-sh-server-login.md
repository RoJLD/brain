section: Fixes

- `start.sh` says that a server or a container takes a limited GitHub token before `gh`'s browser login, which gives the
  machine the whole account: in its plan, and again just before the browser opens, each time with the line to paste
  (`wi-brain-start-sh-server-login`).

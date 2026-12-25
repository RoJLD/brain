section: Fixes

- `brain launch`, for a GitHub token made for another owner, says which owner to make one for, instead of taking the
  machine's own repos out of its recipe; it never asks one token for two owners' repos, and a repo GitHub did not answer
  for is said, and may be a renamed one (`wi-brain-launch-servers-review-lows`).
- `brain launch --apply` writes the pre-push hook in the checkouts that are here while the clones wait for the GitHub
  login. Hooks switched off (`core.hooksPath` on `/dev/null`) and an older hook of the brain's in a shared folder are said
  as they are (`wi-brain-launch-servers-review-lows`).
- `brain prepush install` never writes through a hook that is a link, which changed a file outside the checkout: it says
  where the link leads and exits 1, and `brain launch` gives the gesture for one that leads nowhere. It finds the hooks
  folder with a git older than 2.31 (`wi-brain-launch-servers-review-lows`).
- `start.sh` refuses its own example, `--repo OWNER/REPO`, before anything runs, and its plan says when `gh` is missing with
  no home install (`wi-brain-launch-servers-review-lows`).

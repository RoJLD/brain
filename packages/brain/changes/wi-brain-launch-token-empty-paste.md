section: Fixes

- The line that `brain launch` and `preflight.sh` print for the GitHub token no longer opens a browser login to the
  whole account when the paste is empty: it asks again, showing nothing, until it gets a fine-grained token
  (`github_pat_`), then says which login is in place, read from GitHub's answer. A machine where that line showed a code
  or opened a browser page holds an account-wide login: paste a fine-grained token there
  ([`docs/launch.md`](docs/launch.md), « The GitHub token », `wi-brain-launch-token-empty-paste`).

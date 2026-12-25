section: Fixes

- `brain launch` says when the machine's GitHub token does not read one of the machine's own private repos, and names it
  as a gesture left (add it to the token's list on GitHub); a clone or a pull failed later. A repo renamed on GitHub is
  found by its new name, never counted as another's (`wi-brain-launch-token-covers`,
  `wi-brain-launch-token-review-lows`).

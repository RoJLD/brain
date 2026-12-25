section: Fixes

- The public check's stamp says which commits it read, and the merge gate takes it only when they hold every commit of
  the PR beyond its base. `brain check --public --history` reads the commits beyond the remote's default branch,
  pushed or not: on a head already pushed it read none and stamped it green all the same, and on a head `brain ship`
  had caught up it read the merge commit alone. A stamp that does not say its range no longer answers the gate, which
  runs the check itself. A finding in a commit pushed earlier now refuses the branch's next push too, and `brain gate`
  says to make the branch again without it. Two clones get no stamp, the check saying the way out: a shallow one (`git
  fetch --unshallow`), and one where the remote's default branch is unknown (`git remote set-branches --add origin
  main && git fetch origin`). When git does not answer about a stamp's base, that stamp does not count either: the gate
  runs the check itself (`wi-brain-public-stamp-says-its-range`).

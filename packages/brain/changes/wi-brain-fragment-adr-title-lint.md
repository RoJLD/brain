section: Fixes

- A changelog fragment that repeats a decision's title no longer reaches main to fail `brain check --public` there
  once the records merge (`wi-brain-fragment-adr-title-lint`). `installer/changelog.py check`, and so
  `release_check.py`, refuses a fragment line holding an ADR's title or id of the records, matched by
  `brain.privateids`' own function (the first 8 words of the title, case and punctuation ignored), whether the ADR is
  in the store or only in a worktree of the records repo whose PR has not merged; it names the ADR and asks for a
  rewording. `brain check --public` refuses the latter in a fragment as a `graph` finding, so the push guard stops the
  engine PR first. With no records store reachable (no `config.json`, the brain package not installed: CI, a
  stranger's clone) the check is skipped and a note says so (brain.fragmenttitles).

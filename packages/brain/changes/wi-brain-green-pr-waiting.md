section: Added

- `brain alerts` lists the green PRs no one merges in one alert (`green-prs`, source `green-pr`, `warn`): the open PRs of
  the registry's GitHub repos that have a checkout on this machine, whose checks are green, with no conflict and no
  review finding left open. The eight that have waited longest are named, each with how long it has waited, whose word
  it needs and the machine that merges the repo when it is another one; the others are counted. It opens once a PR has
  waited an hour. A PR whose review stamp is not on this machine is listed as « review: unknown on this machine », and a
  repo `gh` could not read is named with its last reading, never counted as nothing waiting. A repo is asked with one
  `gh pr list`, or two while GitHub computes its conflicts; not again for half an hour once read, at each pass while it
  cannot be; never with `--quick` (`wi-brain-green-pr-waiting`).

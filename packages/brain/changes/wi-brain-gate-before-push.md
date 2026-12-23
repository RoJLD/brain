section: Fixes

- `brain gate` sends a branch behind its base to merge it only when something asks for the merge: a conflict, a file
  both sides changed (`brain merge-ready` refuses such a head) or the push guard's rule on a merge resolved against an
  older base. A branch merely behind, on other files only, passes and is told so; what it had merged before is still
  checked. In the engine's repo, a new step, `contract`, makes the check its CI makes on a pull request: each public
  contract the branch changes and the `Contract:` line that resolves it, read in the commits, else in the open pull
  request's body. It reports and fails nothing: a missing line is in the verdict's second line, after what failed
  (`failed: none; to see: contract: ...`), where any passed step with something to tell now shows. `brain brief`
  names the gate as the step before each push (`wi-brain-gate-before-push`).

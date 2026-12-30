section: Fixes

- The secrets guard no longer refuses the commit of a conflicted merge for a line the merged branch already holds (a
  false positive published on `main`, met by every older branch that merges it). During a merge, a finding is dropped
  when its lines are, word for word, in the same file of a merged commit, with gitleaks and with the built-in scan; a
  private key is compared whole. A secret written in the resolution or in the branch's own files, anything under
  `machines/` and `memory/`, and a merge whose parents cannot be read stay refused; a commit that is no merge is judged
  as before (docs/guards.md, « Secrets in a merge »).

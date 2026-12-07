section: Added

- `brain boundary --staged` and the commit guard's `public:boundary` check (`wi-brain-staged-boundary-check`;
  docs/guards.md, « The boundary at the commit »): what the next commit records (the git index against HEAD, added
  and renamed files included, a repo with no commit yet too) is judged by `boundary.yaml`'s rules before the commit,
  where `brain check` read it only once committed. Refused: a staged file no rule classifies, a staged engine file
  that gains a denied term of `public.deny` against its HEAD version, two engine files with one target, and, when
  `boundary.yaml` is staged, its rules' errors; the rules come from the `boundary.yaml` the commit records. The guard
  runs it on a session's `git commit` in any checkout with a `boundary.yaml` (with what the call's `git add` and
  `commit -a` take from the working tree; override `BRAIN_GUARD_ALLOW=public:boundary`); in a terminal, one line in
  `.git/hooks/pre-commit`: `exec brain boundary --staged`.

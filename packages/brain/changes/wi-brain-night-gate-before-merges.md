section: Fixes

- The night's merge gate, before `night.merge` is turned on (`wi-brain-night-gate-before-merges`):
  - it runs its commands from `<BRAIN_HOME>` and the engine with `python -I`, never from the lot's folder, where a file
    of the lot could stand in for a module of the engine;
  - a PR is the lot's when its repo and its branch are those of the lot's worktree before the night's first session,
    never a fork's, and its head a commit of that branch made since then. The branch was read after the
    session, which could have switched to another's, and any commit the worktree had fetched passed. Queue a lot with
    its worktree on its branch: a PR from another branch is held;
  - with no merger declared in config.json (`merge.merger`, or the repo's `merge.repos` entry), it merges nothing;
  - the digest lists a PR that someone else merged, from another branch or while the gate ran, under « Merged by someone
    else », not among the night's own merges.

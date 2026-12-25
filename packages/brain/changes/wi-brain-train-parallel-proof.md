section: Changes

- `brain ship --run` tests faster (`wi-brain-train-parallel-proof`):
  - The full suite is not run again on a tree just tested whole. When a train's proof, or a PR's own checks, widened to
    every test module and passed, and the merge commit has that very tree, the batch is green by that proof and its
    line says so. A proof of a part of the suite, or another tree, runs the full suite as before. Each proof of the
    engine's trains had widened to the whole suite, which then ran once more.
  - Its test runs go on several processes when the brain's venv has pytest-xdist (`pip install pytest-xdist` there;
    without it, one process, said once): half the logical processors, 8 at most, taken from the machine's test pool
    (as few as half of them on a busy machine, and one when not even that is free within five minutes). The engine's
    suite takes 6 to 10 minutes on 8 processes of a 16-thread machine, by what else it runs, about 25 on one. A run red
    on several processes runs once more on one, in a worktree of its own, and that run decides.
  - Each step is written as it ends when the output goes to a file or a pipe, instead of all at the end. A reader that
    leaves (`| head`) no longer stops the merger between a merge and its record.

section: Added

- `brain tidy` also lists what an earlier removal left, and `--apply` clears it: the worktree folders git no longer knows,
  once nothing was written in them for 24 h and they hold no file, or only files that one merged commit has at the same
  path with the same content, or ignores while a command rebuilds them and no merged commit ever tracked them (any other file keeps the folder and is named); and a repository's loose objects, from 1,000,
  packed by `git maintenance run --task=loose-objects`, which drops nothing. On Windows a worktree that a process
  holds is kept whole and the holder named when Windows tells it, where git deleted its record and half its files; and the
  temp folders of Claude Code's sessions are swept there too, once the desktop app says the session is archived, or
  when they hold no file (`wi-brain-tidy-residues`).

section: Added

- Two machines no longer build the same item unseen, with claims on (config.json `coordination.claims`; nothing
  changes with claims off). A lot's first prompt claims the item its task names (the prompt hook, in the background:
  claimed, held by another worker, or not taken, said in one line at the next prompt or tool call after it), so a
  lot started from a hand-written brief holds its claim too;
  `gh pr create` (and `gh pr new`) is refused while another open PR of the repo adds a changelog fragment of the
  same item (the guard's `merges:same-item`, `gh api`'s POST on `.../pulls` included), and `brain merge-ready`
  blocks the later of two open PRs of one item (`same-item`, failing closed when the open PRs cannot be read).
  README, « The claim taken by the work's start » and « One item, one open PR »; docs/guards.md
  (`wi-brain-no-double-work`).

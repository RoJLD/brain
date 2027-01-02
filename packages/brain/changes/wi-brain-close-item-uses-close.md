section: Changes

- The `close-item` procedure starts its closing from `brain close ID --pr ... --write`, in a code block: one command ticks
  the item, writes the journal's line and removes the worktree, where the procedure asked for each by hand. `brain item
  close` and `brain journal add` stay for an item ticked before its merge or that no PR closes
  (`wi-brain-close-item-uses-close`).

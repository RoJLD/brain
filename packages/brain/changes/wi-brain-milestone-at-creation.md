section: Changes

- `brain item add` writes the milestone the signals suggest for a new open item as its proposal
  (`props.milestone_proposed`, `props.milestone_reason`), as it does its priority, where it only printed the command
  that keeps it. The item is attached to nothing: the owner validates with `brain milestone apply --only ID --write`,
  or gives another (`--set ID=MS`). A proposal or a milestone given at creation is kept, and an item no signal places
  is said to have none. Such a proposal is a guess from the item's first links: `brain milestone suggest --write` moves
  it to what the signals say now, and `brain milestone add --item ID` to the milestone asked for; a proposal that was
  given is still never touched.
- `brain milestone suggest` no longer takes a section number of one spec for the same number of another: a theme like
  `3.2` groups the items of one spec, and those with no spec among themselves; a word is one theme everywhere
  (`wi-brain-milestone-at-creation`).

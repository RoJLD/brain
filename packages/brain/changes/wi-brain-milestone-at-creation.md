section: Changes

- `brain item add` writes the milestone the signals suggest for a new open item as its proposal
  (`props.milestone_proposed`, `props.milestone_reason`), as it does its priority, where it only printed the command
  that keeps it. The item is attached to nothing: the owner validates with `brain milestone apply --only ID --write`,
  or gives another (`--set ID=MS`). A proposal or a milestone given at creation is kept, and an item no signal places
  is said to have none. Such a proposal is a guess from the item's first links: `brain milestone suggest --write` moves
  it to what the signals say now, or clears it when they say nothing any more, and `brain milestone add --item ID` moves
  it to the milestone asked for. `brain milestone apply --write` clears it without attaching anything once the item is
  placed or closed, or its milestone no longer pending. A proposal that was given is still never touched, and typing the
  same one again (`brain item set ID milestone_proposed=MS`) gives it.
- `brain milestone add`, run again once the owner chose something else than the creation, takes back the proposals of
  its first run.
- `brain milestone suggest` no longer takes a section number of one spec for the same number of another: a theme like
  `3.2` groups the items of one spec, and those with no spec among themselves; a word is one theme everywhere
  (`wi-brain-milestone-at-creation`).

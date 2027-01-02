section: Added

- The generated kanban shows, in « No milestone », the milestone proposed for an open item (`ms-x?`, from
  `props.milestone_proposed`), and the generated roadmap says for how many open items each pending milestone is
  proposed. A guess of the links whose milestone is no longer pending, or not there, is left out. A
  store with proposals has its two views stale until `research_graph kanban --write` runs once; a store without any
  keeps them byte for byte (`wi-brain-kanban-milestone-proposed`).

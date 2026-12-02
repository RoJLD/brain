section: Added

- Node aliases (`wi-brain-node-aliases`): a graph node's id is frozen once written and its other names go to
  `props.aliases`. `brain item alias add ID NAME...` writes them (a name another node answers to, case and separators
  folded, is refused); `brain item alias rm ID NAME` takes one away only once no node, edge or DDR names it. Every
  `brain item` command, `brain adr show` and `brain spec show` read an alias as its node's id with a note;
  `brain item set ID id=...` and `brain item add` of a name another node answers to are refused; `brain wave rename`
  writes the old id to `props.aliases` as well as `props.renamed_from`, and the wave plan resolves both.

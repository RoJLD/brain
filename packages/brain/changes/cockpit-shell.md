section: Added

- The cockpit's scope is any node of the scope tree: `p` opens the tree with each node's open items, decisions, alerts and
  cost added up, and the header's breadcrumb goes up. `brain scopes --counts` prints it
  (`wi-brain-tui-scope-selector`).
- Each panel of the cockpit has its own search bar, with tokens (`kind:decision`, `age:>7`, `-cat:keys`, `is:blocking`) and
  chips, kept from one launch to the next; `ctrl+p` searches every record of every panel. `--search PANEL:TEXT` sets one
  panel's (`wi-brain-tui-panel-search`).
- Saved views: `cockpit-views.yaml` beside config.json, opened from the palette or by `brain tui --view NAME`, and saved
  from the palette as a draft. `icebox` shows what was put aside and what would bring it back
  (`wi-brain-tui-saved-views`).
- `brain tui --brain PATH=PERSON` adds another brain you belong to in the selector, shown to read, with your grade there
  (`wi-brain-cockpit-multi-root`).
- A pack may name the cockpit's views its projects see first (`views:`), also listed by `brain workspace explain` and
  `brain resume` (`wi-brain-workspace-cockpit`).
- The cockpit says a tab whose read failed (`x`) or that was never probed (`-`), a master that drains, the processes
  whose parent ended, the age of each machine's last news, and a milestone's forecast dates on its card
  (`wi-brain-tui-states-rest`, `wi-brain-tui-layout-rest`).
- Each slow source of the cockpit has its own cadence, and the next launch shows the last measures at once
  (`wi-brain-tui-probe-cadence`, `wi-brain-tui-first-paint`).
- `brain status` prints the last audit, with its time, while nothing it depends on changed; `--fresh` measures it again. The
  stacks of a project are read together (`wi-brain-tui-first-paint`).

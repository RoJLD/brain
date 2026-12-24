section: Fixes

- `brain agenda --ics` keeps in the brain a store that is inside a confidential project's root, or a checkout its `repos:`
  or `production:` name, when only another project lists it, or when it is read from its own folder in a checkout whose
  top is another project or in a repository inside a linked worktree (a session's `brain today` and `brain agenda` leave
  such a folder of a personal project out too), and the items a confidential project keeps in another's store when that
  store is read from a copy the registry does not name, inside a registered checkout or not, or with a linked worktree's
  registry. It refuses, in every mode, a class floor that nothing reads: a key written twice, an
  empty `classes:`, a floor indented under another key, a scope tree or a registry `config.json` (or `BRAIN_SCOPES`)
  names and that is missing (`wi-brain-life-review-follow-ups`).
- `brain agenda --ics` no longer replaces a whole export with a partial one when a project or a store of the scope is
  not on this machine and tasks of that export are in no store here: exit 1, and the file stays. It names the tasks whose status a calendar has no word for, counts a
  task it keeps once, and says that the export before is still there after a failed write, an unknown scope or an
  unreadable registry too, and refuses a store whose nodes folder cannot be listed where it read no task there
  (`wi-brain-life-review-follow-ups`).
- In an agent's session, a folder under a root that a personal project shares with another is left out whatever their
  names; a project that shares one store with a host keeps the tasks of its own stores; a goal or a task that depends on
  an item another project keeps there (`backlog:`) is no longer said stuck once that item can move or is done; the
  cockpit's project selector counts the
  tasks the Agenda tab shows (`wi-brain-life-review-follow-ups`).
- `brain agenda --review` says that an inbox folder cannot be read (`inbox.state` `unread` in `--json`) where it said the
  inbox was empty (`wi-brain-life-review-follow-ups`).

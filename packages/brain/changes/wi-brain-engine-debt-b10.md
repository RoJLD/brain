section: Changes

- The token ledger's scanner (`brain.usage`) runs in steps, every one of its functions at complexity 15 or under:
  `commands` 27 -> 6, `Scan._use` 26 -> 8 (a shell call and another tool's apart), `Scan.row` 23 -> 13 (the brief
  read from the first prompt in `brief_of`), `phase_of` 21 -> 6 (one call's phase in `use_phase`), `Scan._flush` 20
  -> 10 (a priced message, a context reload and the session's start apart), `Scan._user` 20 -> 15 (the owner's prompt
  apart), `Scan._assistant` 19 -> 11 (a new message priced apart). The shell readers (`commands`, `phase_of` and their
  patterns) move to the new `brain.usage_shell`; `usage.commands` and `usage.phase_of` stay, the same objects
  (`usage.py` 986 -> 939 lines). `brain record backfill`'s `run` 65 -> 8 (a run's state and its steps), every
  function of `brain.backfill` at 12 or under. The behaviour is unchanged: the ledger rows of 930 sessions, and the
  phase and programs of every tool call they hold, are byte-identical before and after; so is every AR and SR
  `brain record backfill --update` would write from them (11,342 ARs, run back to back with git's lookups given the
  time they need), but for a session live during the runs, whose three actions its hooks recorded in between
  (`wi-brain-engine-debt`, batch 10).
- Tests no longer fail under a loaded machine (the suite under `-n 8`): the code index's stand-in server is given a
  deadline it meets when it answers (`test_cbm`), guard.sh's pre-filter a deadline against a hang rather than a
  measure (`test_no_agent_decrypt`, `test_guards`), the new brain's harness its own pytest (none of the running
  worker's settings, its temp folder under the test's, a deadline against a hang: `test_project_templates`), the
  stand-in servers of the code index and of xerj write their state file atomically (a server killed at its deadline
  left a torn file: `test_xerj`, `test_cbm`); the YAML
  memo's capacity is tested in research-graph's own suite, where it is the checkout's, not in brain's, where a venv
  may hold the pinned research-graph (`test_graphsplit`).

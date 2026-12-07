section: Changes

- `brain.cost`'s complexity hotspots run in steps, every function of `brain.cost` at complexity 15 or under:
  `_render_table` 36 -> 2 (one renderer per table shape), `actual` 33 -> 7, `target_of` 30 -> 2 (an item's target
  and a brief's apart), `Ledger.__init__` 29 -> 4, `report` 28 -> 7, `items_of` 21 -> 11, `_similar` 20 -> 5,
  `review` 19 -> 8, `audit` 19 -> 9, `render_audit` 17 -> 9, `explain` 17 -> 2; `brain cost`'s command
  (`cmd_cost` 35 -> 3) one step per subcommand; `brain.links`' `hook_scripts` 24 -> 7, `cases` 20 -> 7 and
  `testpaths` 16 -> 8. `brain usage`'s report text moves to the new `brain.usage_text`, the tables' constants to
  `brain.usage_tables` (`brain.cost` keeps every name as the same object; 951 lines, under 1000). The behaviour is
  unchanged: every `brain usage --by` report (JSON and text), every estimate, review and audit, and the
  `brain cost` command's output are byte-identical before and after on a frozen ledger of 830 sessions, as are the
  Hook scripts, test cases and testpaths of every registered repo (`wi-brain-engine-debt`, batch 9).

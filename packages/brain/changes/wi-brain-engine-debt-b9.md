section: Changes

- `brain.cost`'s complexity hotspots run in steps, every one of its defs at complexity 15 or under: `_render_table`
  36 -> 4 (one renderer per table shape), `actual` 33 -> 9, `target_of` 30 -> 2 (an item's target and a brief's
  apart), `Ledger.__init__` 29 -> 7, `report` 28 -> 11, `items_of` 21 -> 12, `_similar` 20 -> 7, `review` 19 -> 8,
  `audit` 19 -> 13, `render_audit` 17 -> 12, `explain` 17 -> 2; `brain cost`'s command (`cmd_cost` 35 -> 3) one step
  per subcommand; `brain.links`' `hook_scripts` 24 -> 10, `cases` 20 -> 9 and `testpaths` 16 -> 11. `brain usage`'s
  report text moves to the new `brain.usage_text`, the tables' constants to `brain.usage_tables` (`brain.cost` keeps
  every public name as the same object, `render_report` and `sources_line` among them; 951 lines, under 1000). The behaviour is unchanged: every `brain usage --by` report
  (JSON and text), every estimate, review and audit, and the `brain cost` command's output are byte-identical before
  and after on a frozen ledger of 830 sessions and frozen stores, as are the Hook scripts, test cases and testpaths of
  every registered repo (`wi-brain-engine-debt`, batch 9).

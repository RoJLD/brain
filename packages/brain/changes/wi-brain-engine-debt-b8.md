section: Changes

- `brain.forecast` (1561 lines) is split by its steps into `brain.forecast_settings` (the method's constants and
  settings), `brain.forecast_inputs` (the model's inputs), `brain.forecast_sim` (the futures and the event queue),
  `brain.forecast_summary` (the result) and `brain.forecast_text` (the text, the critical chains, the status line);
  `brain.forecast` keeps every name as the same object, the saved files and the entry points (274 lines). Its
  complexity hotspots run in steps, every function of the six modules at complexity 15 or under: `gather` 69 -> 8,
  `simulate` 68 -> 6, `render` 47 -> 3, `_schedule` 28 -> 2 (its event queue a class), `waiting` 24 -> 11,
  `capacity` 20 -> 8, `calibration` 18 -> 7, `flow` 17 -> 10. The behaviour is unchanged: the model, the JSON, the text, the critical chains, the
  status line and the queue's slips are byte-identical before and after on the registered stores and on 150 random
  models with gates, DDRs, actions, deferred items and several milestones (`wi-brain-engine-debt`, batch 8).

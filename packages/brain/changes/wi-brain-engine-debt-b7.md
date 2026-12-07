section: Changes

- Three complexity hotspots outside the inventory are split into steps, every new one at complexity 15 or under,
  the behaviour unchanged: `links.derive` (114 -> 8: the docs and their sections, the units' tests, the Test nodes,
  the tested_by edges, the workflows and their steps), `forecast.summarize` (96 -> 8: per item, milestone, loose
  items and backlog, the gates, the deferred work, the capacity, the error and the scope) and `cost.table_of` (88 ->
  5: one builder per `brain usage --by` dimension, those that read the ledger's rows alone moved to the new
  `brain.usage_tables`, which keeps `cost.py` under 1000 lines); the generated links of a store and of another repo,
  every `--by` table and the forecast's JSON are byte-identical before and after (`wi-brain-engine-debt`, batch 7).

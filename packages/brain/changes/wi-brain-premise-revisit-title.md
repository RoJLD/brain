section: Fixes

- The premise evaluator no longer files a revisit question whose title breaks the DDR schema
  (`wi-brain-premise-revisit-title`): a long source and target made a title over the schema's 100 characters, and the
  DDR failed `brain record check` and `brain views --pr` on the brain that filed it. The title is cut at 100 (an
  ellipsis), the full trigger kept in the question and the context; a test keeps the cap equal to the schema's.

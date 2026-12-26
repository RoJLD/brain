section: Fixes

- `brain forecast --scope`: a project with fewer than three finished items of its own takes its estimates from the
  scope's finished items, so a young project's items are dated instead of « no estimate »; their `basis` reads
  `scope:<basis>`. A project with a history of its own keeps its own estimates.

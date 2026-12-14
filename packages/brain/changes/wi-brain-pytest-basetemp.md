section: Fixes

- pytest's runs no longer pile up in a shared `/tmp` (`wi-brain-pytest-basetemp`): when pytest would write there
  (no `TMPDIR`, or `TMPDIR=/tmp`), `brain test` and the engine suite's conftest set its temp root
  (`PYTEST_DEBUG_TEMPROOT`) to `~/.cache/brain-tmp/pytest`, where pytest keeps its numbering, locks and last three
  runs; `--basetemp`, `PYTEST_DEBUG_TEMPROOT` and `BRAIN_TEST_ROOT` win. `brain tidy` lists the runs left in
  `/tmp/pytest-of-<user>` (a killed run keeps its lock and stays for days; one held ~300 000 files) and `--apply`
  removes those idle for 48 h that no process holds, a run whose `.lock` names a live process kept.

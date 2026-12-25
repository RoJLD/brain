section: Added

- `python -m brain.perfmachine [--day YYYY-MM-DD | --since 7d] [--host HOST] [--top N] [--json]` says what ran when the
  machine was at its highest (`wi-brain-perf-machine-join`, docs/performance.md): the samples of `brain sample --tick`
  joined by time with the exec, events, guards and token ledgers. Each peak of CPU and of committed memory gets a
  one-line label of what ran (suites, sessions, brain commands, other programs): by share for the CPU, by what grew
  against its usual, in GiB, for the memory; « mostly unattributed » when more of it is in no named owner than in all of
  them. With it come the brain runs alive, the sessions, the guard's decisions and the tokens of its hours.
- It also tells load from code for each slow command of the period: its runs on a busy machine (70 % of CPU or more, by
  the samples) against the quiet ones of the same version, and the quiet median against an earlier version's; the runs
  no sample covers are told by `brain perf --engine`'s split, and marked. A missing ledger, or a day of it, a gap
  between samples and a token ledger last written before the peak are said, never shown as 0.

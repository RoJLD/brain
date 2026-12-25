section: Fixes

- A dead reference in an old entry of a decision log is no longer a P0 of `brain audit`, and the scout no longer blocks
  a change on it: an entry is never rewritten, so a change that moved a file an old decision names could not pass. The
  finding stays, as info. It covers the dated entries of the logs a project declares (`decisions:` in `projects.yaml`,
  else `notes/decisions.md`): a `##` heading that starts with a day, or with `ADR-n` or `SDR-n` and holds one; and the
  files `adr-<day>...md` and `sdr-<day>...md` of a log's own folder: not a log's preamble, nor any other page. A dead
  reference that a change itself writes in an entry still blocks it, unless the file was there before the change.
  Ruleset 15 (`wi-brain-scout-dead-ref-append-only`).

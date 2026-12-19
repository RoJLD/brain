section: Fixes

- Under config.json `guards.refuse_token_read`, the Read and Grep hook (`tokenguard.sh`) no longer lets through, without
  asking the full check, a Grep of the brain's home by its 8.3 name or by a junction followed by a dot segment or a
  doubled separator, one whose working folder is such a junction or short name, and one of the folder that holds the
  file `BRAIN_IPC_TOKEN_FILE` names: it compares the files themselves, where it only looked for names. An ordinary Read or
  Grep still starts no Python; outside Windows, one whose path holds a `..` now does
  (`wi-brain-tokenguard-prefilter-gaps`).

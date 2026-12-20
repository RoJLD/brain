section: Fixes

- Under config.json `guards.refuse_token_read`, the Read and Grep hook (`tokenguard.sh`) no longer lets through, without
  asking the full check, a Grep of the brain's home by its 8.3 name or by a junction followed by a dot segment or a
  doubled separator, one whose working folder is such a junction or short name, one of the folder that holds the
  file `BRAIN_IPC_TOKEN_FILE` names, and one of a folder of the home above it, reached through a link, a drive letter
  mapped to a folder or not: it compares the files themselves, where it only looked for names. An ordinary Read or Grep
  still starts no Python, also when the home's `ipc` folder is a link to a folder of the home or, outside Windows, when
  the token's file is one; on Windows, a Grep of any folder now starts it when that file is a link, and outside Windows
  a call whose path holds a `..` does (`wi-brain-tokenguard-prefilter-gaps`).

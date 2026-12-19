section: Fixes

- Under `guards.refuse_token_read: true`, a `Grep` or a `Read` that the token check refuses no longer passes unjudged
  because of how it is spelled: `tokenguard.sh` now asks the file system whether the path, or the cwd of a `Grep`
  without one, is the brain's home, the token's folder or the folder of the file `BRAIN_IPC_TOKEN_FILE` names, or, with
  that variable, any folder of the home (an 8.3 name, a junction followed by `\.` or a doubled separator, a working
  folder that is a link). An ordinary `Read` or `Grep` still starts no Python (`wi-brain-tokenguard-prefilter-gaps`).

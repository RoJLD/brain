section: Fixes

- The guards read a tool's own path as Claude Code opens it: trimmed of the spaces at either end, `~` and `~/x` in
  the user's folder, no variable expanded, and on Windows Git Bash's `/c/x` as `C:/x`, in the call's working folder
  too. Under config.json
  `guards.refuse_token_read`, a Read, Grep, Edit or Write of the machine's token written `/c/...`, or with a space
  before it, no longer passes the check, and the Read and Grep hook (`tokenguard.sh`) starts the full check for such
  a spelling; an edit of a production checkout, of the usage override or the chain roots' file, or of the locked
  floor's config.json is refused by these spellings too, and the production guard no longer reads a `$` in an
  edit's path as a variable (it let `src/$x.py` through). An ordinary Read or Grep still starts no Python
  (`wi-brain-tokenguard-git-bash-tool-paths`).

section: Fixes

- The commit guard and `brain check --public` tell a secret's name from a secret by its shape: `secret:
  "hub-notebook-vapid"`, `token_file: secrets/ntfy-topic.json` or `token_env: LAB_PHONE_NTFY_TOPIC` passes, words in one
  case that a separator joins, that can be said and that say what they name (the last is a secret's noun, or one is and
  a file's extension ends them). A run that mixes digits or cases, more than four digits, a key behind its own prefix (`webhook-secret-...`), words that name nothing
  (a passphrase) and any value on a line that speaks of a password stay refused
  (`wi-brain-secretscan-flags-secret-names`).

section: Added

- `brain secrets status|seal|env|import|reseal`: the apps' secrets sealed in the vault, one age file per secret with
  its manifest, in two scopes (machine: `$BRAIN_HOME/vault/secrets`, sealed to this machine's device key and the
  recovery key; shared: the brain's `secrets/`, sealed to every device key and the recovery key, carried by git).
  `env` opens the names a launcher asks with this machine's device key and prints them as JSON on a pipe (a console
  is refused), each opening logged in `$BRAIN_HOME/vault/opens.jsonl` without its value; the guard refuses it in an
  agent's tool call. `import` (the old plain files into the vault) and `reseal --apply` are the owner's. A stack's
  `secrets: {VAR: name}` is opened by `brain up` into its start only. A `systemd-creds` keystore for a Linux without a
  desktop keyring (TPM2-bound when the machine has one), chosen by `BRAIN_KEYSTORE`. docs/vault.md « The apps'
  secrets » (`wi-brain-hub-bus-install-secrets-service`).

section: Fixes

- A machine's key is read in the keystore it was created in (`device.json`, `stream/key.json`), whatever was installed
  or is running since; `secret-tool` on a server with no Secret Service is no longer taken for a desktop.
- On Linux, a key that is there but does not open (a TPM2 cleared, a keyring locked or not answering) is said so by
  `brain vault status`, `brain health vault`, the canary, `brain secrets env` and `brain msg`. It was read as "no
  key", and `brain vault device init` could create another one over it.
- `brain msg key init --rotate` that stops midway puts the keystore back as it was: run again, it lost the key the
  other machines still seal to. A failed `brain vault device init` says when the keystore could not be put back.
- `brain uninstall --purge` holds the vault's folder while it holds this machine's keys (`systemd-creds`) and
  `keystore` is not confirmed: it removed the keys it said it held.
- The guard refuses `systemd-creds decrypt` in an agent's session, as the other keystores' readers (T05).
- The Python `keyring` package is no longer taken by itself on a Linux where no desktop's keyring is behind it, nor
  through its own backend to a Secret Service that has no keyring to write to (gnome-keyring on a server).

section: Fixes

- A machine's key is read in the keystore it was created in (`device.json`, `stream/key.json`), whatever was installed
  or is running since; `secret-tool` on a server with no Secret Service is no longer taken for a desktop.
- A key that is there but does not open (a TPM2 cleared, a keyring locked or not answering) is said so by
  `brain vault status`, `brain health vault`, the canary, `brain secrets env` and `brain msg`. It was read as "no
  key", and `brain vault device init` could create another one over it.

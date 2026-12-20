section: Added

- A Linux without a desktop keyring chooses its keystore by itself, with no variable to set: `systemd-creds` when
  systemd is 256 or later and can use a TPM2, for `brain vault device init` and `brain msg key init` alike.
  `brain vault status` names the keystore it took, why, and what seals the device key; `BRAIN_KEYSTORE` stays an
  override. Without a TPM2 nothing is chosen, and the message says what the owner may do: systemd falls back on its host
  key, a file of the same disk, without a word, so the brain reads each new entry's header and refuses one made
  without the chip (docs/vault.md, « The keystore is chosen by itself »). Going back to 0.12.0 on such a machine needs
  `BRAIN_KEYSTORE=systemd-creds`.

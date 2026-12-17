section: Added

- `brain vault reseal --pq [--key NAME=age1pq1...] [--apply]` moves every key of the vault to post-quantum in one sitting
  (`brain.vaultmove`, docs/vault.md « Every key to post-quantum: one sitting », `wi-brain-vault-pq-recipients`). age
  refuses classic and post-quantum keys in one file, and since 1.4 a plain `age-keygen` makes post-quantum ones: one new
  key beside the old ones stopped every seal. The plan reads only; `--apply`, in the owner's own terminal, makes this
  machine's new device key, takes the new paper recovery key typed from its paper, tries the new keys together, declares
  them in `config.json` in one write, runs the canary and the drill, then seals every sealed file and app secret again.
  A run cut short is finished by the same command; no key is deleted before `brain vault device forget-previous`.
- A vault's keys are all classic or all post-quantum. `brain vault seal`, `brain secrets seal`, the spool and the
  re-seals refuse a mix before anything is written and name the key to change; `brain vault recipient add` refuses the
  key that would make one, `brain check --all` a `config.json` that holds one. `brain vault device init` makes a key of
  the vault's class on every age.
- `brain health vault` and `brain vault status` warn when age 1.4 or later meets a classic vault, and when an age before
  1.3 meets a post-quantum one. `brain vault status --json` gains `age_version`, `key_class` and `mixed`.

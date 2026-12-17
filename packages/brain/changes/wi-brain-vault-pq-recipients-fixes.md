section: Fixes

- `brain vault reseal --apply` and `brain secrets reseal --apply` replace an old copy only once the new one opened with
  this machine's key to the same content. `brain secrets reseal --apply` keeps a secret's recovery key until the new one
  was drilled, as `brain vault reseal` did. A locked file or a full disk is that file's error, the others go on.
- `brain vault canary` opens this machine's canary with its previous key until `config.json` declares the new one: a
  rotation waiting for its pull request no longer turns `brain health vault` red.
- `brain vault device forget-previous` waits for the apps' secrets too: it deleted the only local key of those not
  sealed again yet; the steps printed by a rotation name `brain secrets reseal --apply`. A rotation or a `forget-previous` killed midway is finished by running it again.

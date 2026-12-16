section: Fixes

- `brain vault reseal --apply` and `brain secrets reseal --apply` replace an old copy only once the new one opened with
  this machine's key to the same content. `brain secrets reseal --apply` keeps a secret's recovery key until the new one
  was drilled, as `brain vault reseal` did.
- `brain vault device forget-previous` waits for the apps' secrets too: it deleted the only local key of those not
  sealed again yet. A rotation or a `forget-previous` killed midway is finished by running it again.

section: Added

- `brain blob` keeps big files (videos, books, datasets) out of git: `put` scans a file, seals it through `brain vault`
  and sends it to a folder on another disk, git holds a small pointer, `get` brings the file back checked by its sha256
  (the owner's own terminal only), `send`, `status`, `verify` and `free` look after the copies. A store takes part by the
  new `storage` key of its `classes.stores` entry, with the place named in `storage.remotes`; `brain check` reads each
  pointer against the copies it can see ([docs/blob.md](docs/blob.md); `wi-brain-blob-store`).
- `brain vault` waits longer for age and gpg on a big file: five minutes, plus one second per 5 MB.

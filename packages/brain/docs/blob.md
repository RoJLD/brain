# Big files: the sealed object store

`brain blob` (`brain.blob`, wi-brain-blob-store) keeps a video, a book or a dataset out of git. Git holds a **pointer** of
a few lines; the bytes go, sealed, to a folder on another disk. Your own file is never moved nor deleted: the store is
its second copy.

## Declare it

In `config.json` (a reviewed change, owner-only):

```json
"storage": {"remotes": {"nas": {"path": "/mnt/nas/brain-blobs", "hosts": {"box1": "N:\\brain-blobs"}}}},
"classes": {"stores": {"videos": {"class": "private", "paths": ["~/Videos/clips"],
                                  "storage": {"v": 1, "backend": "sealed", "remote": "nas"}}}}
```

- A **remote** is a folder of its own: a mounted share, a NAS. `hosts` gives its path on a machine where it differs. The
  first send writes `.brain-blob.json` in it. A folder that lost this mark is an unmounted share, never an empty store;
  a folder that holds something else is refused.
- A folder that a tool synchronises later (Syncthing, a cloud drive) is a weak remote: the brain sees the copy on this
  disk, not on the other.
- The store's **class** bounds it: every object is sealed, and a `resident` or `secret` store is refused. The vault needs
  its two recipients ([vault.md](vault.md)).

## Commands

```text
brain blob put STORE FILE... [--pointer PATH] [--replace] [--json]
brain blob send [--json]
brain blob get POINTER [--out PATH] [--identity FILE|-]
brain blob status [--json]
brain blob verify
brain blob free [--apply]
```

- **put** scans the file for a secret's shape (a hit refuses it and names the line), seals it into `$BRAIN_HOME/blob`,
  sends it, and writes `blobs/<store>/<file>.blob.yaml`: commit it. A binary, or a text over 64 MB, is recorded
  `unscanned`, never clean. The same file put twice is sealed once. A file that changes meanwhile is refused.
- **send** sends what waits, for a remote that was away. An object counts as sent once its copy was read back with the
  right sha256; its manifest is written last, so a copy cut short is never taken for an object.
- **get** brings the file back and checks its sha256 before it takes its name, never over an existing file. It decrypts:
  it refuses to run in an agent session, and needs a machine whose key was a recipient, or the recovery key
  (`--identity -`).
- **verify** reads every copy whole, here and on the remote. `brain check` is the quick one: it reads each pointer in git
  against the manifests it can see. A missing object is an error when the remote answers, a warning when it does not; an
  object whose only sealed copy is on this machine is a warning.
- **free** gives back the room of the sealed copies here, once the remote's was read whole. Without `--apply` it prints
  the plan.

Everything runs by hand: no scheduled task.

## What is kept, and who can read it

- An object's name is the sha256 of the file in clear. Whoever reads the remote can tell that a file they already have is
  there, and sees sizes, dates, stores' names and recipients' fingerprints; never a file's name nor its content.
- The pointer, in git, does hold the file's name.
- Nothing is deleted on the remote: a new version is a new object, the pointer's history in git keeps the older ones.
- After a key is removed or rotated, `brain blob put` the file again: it is sealed to the current recipients. `brain vault
  reseal` does not rewrite these objects, so keep the older key as long as they live.
- Two copies in one house do not survive a fire: a remote elsewhere is the owner's choice.

## Files

| Path | What |
|---|---|
| `config.json` `storage.remotes` | the places, named once |
| `config.json` `classes.stores.<store>.storage` | `v` 1, `backend` (`git` by default, `sealed`), `remote` |
| `blobs/<store>/<file>.blob.yaml` | the pointer, in git |
| `$BRAIN_HOME/blob/blob.json` | this machine's index: each object's name, size, scan, when sent |
| `$BRAIN_HOME/blob/<store>/<aa>/<sha256>.age` | the sealed copy here, its manifest beside it (`.age.json`) |
| `<remote>/<store>/<aa>/<sha256>.age` | the object, its manifest beside it |

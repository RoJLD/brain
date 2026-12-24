section: Added

- The releasers' public keys are published at the root of the repository, `allowed_signers` (the releasing brain's
  file, copied as is), with a `SECURITY.md`: how to report a vulnerability, how a stranger verifies a release tag with
  that file (`git verify-tag`, or `ssh-keygen -Y verify` alone) and why from a copy kept outside the clone, how a key
  change is announced and chained through the tags. Where no key can verify a tag (no releaser in `members.yaml`, no
  `allowed_signers` beside `config.json`), the « not verified » line of the installer and of `brain update` now
  points at `SECURITY.md`; neither reads the file the tag itself carries. The file holds two keys:
  `SHA256:cN3wUb2pr3nIc51eO5eeUxvB8wrMf+LVbtvrRmAH1Bs`, which signed v0.3.2 to v0.12.0, and
  `SHA256:nPkYdkQuq2+rlLXe/6c5nSZEBkLAeS/7uQr4Z5UqFzs`, which signed v0.12.1 before any release carried it
  (`SECURITY.md`, « When a key changes », says what to check instead). Tests verify the real v0.12.0 and v0.12.1 tags
  against the published file, fetched alone as `brain update` and the installer fetch them.

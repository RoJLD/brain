# Security policy

## Supported versions

Before 1.0, only the latest release is supported. A fix ships in the next release; one that cannot wait ships as a
patch of the latest release line ([`docs/release.md`](docs/release.md), « The version policy »). Upgrade with
`brain update`.

## Reporting a vulnerability

A vulnerability is, for instance, a guard that lets through what it should refuse, a secret that could leak, or a tag
that installs without its check.

- Never describe it in a public issue, a pull request or a discussion.
- Open an issue that says only that you have a security report, without its details. The owner answers there with a
  private channel, where you send the version (`brain --version`), the platform and the steps to reproduce it.
- If this repository's Security tab offers « Report a vulnerability », use it instead: the report stays private from
  its first line.

Questions and ideas that are not vulnerabilities go to the repository's Discussions.

## Verifying a release

Every release tag from v0.3.2 on is signed with an SSH ed25519 key of the releaser (v0.3.1 and older are not signed).
The public halves of the release keys are in [`allowed_signers`](allowed_signers), at the root of this repository:
the releasing brain's own file, copied as is (`brain identity allowed-signers` generates it from the people who hold
the `releaser` role, [`packages/brain/docs/identity.md`](packages/brain/docs/identity.md), « Signed releases »). Its
first line is that generator's header: it speaks of the releasing brain's `members.yaml`, not of this repository, where
the file changes only when the owner copies it again (« When a key changes »). Each key is valid for the namespace
`git` only. Today the file holds two keys. Their fingerprints, in the file's order:

```text
SHA256:cN3wUb2pr3nIc51eO5eeUxvB8wrMf+LVbtvrRmAH1Bs
SHA256:nPkYdkQuq2+rlLXe/6c5nSZEBkLAeS/7uQr4Z5UqFzs
```

The first signed every tag from v0.3.2 to v0.12.0, the second signed v0.12.1 (« When a key changes » says what is
particular to it).

This page sits in the same repository as the file, so it is no second source: it says what to compare.

A file read from the repository you are checking proves nothing on its own: whoever could push a forged tag could push
a forged file too. Take it once, compare both fingerprints with a copy you got another way (one you kept from an
earlier release, or one held by someone you trust), keep your copy outside the clone, and verify every later tag
against your copy, never against the file that tag carries.

In Git Bash (Git for Windows ships it) or any POSIX shell, with git 2.34 or later and OpenSSH 8.2 or later:

```bash
git clone https://github.com/RoJLD/brain.git && cd brain
cp allowed_signers ~/brain-allowed_signers                                   # once; then keep this copy
awk '!/^#/ {print $3, $4}' ~/brain-allowed_signers | ssh-keygen -lf -        # SHA256:cN3w..., then SHA256:nPkY...

git -c gpg.ssh.allowedSignersFile="$HOME/brain-allowed_signers" -c gpg.ssh.program=ssh-keygen \
    verify-tag v0.12.0                     # Good "git" signature for <principal> with ED25519 key SHA256:cN3w...
git cat-file tag v0.12.0 | head -3        # object <commit>, type commit, tag v0.12.0
git rev-parse 'v0.12.0^{commit}'          # the commit the signature covers: install that one
```

`gpg.ssh.program=ssh-keygen` keeps git from using a signing program your own config may name, which may not verify.
The signature covers the tag object, not the ref's name: check that its third line names the tag you asked for, or
an older release's signed tag pushed under a new name would verify too.

Without `git verify-tag`, `ssh-keygen` alone verifies the same tag (OpenSSH 8.1 or later; `-I` takes the principal,
the first word of the file's line); check the tag object's third line the same way:

```bash
git cat-file tag v0.12.0 > tag
sed '/^-----BEGIN SSH SIGNATURE-----$/,$d' tag > payload
sed -n '/^-----BEGIN SSH SIGNATURE-----$/,$p' tag > tag.sig
principal=$(awk '!/^#/ {print $1; exit}' ~/brain-allowed_signers)
ssh-keygen -Y verify -f ~/brain-allowed_signers -I "$principal" -n git -s tag.sig < payload
head -3 payload                            # object <commit>, type commit, tag v0.12.0
```

With a brain of your own whose `members.yaml` gives nobody the `releaser` role (a brain that names releasers verifies
with their keys and never reads this file), copy the file beside its `config.json`, as `allowed_signers`: the installer
(`packages/brain/installer/install.ps1`) and `brain update` then verify each tag before they install it and say
`verify   vX.Y.Z: signed by <principal>`, and `"engine": {"verify_tags": true}` in `config.json` makes them refuse a tag
that does not verify. From 0.9.0 on they also install the dependencies by hash, from the lock of the commit the
signature verified ([`docs/install.md`](docs/install.md), « Upgrade, uninstall »).

## When a key changes

A release key changes only by a pull request to `allowed_signers`, announced publicly with the new key's fingerprint:
in the changelog of the release it concerns and in the repository's Discussions.

- **A planned change** (a key added or rotated) ships first in a release signed by a key your copy already holds, whose
  `allowed_signers` holds the new key too. Verify that tag with your copy, then take the file it carries, and only
  from such a tag: `git show vX.Y.Z:allowed_signers > ~/brain-allowed_signers`. The chain of tags vouches for the new
  key; the announcement only tells you to look.
- **The second key did not arrive that way.** v0.12.1 is signed with `SHA256:nPkY...`, and no release had carried that
  key before: no release up to v0.12.1 holds an `allowed_signers` at all, and v0.12.1's changelog does not name the
  key. So no tag signed with the first key vouches for the second one. What you can check instead: the
  `allowed_signers` of this repository's `main` branch holds both keys, with the two fingerprints written above
  (« Verifying a release »); compare both with a source outside this repository before you trust them.
- **A key lost, revoked or compromised** cannot vouch for its successor: it is announced at once, not with the next
  release. Such an announcement is only as safe as the account that makes it: compare the new fingerprint with a
  source outside this repository before you trust it.

Until then, treat a tag that does not verify against your copy as forged. `git log -p -- allowed_signers` shows every
key the file ever held.

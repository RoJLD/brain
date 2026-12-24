# Runbook: identity, members and signed answers

Who belongs to a brain, and proof that the owner gave an answer that only the owner may give. A brain in files and
git has no server to log in to: what it needs is **signatures**, not sessions. This is the standalone identity:
signing keys first. Passkeys (WebAuthn), short tokens for agents and an OIDC issuer come once a brain server exists.

Three rules hold everywhere:

- **public keys only** in the brain: `members.yaml` holds public halves, and `brain check` refuses a line that matches
  a private key;
- **the engine never signs**: it never generates, reads, stores or prints a private key, and never names one to a
  tool. It only verifies, with `ssh-keygen -Y verify` and the public keys of `members.yaml` (`brain.sshsig`);
- **nothing is refused by default**: without `members.yaml` nothing is checked; with it, the findings are warnings
  until the owner sets `identity.require_signed: true` in `config.json`.

## members.yaml

At the brain's root, beside `config.json`; its schema is `src/brain/schemas/members.schema.json` (version `v: 1`,
read tolerantly like every format: [formats.md](formats.md)). The vocabulary is the one of an identity provider:
Person, Account, Organization, Membership.

```yaml
v: 1
class: confidential
people:
  - person_id: ada                 # stable: never reused, never renamed (a signature names it)
    name: Ada
    keys:
      signing:                     # SSH ed25519 public keys, one per machine or hardware key
        - {key: "ssh-ed25519 AAAAC3Nz... ada@laptop", machine: laptop, since: 2026-11-10}
      encryption:                  # age recipients (brain vault)
        - {key: age1..., machine: laptop}
accounts:                          # linked by proof on both sides, never by an e-mail address alone
  - {person_id: ada, provider: github, subject: ada-example}
organizations:
  - {id: acme, name: Acme, kind: tenant}
memberships:
  - {person_id: ada, roles: [owner, decider]}          # the whole brain
  - {person_id: ada, project: demo, roles: [decider]}  # one project of the registry
  - {person_id: ada, tenant: acme, roles: [member]}    # a hosted tenant
```

- `decider` is the role whose keys verify an owner-decides answer: on the whole brain, or on the project the DDR
  belongs to. `releaser`, on the whole brain, is the role whose keys verify a release tag of the engine (« Signed
  releases » below). `owner`, `member` and `viewer` are read by later checks.
- `since` on a signing key: answers recorded before the earliest `since` of the deciders' keys need no signature (the
  past is not re-signed). A key without `since` asks a signature of every owner-decides answer.
- `revoked: <date>` on a key: it no longer verifies anything, not even a signature it made before that day. The date
  is a record of when, not a cut-off: an answer's `at` is written by whoever records it, so a stolen key could sign
  an answer dated before its revocation. After a rotation, `brain identity check` names each signature that no
  longer verifies; delete those `records/ddr/<id>.sig` files (void), and `brain identity unsigned --write DIR` gives
  their answers to sign again with the new key, as below.
- Its data class is confidential (names, accounts): declare it in `config.json` `classes.stores`, e.g.
  `"members": {"class": "confidential", "paths": ["members.yaml"], "waive": {"git-private": "public keys and names,
  read in clear by brain check"}}` ([vault.md](vault.md)).
- Its side in `boundary.yaml` is personal: add `- {glob: "members.yaml", side: personal, why: "who belongs to the
  brain"}` to the brain's `boundary.yaml` with the file, or `brain check` reports it as classified by no rule (the
  template gains the rule with the next minor version: a template change moves what `brain init` wrote once).

`brain check` and `brain identity check` validate it: the schema, unique `person_id`s, every person, organization and
tenant named exists, no private key.

## The owner-decides class

A decision whose text (title, question, context, options, the recommendation's why, its links) speaks of **money,
keys, accounts, visibility, heirs or scheduled tasks**: the words of `brain.defaults` (the same that refuse a
low-stakes default), plus heirs and succession. A false alarm only asks one more signature.

## The signature

A **detached file beside the record**, `records/ddr/<id>.sig`: an SSH signature (namespace `brain-decision`, so it
verifies nowhere else and nothing else verifies here) over the answer's **payload**, a stable JSON text of the DDR's
id, title, question, option labels and its answer (`at`, `by`, `choices`, `other`, `notes`) that
`brain identity payload ID` prints. Any later change of the answer (`brain decision answer --again`) voids it.

Why a file and not a field of the DDR: a new field moves the record's format (a minor version), and an older engine
elsewhere would refuse the record; the file is ignored by an older engine, which reads the record as before.

An answer without its signature is **unsigned**. The board (`notes/decision_queue.md`) marks each owner-decides
answer once `members.yaml` exists: `(signed)` only when its signature verifies with a decider's key, `(signature not
verified: brain identity check)` when the file is there but does not verify (the answer changed after it, another or
a revoked key, no `ssh-keygen` on this machine), else `(unsigned, relayed by session S (ask-tool))`; `brain check` and
`brain identity check` report each unsigned answer and each signature that does not verify. `asked.by` names the
asking session, else the owner who asked from their own terminal: never `unknown`.

## The owner's commands

Once, in the owner's own terminal (never in a session): make a signing key protected by a passphrase, outside the
SSH agent, then declare its public half.

```
ssh-keygen -t ed25519 -f ~/.ssh/brain_decision -C "<you>@<machine>"     # asks a passphrase: give one
cat ~/.ssh/brain_decision.pub                                            # the line to copy into members.yaml
```

Copy the `.pub` line into `members.yaml` (`people[].keys.signing[].key`, with `since:` today), give yourself the
`decider` role, then `brain check`. A hardware key (`ssh-keygen -t ed25519-sk`) is declared the same way: its
`.pub` line as written.

To sign, by batch, after reading what you sign:

```
brain identity unsigned --write ~/brain-sign               # the answers waiting, each payload as <id>.txt
ssh-keygen -Y sign -f ~/.ssh/brain_decision -n brain-decision ~/brain-sign/*.txt   # one passphrase for the batch
brain identity attach ~/brain-sign                         # verified, then kept as records/ddr/<id>.sig
```

In PowerShell the second line is
`ssh-keygen -Y sign -f $HOME\.ssh\brain_decision -n brain-decision (Get-ChildItem $HOME\brain-sign\*.txt).FullName`.
`attach` verifies each signature against the answer as recorded and the deciders' keys, and keeps none when one
fails or names a decision not answered yet. A session may run `unsigned` and `attach` (the public side); only the owner's key makes a signature. Then
commit the `.sig` files with the records (a PR as any record change).

## The merge lock (opt-in)

```json
"identity": {"owner": "ada", "require_signed": true}
```

With it, `brain check` exits 1 on an unsigned owner-decides answer recorded from the deciders' `since`, on a
signature that does not verify (or that cannot be verified: no `ssh-keygen` on the PATH), and on an invalid
`members.yaml`: the PR that applies an unsigned answer does not merge before its signature. Without it, the same
lines are warnings.

`ssh-keygen` with `-Y` is OpenSSH 8.1 or later: Windows 10 and later and Git for Windows ship it.

## Signed releases

A release tag of the engine is signed by its releaser, so that a tag pushed from a compromised account does not
install (wi-brain-release-signing). The engine verifies; it never signs.

- **The `releaser` role**: in `members.yaml`, a membership on the whole brain (no project, organization nor tenant)
  with `releaser` in its roles. Its people's signing keys not revoked are the release keys. They sit in
  `keys.signing` with the decision keys: a person who is also a `decider` verifies answers with them too.
- **`allowed_signers`**, beside `config.json`: the file `git verify-tag` reads (`gpg.ssh.allowedSignersFile`), one line
  per release key, valid for the namespace `git` only (a `brain-decision` signature verifies no tag, and a tag's
  signature no answer). It is **generated**, never edited by hand: `brain identity allowed-signers` prints it,
  `--write` writes it (or `--write FILE`). Commit it with `members.yaml`; `brain check` warns when it is no longer what
  `members.yaml` gives (a key added, rotated or revoked, a role taken away), and when `engine.verify_tags` is on with no
  file written. **The published file**: the engine's releasing brain exports its file to the root of the public
  engine's repository, copied as is (`allowed_signers`, an export decided apart from the code, not a code change), so
  that a stranger verifies a tag; [`SECURITY.md`](../../../SECURITY.md) says how, and how a key change is announced.
  When a release key is added, rotated or revoked, the owner copies the file there again by a pull request, with the
  fingerprints `SECURITY.md` gives, in the order it says (« When a key changes »: a new key ships first in a release a
  key already there signed). Never read the copy inside the clone you verify: a forged tag would carry a forged file.
- **`brain update`** verifies the tag before installing it: the tag alone is fetched into a temporary repo
  (`git fetch --depth 1 --filter=tree:0`) and checked with `git verify-tag` against the releaser keys of
  `members.yaml` when it gives someone the `releaser` role (a key revoked there, `revoked: <date>`, stops verifying
  at once, before the file is written again: revoke a key that way rather than by taking the role away), else
  against `allowed_signers` (a brain that names no releaser of its own reads a file brought from elsewhere, such as
  a copy of the engine's published one). Its plan says `verify   vX.Y.Z: signed by <person>`, or why not. pip then
  installs the tag as before (a release is read by its tag), and the commits pip recorded for brain and research-graph
  are compared with the one the signed tag names: one that differs means the tag moved between the check and the
  install, which is said with the repair (and refused under `verify_tags`, after the fact: the venv already holds that
  code, and the repair line says how to replace it).
- **The engine's installer** (`installer/install.ps1`) does the same before `pip install`, with the personal brain's
  `allowed_signers` (it runs before the brain command exists, so it reads the file only: write it, or copy the
  published one there; its « not verified » line points at `SECURITY.md`). `-Engine` installs
  what it names, unchecked. **Its limit**: the installer that checks is the one of the tag being installed (a brain's
  own installer, such as one that clones the engine at the pin and runs that clone's `install.ps1`, runs the tag's
  code before any check). An older tag's installer has no check at all, so a rollback through it is not refused. A
  brain's own installer protects its machines only by running `git verify-tag` on its clone itself, before running it.
  The installer says whether it runs from the signed commit (`verify   this installer runs from that commit`, else a
  `note` naming its own HEAD): a statement, never a refusal, since a checkout of a branch you trust runs it too.
- **A brain's own bootstrap** (one that clones the engine at `engine.pin` and runs that clone's installer) verifies the
  clone before any of its code runs, the installer's plan included, with no network:

  ```bash
  g="git --no-replace-objects -C <clone> -c core.fsmonitor=false"   # nothing of the clone runs or substitutes
  $g rev-parse --show-prefix                       # empty: the folder is the clone's top
  $g cat-file -t refs/tags/<pin>                   # tag: an annotated tag (a lightweight one is unsigned)
  $g cat-file tag refs/tags/<pin>                  # its header says "type commit" and "tag <pin>" (not an older tag's)
  $g rev-parse HEAD "refs/tags/<pin>^{commit}"     # the same commit twice
  $g ls-files -v                                   # every line starts "H " (no skip-worktree, no assume-unchanged)
  $g status --porcelain --untracked-files=no       # empty: no tracked file changed
  $g -c gpg.ssh.allowedSignersFile=<brain>/allowed_signers -c gpg.ssh.program=ssh-keygen \
      verify-tag --raw refs/tags/<pin>             # Good "git" signature for <releaser>
  ```

  The signature covers the tag object, not the ref's name, hence the header: an account that can push but holds no
  key could otherwise point `refs/tags/<pin>` at an older release's signed tag object. The checks cover the tracked
  files; an untracked file put into the clone (a `.pyc` beside the sources) is not.

  A fresh clone is checked in its temporary folder before it takes its place; a cached one on every run. Under
  `engine.verify_tags` a clone that fails one of these is refused before it runs (and a fresh one removed, so nothing
  imports it); otherwise it is said, as the installer says its own check. The code that checks lives in the brain,
  reviewed there, never in the clone.
- **Nothing is refused by default**: both say the verification and install anyway, until the owner sets
  `"engine": {..., "verify_tags": true}` in `config.json`. Then a tag that is unsigned, signed by a key not in
  `allowed_signers`, or that cannot be verified (offline, no `ssh-keygen` git can run) is refused, before anything is
  installed, and `brain update --yes` exits 1.
- **What it needs**: git 2.34 or later and OpenSSH 8.2 or later (`ssh-keygen -Y find-principals`). git runs the
  `ssh-keygen` it finds itself; Git for Windows ships a recent one.

**Scope and target compatibility** (the one-way doors of this feature):

- `engine.verify_tags`: an optional boolean of `config.json`'s `engine`, off when absent. An engine before 0.3.2 reads
  it as an unknown key (a warning in `brain config --check`, never an error outside CI) and verifies nothing: turn it on
  once every machine runs 0.3.2 or later. Every engine from 0.3.2 reads it the same way; it is never renamed.
- `allowed_signers`: OpenSSH's own format (ssh-keygen(1), « ALLOWED SIGNERS »), at the brain's root beside
  `config.json`, generated from `members.yaml`. After one `#` comment line, its lines are
  `<person_id> namespaces="git" <key type> <base64>`: the key's comment (often a machine's name) is left out, since
  the file may be published one day. Its place and format stay; a later engine may read more files of the same format
  (a published one), never another format at this path. An older engine ignores the file.
- **A rollback** to an unsigned tag (every tag up to v0.3.1) is refused by `brain update` and by this installer while
  `verify_tags` is on: turn it off first, the owner's decision, then roll back. An older tag's installer refuses
  nothing (above).

The owner's steps, once, in their own terminal (never in a session):

```
ssh-keygen -t ed25519 -f ~/.ssh/brain_release -C "release"            # asks a passphrase: give one
cat ~/.ssh/brain_release.pub                                           # the line for members.yaml
```

Add the `.pub` line to your `people[].keys.signing` in `members.yaml` **with `since:` today** (a key without `since`
asks a signature of every owner-decides answer ever recorded, « members.yaml » above), `releaser` to your roles on the
whole brain, then `brain identity allowed-signers --write` and commit both (with `boundary.yaml`'s lines for
`members.yaml` and `allowed_signers`, side personal, if the brain has none yet). Your decision key may serve as the
release key instead: then only `releaser` is added. Then tell git to sign tags with that key:

```
git config --global gpg.format ssh
git config --global user.signingkey "$HOME/.ssh/brain_release"     # the key file: ssh-keygen asks its passphrase
```

(In PowerShell, `"$HOME\.ssh\brain_release"`. The `.pub` path works instead only while an ssh-agent holds the key;
the key stays outside the agent here, as for the answers.)

Each release tag is then `git tag -s vX.Y.Z -m "..."` (your passphrase), checked with
`git -c gpg.ssh.allowedSignersFile=<brain>/allowed_signers verify-tag vX.Y.Z` before `git push origin vX.Y.Z`
(docs/release.md, « 3. The tag »). The same key may also be added to the GitHub account as a signing key, so that the
web shows the tag as verified; that is the account's setting, not the engine's.

## Access: groups, grades and grants (read only)

Who may do what, where (`brain.access`; the first slice of the access model: **nothing is refused by it yet**, the
decision function that the command line, the guards and the MCP server will call comes later). `members.yaml` grows,
additively, still `v: 1`:

```yaml
groups:                                   # people and other groups, nested; never a cycle; never a person_id
  - {id: finance-team, title: Finance team, members: [alice, bob]}
  - {id: staff, title: Everyone, members: [finance-team, dave]}
memberships:                              # each one a grant: a person or a group, exactly one
  - {person_id: carol, roles: [owner]}                                     # no scope: Global, the whole brain
  - {group: staff, scope: acme, grade: viewer}                             # a container: its whole subtree
  - {group: finance-team, scope: finance, grade: maintainer, roles: [decider]}
  - {person_id: dave, scope: ledger, grade: contributor, until: 2027-03-31}  # since / until: dates
```

- **Grades**, ordered, each including the one below: `viewer` (read), `contributor` (+ propose: a branch and a PR, a
  memory proposal, a DDR asked), `maintainer` (+ write: landing a change on the node's main line), `owner` (+
  administer: members and grades, the node's rules and permissions, classes, the owner's gestures). The ids are
  fixed; `config.json` `grades` renames their labels (`{"contributor": {"fr": "Chercheur"}}`). A grade this engine
  does not know reads as none, never above (noted; strict, CI: an error).
- **Capability roles**, orthogonal: `decider` (decide: answers the node's DDRs; its signature verifies an
  owner-decides answer, as above), `releaser` (signs release tags), `auditor` (reads the node's ledgers and access
  log, not its stores). A role named as a grade (`owner`, `viewer`) reads as that grade, `member` as `viewer`.
  The signatures stay narrow: a `decider` or `releaser` granted on a node (`scope:`) is that node's, never the whole
  brain's (a `scope` or `project` of the wrong type, null included, names no node); one out of its `since` and
  `until` verifies nothing, as a revoked key; and a role granted to a group verifies no signature yet (the deciders
  and release signers are people named one by one). `brain access explain` says so beside a `decide`.
- **A node** is named by its id (`scope:`, `project:` its synonym), a container of `scopes.yaml` or a project of the
  registry: a grant holds down the tree, by union, the highest grade winning. An alias of a node is refused there (a
  grant names the frozen id). A membership of an organization or a tenant is another identity domain: no grade here.
- **An agent** acts for a person: its reach is the person's verbs within its client's ceiling, read and propose by
  default (writes per client come with the agents' attribution); an owner's gesture and a decision are never an
  agent's.
- **Honest promise**: locally the brain guides; the git host and CI gate; separate repositories and sealed stores
  separate reads (a clone is a copy: a check cannot keep a member from reading it).

`brain check` and `brain identity check` add the references (an unknown group, member or node, a cycle, a grant to a
person and a group at once, one that grants nothing, `until` before `since`, a grade, a group or a scope on an
organization's or tenant's membership) to the other identity findings: warnings, errors under
`identity.require_signed`; they never move the release signers nor make `brain identity attach` refuse (those read
the people and their keys). `brain access explain PERSON [--scope REF] [--client C] [--lang fr]
[--json]` prints a person's grade on a node (Global and each node a grant of theirs names, by default), the verbs it
gives with the grant behind each (direct, or through which groups), the roles, the grants that do not count today,
and, with `--client`, an agent's reach. Read only, zero token. **A solo brain** (no `members.yaml`, or one owner on
Global) sees no change. The fields need brain 0.6.0 on every machine: an older one ignores them silently (CI, strict,
refuses them), reports a grant to a group as a membership without a `person_id`, and reads a `decider` or `releaser`
granted by `scope:` alone as the whole brain's: write `project:` for a project's (both engines read it), and grant
one on a container only once every machine runs 0.6.0 (`brain check` warns of it).

## Commands

```
brain access explain PERSON [--scope REF] [--client C]   who may do what, where (read only)
brain identity check                         members.yaml and the signatures (what brain check runs)
brain identity unsigned [--write DIR] [--json]   the owner-decides answers without a signature
brain identity payload ID                    what a signature of that answer covers
brain identity attach SIG|DIR...             verify the owner's signatures, keep them beside their records
brain identity allowed-signers [--write [FILE]]   the release signers (role releaser, namespace git), generated
```

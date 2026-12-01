section: Changes

- A guard's internal error no longer lets every call through (threat T29): it refuses what the floor and the
  owner-only registry protect, a git commit, a git push, a gesture of `brain.gestures`' registry, a shell call the
  guard cannot read, a session's security settings and the desktop app's scheduled-tasks tool (`brain.guards.protected`),
  the reason naming the guard that failed; any other call goes through, logged in `ledger/errors.log` and in the
  guards ledger (check `error`). A check's error is lifted by its guard's override (`BRAIN_GUARD_ALLOW=secrets:error`).
  The soft deadline, `guard.sh`'s backstop and `guard.sh` without a Python that imports brain refuse the same calls
  (an owner's gesture and the scheduled-tasks tool are now refused out of time too), and a refusal whose ledger write
  fails stays a refusal (`wi-brain-guard-error-fail-closed`).
- No agent session decrypts (threat T05): `brain vault open`, `drill` and `reseal --apply` are refused by the guard
  whatever `guards.owner_strict` says, and `brain vault reseal --apply` refuses itself in an agent's session (exit 2)
  as `open` and `drill` do; the owner-only registry lists the other programs that decrypt or print a stored secret,
  refused the same way: `age`/`rage -d`, `gpg -d` (any spelling of `--decrypt`), `sops -d`, `decrypt`, `exec-env`
  and `exec-file`, `secret-tool lookup` and `search`, `security find-*-password -w|-g`, `Get-Secret` and
  `Get-StoredCredential` (a new automation catalogue id, `decrypt`, floor `keys`) (`wi-brain-no-agent-decrypt-test`).

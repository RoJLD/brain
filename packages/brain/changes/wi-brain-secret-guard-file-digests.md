section: Fixes

- The secrets guard no longer refuses a commit for the SHA-256 of a file whose name holds « token », « secret » or
  « key » (a copied folder's manifest, `"src/accounts/token.ts": "<64 hex digits>"`): the file the line names is read
  as the commit records it, and the line passes only when its bytes give that digest. gitleaks' `generic-api-key`
  findings are checked the same way. Any other value of that shape stays refused, and nothing passes under `machines/`
  or `memory/` (`wi-brain-secret-guard-file-digests`).

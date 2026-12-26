section: Fixes

- The commit's secret scan and `brain check --public` no longer take the name of a secret for a secret, when the key
  says it is a name (`token_file`, `secret-name`, `secretKeyRef`) and the value is made as one (`hub-notes-vapid`,
  `LAB_API_TOKEN_2`); not under `machines/` and `memory/`, nor for a bare `secret:`, whose value can be a signing key in
  words (`wi-brain-secretscan-flags-secret-names`).
- The secret scan reads a line in a time that follows its length: a line that repeated a key word with a dot cost the
  cube of it, 14 s for 4,000 characters, enough to time a commit's guard out; the same lines match
  (`wi-brain-secretscan-pattern-cost`).

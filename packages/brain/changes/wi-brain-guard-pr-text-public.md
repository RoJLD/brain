section: Changes

- With `public.message_guard` on, a text that `gh` writes to a public repo (a pull request, an issue, a comment, a
  release) is refused before it is sent when it holds a passage of a private repo of this machine, or a private ADR's
  id or title; a `Contract:` line may name its ADR by its id (`wi-brain-guard-pr-text-public`).

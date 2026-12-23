section: Changes

- The public guard reads the text a session writes to a public repo, not only its files (`public:message`,
  `brain.publictext`, docs/guards.md, `wi-brain-owner-name-in-public`): a `git commit`, `merge`, `tag` or `notes`
  message, and a `gh pr`, `gh issue` or `gh release` title, body, comment or notes, that holds the owner's name or
  another denied term, an e-mail address, a home folder or a secret is refused in the call that writes it, and so is a
  private id in a git message (a pull request's `Contract:` line has to name its ADR).
  A commit message was read only before the push, when changing it takes making the commit again, and a pull request's
  text only before the merge, once published. A brain without `public.repos` checks nothing; the owner lifts it with
  `BRAIN_GUARD_ALLOW=public:message`.
- `brain check --public` refuses any file under a `notes/owner/` folder: the owner's card and dossier.

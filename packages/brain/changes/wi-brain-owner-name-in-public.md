section: Changes

- The public guard reads the text a session writes to a public repo, not only its files (`public:message`,
  `brain.publictext`, docs/guards.md, `wi-brain-owner-name-in-public`): a `git commit`, `merge`, `tag` or `notes`
  message, and a `gh pr`, `gh issue`, `gh release`, `gh label` or `gh repo edit` title, body, comment, notes or
  description, that holds the owner's name or another denied term, an e-mail address, a home folder or a secret is
  refused in the call that writes it, and so is a private id in a git message (a pull request's `Contract:` line has to
  name its ADR). The text is read wherever the call takes it from: the words, a variable, `$(...)`, a pipe, a heredoc,
  a here-string, a file, also one the same call writes, in Bash and PowerShell; the repo is the one gh writes to (a
  URL, `-R`, `GH_REPO`, else the checkout's). A literal replacement the call makes is made here too (`sed 's/A/B/'`,
  `-replace`), so a call that takes the name out passes. When the source cannot be known, the texts of the call it may
  be are read (its heredocs, what it gave the program) and the refusal says so; docs/guards.md lists what is not read
  (an editor, a script's output, a loop's, `gh api`, ...).
  A commit message was read only before the push, when changing it takes making the commit again, and a pull request's
  text only before the merge, once published. A brain without `public.repos` checks nothing; the owner lifts it with
  `BRAIN_GUARD_ALLOW=public:message`.
- `brain check --public` refuses any file under a `notes/owner/` folder: the owner's card and dossier.

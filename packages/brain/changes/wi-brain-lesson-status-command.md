section: Added

- `brain lesson settle ID enforced|resolved|archived` gives a lesson whose cause is dealt with its status, with what shows
  it: `--by NODE` (a hook, a test, the item that fixed it), `--pr` or `--reason`. Without that it is refused, so nobody edits the
  node by hand. Seen again, an enforced or resolved lesson turns regressed as before; an archived one stays archived.
  `brain lessons --follow` and `--json` say when and by what it was settled (`wi-brain-lesson-status-command`).

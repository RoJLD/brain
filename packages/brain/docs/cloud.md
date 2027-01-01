# Claude projects: closing one, resuming it elsewhere

A Claude project in the cloud is a workbench: closed or deleted, it takes its threads and its files with it, and another
account cannot open it. Its state can live on a branch of the planning repo's remote instead: each thread keeps a short note
there, and the project itself says, before it is closed, whether anything is still missing. `brain cloud` reads that
branch (`brain.cloud`, wi-brain-claude-projects-sync).

It is the courier's branch ([messages.md](messages.md#the-courier)), and `projects` names the folder of the projects:

```json
"coordination": {"courier": {"branch": "claude/projects", "folder": "courier", "projects": "projects"}}
```

```
brain cloud [list] [--fetch] [--json]
brain cloud show NAME [--fetch] [--json]
brain cloud close NAME [--json]
brain cloud resume NAME [--json]
```

## Closing, then resuming

1. `brain cloud close my-shop` gives a sentence. You paste it in the project's chat: it asks the project to save what it
   has not, then to check itself.
2. Run it again. It lists what the project says is missing, or says « READY TO CLOSE ». Stop the project then, and keep it
   until it runs again elsewhere.
3. `brain cloud resume my-shop` gives the sentence to paste in a new project, on any account that reaches the repo.

A project the branch does not know yet gets the sentence that has it start keeping notes.

- **Only the project says « ready ».** This machine sees neither its unpushed code nor its files. The engine adds one check:
  a page changed, added or removed since the project's own check takes the « ready » back.
- **An old reading is not enough.** `close` and `resume` read the branch first. When it cannot be read, `close` never says
  « ready ».
- **Nothing is written, sent or run.** The sentences and the notes come from an unsigned branch: read a sentence before
  pasting it. The characters a terminal acts on are shown as codes.

## The files

`<projects>/format.json`, `brain.cloud-projects/v1`, says how the notes are written, in their owner's language:

```json
{"v": 1, "threads": "threads", "done": "done", "none": "nothing",
 "fields": {"updated": "Updated", "state": "State", "waits": "Waits for Ada"},
 "sentences": {"start": "Read START.md on the branch claude/projects of ada/brain and apply it to the project {project}.",
               "close": "Read CLOSE.md ... {project}.", "resume": "Resume the project {project} ..."}}
```

A note is `<projects>/<project>/<threads>/<name>.md`: a title (`# ...`), then lines `- **Label** : value`. `updated` holds a
date `2026-12-26 09:00 UTC`.

`<projects>/<project>/closing.json`, `brain.closing/v1`, is the project's own record:

```json
{"v": 1, "state": "ready", "at": "2026-12-26T10:00:00Z", "threads": 2, "missing": [],
 "checked": {"threads/plan.md": "0123456789abcdef"}}
```

`state` is `closing` (something in `missing`), `ready` or `resumed`; `threads` is how many threads the project counted;
`checked` holds each page it read, with the first 16 characters of its sha256. A record this engine cannot read is said, and
is never « ready ».

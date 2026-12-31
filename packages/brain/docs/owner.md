# The owner's card and dossier

(`wi-brain-owner-format`, `wi-brain-owner-commands`; the code is `brain/owner.py`, which reads, `brain/owneredit.py`,
which changes the card, and `brain/pushback.py`, the switch; the schemas are `brain/schemas/owner-card.schema.json`
and `brain/schemas/owner-dossier.schema.json`, both version 1.)

A session that knows whom it works for ranks what it proposes, explains at the right level and respects the
constraints of a life. The brain keeps that in two layers:

- **the card**, about 20 lines, made to be read at the start of the owner's sessions, each field with a **reach** that
  says how far it goes;
- **the dossier**, 14 sections, each empty until a session needs one, read on demand only.

The engine holds the formats, the section ids and the commands. Every value stays in the owner's own repos: the card
in the personal brain, the dossier in the repo that holds their life project. This page, the tests and the fixtures use
an invented owner, Ada.

What this version does not do: it injects nothing into a session, so no session pushes back on its own yet; it writes
no section of the dossier (by hand) and reads no other product.

## The card

`notes/owner/card.yaml`, beside the personal brain's `config.json`, class `private`:

```yaml
v: 1
person: ada                      # the person_id of members.yaml, never a display name
updated: 2026-01-12
level:                           # reach everywhere
  masters: [tea blending, bookkeeping]
  discovering: [pottery glazes]
  evidence: [docs/tea-house.md]  # pointers to what shows it
way_of_working: rules/global.md  # reach everywhere: a pointer, or a few lines
priority:                        # reach own
  now: open the second tea house
  detours: [new pottery kilns]   # what counts as a detour from it
  except: [a leaking kettle]     # what never does
  set: 2026-01-10
pushback: {state: on}            # reach own: on, off, or snoozed with until: <day>
goals:                           # reach own
  short: open the second tea house
  mid: train two apprentices
  long: write the tea book
  source: docs/tea-house.md
constraints:                     # reach own: rules, never a figure
  - no task on a market morning
sources:                         # reach own: what the card was written from
  - {ref: docs/tea-house.md, class: private, read: 2026-01-10}
```

`v`, `person` and `updated` are required, the rest is optional; a `priority` holds `now` and `set`, a `pushback` its
`state`. A bare `on` or `off` is a boolean in YAML: the engine reads it as the word. The card points to facts and never
copies them.

### The reach

| Reach | The sessions that receive it | What has this reach |
|---|---|---|
| `everywhere` | every session on the owner's machines, an employer's project included | the card's `v`, `person`, `updated`, `level`, `way_of_working` |
| `own` | the sessions of the owner's own spheres, and of a folder the registry does not know | the card's `priority`, `pushback`, `goals`, `constraints`, `sources` |
| `personal` | the sessions of the personal sphere only | the whole dossier |

A session receives what has its reach and the wider ones above it. A field, or a key inside a field, that this engine
does not know has no known reach: it stays in the file and shows at `personal` only, so an older engine never sends a
newer brain's field too far. A value the schema refuses (a mapping where a text is expected, a state that is none of the
three) is left out below `personal` in the same way.

The errors follow the reach. Below `personal`, `brain owner show` gives the place of a value that is not valid and never
the value, says of a key it does not know the field it is in and never its name, and tells all the errors of the fields
left out in one line that names none of them. `brain owner check` takes no reach: it says the card's errors in full,
values included, so it is for the owner's own sessions, not an employer's; a section's give the place, with no value
but a class name of the engine's. `brain owner show --section <id> --reach personal` says a private section's in full.

A reach is what the caller asks for (`--reach`, `own` by default), not a lock: a session of another project that asks
for `personal` in the repo that holds the dossier is answered. What must not be read at all is confidential, and sealed.

## The dossier

One file per section, `notes/owner/dossier/<section>.yaml`, in the repo that holds it (`brain --project <its id> owner
...` reads another repo's). Its reach is `personal`: a session of the owner's other projects (`own`, the default) or of
an employer's (`everywhere`) receives nothing of it: `brain owner show` does not say which sections hold something.
`brain owner check` and a refused `propose` take no reach: they name a section whose file is at fault, or whose class
refuses the proposal, and nothing it says. One file each, so that a confidential section is sealed alone and a private
one stays readable:

```yaml
v: 1
section: home                    # the file's name
class: private                   # optional: stricter than the floor, never under it
home: local                      # or anthropos: this file is then the copy pulled on the day `pulled`
updated: 2026-01-12
lines:                           # each a text, a ref or both; short facts and pointers
  - {text: the kiln shed is shared with a neighbour, set: 2026-01-12}
  - {ref: docs/tea-house.md}
```

A section's state is one of four:

| State | |
|---|---|
| `empty` | no file, or a file with nothing beyond its envelope (`v`, `section`, `class`, `home`, `updated`, `pulled`, each valid) |
| `open` | a file in clear that holds something: a line, a key the engine does not know, a text written after an envelope key, a comment (a fact commented out leaves with a commit too) |
| `sealed` | `<section>.yaml.age` (`.gpg` or `.pgp` too) alone: the engine says it is there and reads nothing of it |
| `unread` | a file in clear the engine cannot read as this format (below); every section when the folder itself cannot be read, one error saying it for all |

The folder holds the sections' files, sealed or not, and a README (`README`, `README.md` or `README.txt`); anything
else there, in a subfolder too, is an error of `brain owner check`, since nothing reads nor judges it. A `health.yml`, a
`health.yaml.bak` or a `.gitignore` (it goes one folder up, in `notes/owner/`) is named; any other name may say
something of the owner, so those files are counted only.

**A file's name is not private.** Any `<word>.yaml`, sealed or not, is taken as a section a newer brain added: the word
is its id, which `show` and `check` print. Name a file after a section, never after what it holds.

## What is read as a card or a section

A file gives no data at all, only the error that says why, when it is no document of its format: it is not YAML; a key,
at any depth, is not text (`2026:`, a bare `on:`), is written twice in one mapping or is a merge key (`<<`: write the
keys it brings in out in full); a value has a YAML type the formats do not use (`!!set`, `!!binary`), is a number of
over 100 digits, or is an alias that holds itself; `v` is missing or is not the integer 1. It is the same when a line
looks like a secret: nothing of that file is printed until the secret is in a keystore.

## The sections

The ids are frozen: one may be added, none is renamed. `brain owner sections` prints this table, the card's fields and
the dossier's reach, and `--json` gives them to a program (the contract `owner-sections`; the dossier's reach is its
top-level key `dossier`, `{"reach": "personal"}`):

| Section | Floor | Anthropos extension |
|---|---|---|
| `career` | private | `career` (the app) |
| `health` | confidential | `life/sante` (sport is here) |
| `mental` | confidential | `life/mental` |
| `finances` | confidential | `life/finances` |
| `relations` | confidential | `life/relations` |
| `home` | private | `life/habitat` |
| `learning` | private | `life/apprentissage` |
| `life-projects` | private | `life/projets` |
| `time` | private | `life/temps` |
| `meaning` | private | `life/sens` |
| `leisure` | private | none: it stays local |
| `mobility` | private | `life/mobilite` |
| `admin` | confidential | `life/administratif` |
| `legacy` | confidential | `life/legacy` |

A file's class is its floor, or the stricter one it declares. Its `section` key counts like its name: a `home.yaml` that
says `section: health` (a copy, a file saved under the wrong name) is held to the floor of `health`, and is an error.
What the engine cannot be sure of counts as confidential: a class it does not know; a section it does not know, in the
file's name or in its `section` key; a sealed or an unread file; an empty `class`; a `section` that is empty or no text;
a key that reads `class` or `section` in another spelling (`Class: confidential`, an error too); a line that carries a
class. A key in another word or language (`classe:`) is an unknown key like any other, and says no class; a file with no
`section` key at all is an error and has its name's floor.

**A confidential section's lines are never printed**, by any command that reads the dossier, at any reach: what a
command prints, a cloud model may read. `brain spec show`, which prints a document by its path, refuses the card's and
the dossier's files, a link of that repo to or from one included; a dossier linked from another repo is not known there.
`brain check --public` quotes the e-mail address or the home folder it finds in any file. A program given such a file
as a plain text (`@FILE`, `cat`) reads it all the same: seal it.
`brain owner show` gives its id, class, state and number of lines and, with `--json`, its `home` (`local` when the file
says none, null when it is not one of the two) and its `updated` (null when it is not a day), and nothing else of the
file. Its owner opens it, or a local model's session does. An error there gives the path of a value that is not valid,
never the value; a key the engine does not know is placed (in `lines[0]`, else in the file), never named: YAML reads
`- a fact: its detail` as one (write it as `- {text: "a fact: its detail"}`).

## The commands

The first three only read.

- `brain owner show [--reach R] [--section ID] [--json]`: the card as a session at that reach receives it (`own` by
  default), the names of the known fields that reach leaves out, and of those whose value breaks the format, then, at
  `personal`, the sections that hold something. Below it one line says that the dossier is not received (`"dossier":
  null` in JSON). `--section` prints one section's lines, when its class allows it. Exit 1 when a file read at that
  reach breaks its format; 2 for a `--section` below `personal`, before any file is read, or for an id that is no
  section's.
- `brain owner check [--json]`: exit 1 on an error, 0 with warnings alone.
- `brain owner sections [--json]`: the vocabulary above, from the engine alone; it reads no brain.
- `brain owner set FIELD VALUE... [--add] [--dry-run] [--json]`: the owner's gesture, below.
- `brain owner pushback on|off|snooze [DURATION] [--json]`: the owner's gesture (« The push-back »).
- `brain owner propose FIELD|SECTION VALUE... --why W [--add] [--item ID]... [--dry-run]`: what a session may do, below.

`set` and `pushback` are run by the owner, in their own terminal. An agent's session is refused twice: by the guard, and
by the command itself, exit 2, before it reads a file ([guards.md](guards.md), `brain.gestures`).

### What the check says

| `brain owner check` | |
|---|---|
| Error | a file that is no document of its format, a secret included; a schema not kept; a person that `members.yaml` does not hold (when there is one); an amount of money in a constraint; a class under its section's floor, or a `class` or `section` key in another spelling; a section file named otherwise than its `section`; a line with neither text nor ref; a confidential section that is not empty (a comment counts) and that git tracks in clear, its clear file still in git once it is sealed included; another file in the dossier's folder; a folder that cannot be read |
| Warning | a priority set more than 14 days ago, or on a day to come; a source read after the card's `updated`, or changed on this machine since it was read; an `updated` in the future; a card over 40 lines once rendered |

An amount of money is digits beside a common currency, its sign, code or name, before or after them (`EUR 500`, `2M€`,
`euros 500`, `500 Swiss francs`). The check reads no meaning, so it has limits both ways:

- it lets through a `k` alone (`a 5k run`, and `a budget of 55k` with it), bare `pounds`, a weight (`£20`, `20 GBP` and
  `20 pounds sterling` are amounts), an amount in words (`five hundred euros`), a slang or a rarer currency (`500
  bucks`), and in lower case a code that is also a word or a term (`cad`, `sek`, `inr`, `try`);
- it refuses digits that count something else beside a currency (`3 CAD drawings`, `5 cents of doubt`): write the count
  in words.

An unknown key is kept and noted; in strict mode (CI) it is an error, as for every format ([formats.md](formats.md)).

### Change a field

```bash
brain owner set priority.now "open the second tea house"   # priority.set becomes today
brain owner set priority.set today                         # the same priority, confirmed
brain owner set priority.detours "new pottery kilns" "a third cat"   # the whole list
brain owner set constraints --add "no call on a Sunday"    # after those it has
```

A field is named by its path in the card: a text (`priority.now`, `goals.short`, `way_of_working`), a list
(`level.masters`, `priority.detours`, `constraints`), or `priority.set`, a day that is not after today, or `today`. The
command sets `updated` to today. `v`, `person` and `sources` are written by hand, and so is a field taken out.

Only the value changes in the file: the comments, the order and the layout stay, but for a comment between the values of
a list that is replaced (`--add` keeps them). A comment that ends the changed line stays too, so read it again. Nothing is written when the
card is not there or cannot be read, when the change would break the format or bring a secret or, in a
constraint, an amount of money, or
when the new text does not read back as the same card with that one change (an alias, for instance: edit it by hand).
The file is compared again just before the write: when an editor or another command changed it meanwhile, nothing is
written and the command is to be run again. Then commit the card: the command does not.

### Propose a change

A session never writes the card. That is a rule, not a lock: `brain owner set` is refused to a session, but nothing
refuses an edit of the file itself, by an editing tool or a shell, and the engine reads the card as it stands on the
disk. A session's change of the card goes through a pull request the owner merges: read one of `notes/owner/card.yaml`
as a proposal.

A session asks instead: `brain owner propose` takes the same field and value, judges them as `set`
would, and records a pending decision in the brain that holds the card (`brain decision pending`), with three options:

| Option | What follows |
|---|---|
| Accept | for a field, the owner runs the `brain owner set` line the option gives, one that bash and PowerShell 7 read alike, else one for each, PowerShell's first; for a section, no command writes it: the owner writes the line in the section's file, or a session does by a pull request |
| Edit | the answer's free text gives the value to write instead |
| Reject | nothing changes |

`--why` says why to accept. The decision quotes the value proposed and today's, so it is written beside the card only:
run it in that brain or in a git worktree of it (`brain --root <the worktree> owner propose ...`). A worktree has its
own card, which `set`, `propose` and `brain check` read and change there, even where `$BRAIN_CONFIG`,
`$BRAIN_PERSONAL` or `$CLAUDE_BRAIN_DIR` names the main checkout. The same question is not asked twice while it
waits; `propose priority.set today` asks for the day the owner accepts, so it is one question from one day to the next.

**Copy the line from `brain decision view`** (or the queue's page, `notes/decision_queue.md`), without the backquotes
around it, never from the record's own file: YAML doubles the quotes of a text there and folds a long line.

**Nothing hidden in the line.** `propose` refuses, for a field or a section, a value that holds a character a terminal
acts on or does not show, and names it (`U+202E (RIGHT-TO-LEFT OVERRIDE)`): a control character, a tab and a line break
included, a mark that turns the text's direction, one that Unicode calls ignorable (the zero-width ones, the fillers,
the variation selectors, the tags). One joiner (U+200C, U+200D) or one selector (U+FE0E, U+FE0F) beside a character
outside ASCII passes, since Persian and the emojis need them; an emoji made of tags (the flag of Scotland) does not.
`--%` alone is refused too: PowerShell 7 drops it even between quotes. Spaces are not judged: a view of the queue may
show several as one. `--why` and `--item` are refused in the same way, since an escape sequence there rewrites the line
above it on the screen; the why keeps its line breaks and tabs. `set`, which the owner types, takes a text of several
lines.

Any session may write any text with `brain decision ask`, and the question quotes the card's present value, so
`brain decision view`, `pending` and `batch`, the questions `batch` gives the question tool and the cockpit's details
write each of these characters as its code, `[U+001B]` (`brain/termtext.py`), and send none to the terminal. The
record keeps what was written, the owner's own words included. The value and the line stand in Markdown code spans: a
rendered page hides no tag nor comment of them.

Named after a section of the dossier (`brain owner propose home "the shed leaks" --why ...`), it proposes a line for
that section, in the repo that holds the dossier. **A confidential section is refused**, by its floor, by the class its
file declares, or because its file cannot be read: only its owner or a local model's session writes there. A line
proposed for a private section waits in the decision queue, which has no reach: every session of that repo reads it. The check
reads the section's name, not the meaning of a text: a private fact written into another field is not recognised. The
push-back's switch is not proposed either.

## The push-back

When a request is one of the priority's `detours`, a session is meant to propose the priority's smallest action first,
and the owner then chooses. The switch says whether it does, in two layers, the machine's first:

1. **this machine's state**, `$BRAIN_HOME/owner/pushback.json`, written by `brain owner pushback` alone (the
   guards refuse a session's write into the file, and a move or a removal of its folder): no commit, and
   nothing for the other machines;
2. **the card's `pushback`**, the tracked default for every machine (`brain owner set pushback.state on`, or `off`). A
   card without it reads `on`.

| Command | On this machine |
|---|---|
| `brain owner pushback snooze` | quiet today; `3d`, `3 days`, `2w` or `2 weeks`: that many days, today counted, 365 at most. Then the card's default is back |
| `brain owner pushback off` | quiet until `on` |
| `brain owner pushback on` | clears the machine's state when the card's default is `on`; else, or when the card says no default that can be read, holds `on` here |

A snooze says the state that follows it: the card's default on the day after its last one. When the card is there but
is not read, or the state its `pushback` gives is not one, the command says so (`note` in JSON) instead of naming a
default.

A day ends at midnight in the machine's own time zone. `brain owner show` prints the state that holds and where it comes
from (`--json`: `pushback`, with `state`, `until`, `from` and `note`; null at the reach `everywhere` and without a card).
A state file that cannot be read changes nothing: the card's default holds, and `note` says so.

**A stale priority.** A priority set more than 14 days ago is no ground to push back on: a session asks the owner to
confirm it first. `brain check`, in the brain that holds the card, and `brain owner check` warn of it, by its age and
never its words, until `brain owner set priority.set today` or a new `priority.now`. Both warn of a day to come, which
would never grow old (tomorrow passes: it may be that day already on a machine further east); a missing or invalid day
is an error of `brain owner check`, and `brain check` warns of it.

## What never reaches a public repo

`brain check --public` refuses `notes/owner/card.*` and any file under `notes/owner/dossier/`, whatever it holds, and
the guard refuses the commit that would record it. The owner's name itself is refused in a public repo's files and,
once the owner turns `public.message_guard` on, in the texts a session writes there: commit messages, pull requests
([guards.md](guards.md#a-public-repos-commits-a-chained-push-heredocs), `public:commit` and `public:message`).

## Where a section may go

A section is held to its own class wherever the engine asks one (`brain classes --check`, the outbound guard, the
generated views), even when config.json's `classes.stores` holds its folder in a looser store: `private` for the whole
repo does not let a confidential section reach the remote in clear, nor a third party. To let one go further, declare a
store of its class for it, before the looser one, with its own `to` or `waive` and the reason. `brain owner check`
reads no waiver: it keeps saying that a confidential section is tracked in clear. Any file of the folder
that no section names counts as confidential.

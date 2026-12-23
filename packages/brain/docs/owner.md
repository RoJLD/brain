# The owner's card and dossier

(`wi-brain-owner-format`; the code is `brain/owner.py`, read by `brain owner`; the schemas are
`brain/schemas/owner-card.schema.json` and `brain/schemas/owner-dossier.schema.json`, both version 1.)

A session that knows whom it works for ranks what it proposes, explains at the right level and respects the
constraints of a life. The brain keeps that in two layers:

- **the card**, about 20 lines, made to be read at the start of the owner's sessions, each field with a **reach** that
  says how far it goes;
- **the dossier**, 14 sections, each empty until a session needs one, read on demand only.

The engine holds the formats, the section ids and the commands. Every value stays in the owner's own repos: the card
in the personal brain, the dossier in the repo that holds their life project. This page, the tests and the fixtures use
an invented owner, Ada.

What this version does not do: it injects nothing into a session, writes neither file (both are written by hand) and
reads no other product.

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
| `own` | the sessions of the owner's own spheres, and of a folder the registry does not know | the card's `priority`, `pushback`, `goals`, `constraints`, `sources`; the whole dossier |
| `personal` | the sessions of the personal sphere only | nothing in version 1 |

A session receives what has its reach and the wider ones above it. A field, or a key inside a field, that this engine
does not know has no known reach: it stays in the file and shows at `personal` only, so an older engine never sends a
newer brain's field too far. A value the schema refuses (a mapping where a text is expected, a state that is none of the
three) is left out below `personal` in the same way.

The errors follow the reach. Below `personal`, `brain owner show` gives the place of a value that is not valid and never
the value, says of a key it does not know the field it is in and never its name, and tells all the errors of the fields
left out in one line that names none of them. `brain owner check` takes no reach and says the card's and the private
sections' errors in full, values included: it is for the owner's own sessions, not an employer's.

## The dossier

One file per section, `notes/owner/dossier/<section>.yaml`, in the repo that holds it (`brain --project <its id> owner
...` reads another repo's). Its reach is `own`: a session at `everywhere` receives nothing of it, not even which
sections hold something. One file each, so that a confidential section is sealed alone and a private one stays readable:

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
top-level key `dossier`, `{"reach": "own"}`):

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

**A confidential section's lines are never printed**, by any command, at any reach: what a command prints, a cloud model
may read. `brain owner show` gives its id, class, state and number of lines and, with `--json`, its `home` (`local` when
the file says none, null when it is not one of the two) and its `updated` (null when it is not a day), and nothing else
of the file. Its owner opens it, or a local model's session does. An error there gives the path of a value that is not
valid, never the value; a key the engine does not know is placed (in `lines[0]`, else in the file), never named: YAML
reads `- a fact: its detail` as one (write it as `- {text: "a fact: its detail"}`).

## The commands

All three only read.

- `brain owner show [--reach R] [--section ID] [--json]`: the card as a session at that reach receives it (`own` by
  default), the names of the known fields that reach leaves out, and of those whose value breaks the format, then, at `own` and `personal`, the sections that hold something.
  At `everywhere` one line says that the dossier is not received (`"dossier": null` in JSON). `--section` prints one
  section's lines, when its class allows it. Exit 1 when a file breaks its format; 2 for a `--section` at `everywhere`,
  before any file is read, or for an id that is no section's.
- `brain owner check [--json]`: exit 1 on an error, 0 with warnings alone.
- `brain owner sections [--json]`: the vocabulary above, from the engine alone; it reads no brain.

| `brain owner check` | |
|---|---|
| Error | a file that is no document of its format, a secret included; a schema not kept; a person that `members.yaml` does not hold (when there is one); an amount of money in a constraint; a class under its section's floor, or a `class` or `section` key in another spelling; a section file named otherwise than its `section`; a line with neither text nor ref; a confidential section that is not empty (a comment counts) and that git tracks in clear, its clear file still in git once it is sealed included; another file in the dossier's folder; a folder that cannot be read |
| Warning | a priority set more than 14 days ago; a source read after the card's `updated`, or changed on this machine since it was read; an `updated` in the future; a card over 40 lines once rendered |

An amount of money is digits beside a common currency, its sign, code or name, before or after them (`EUR 500`, `2M€`,
`euros 500`, `500 Swiss francs`). The check reads no meaning, so it has limits both ways:

- it lets through a `k` alone (`a 5k run`, and `a budget of 55k` with it), bare `pounds`, a weight (`£20`, `20 GBP` and
  `20 pounds sterling` are amounts), an amount in words (`five hundred euros`), a slang or a rarer currency (`500
  bucks`), and in lower case a code that is also a word or a term (`cad`, `sek`, `inr`, `try`);
- it refuses digits that count something else beside a currency (`3 CAD drawings`, `5 cents of doubt`): write the count
  in words.

An unknown key is kept and noted; in strict mode (CI) it is an error, as for every format ([formats.md](formats.md)).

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

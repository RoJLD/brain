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

| Reach | The sessions that receive it | The fields |
|---|---|---|
| `everywhere` | every session on the owner's machines, an employer's project included | `v`, `person`, `updated`, `level`, `way_of_working` |
| `own` | the sessions of the owner's own spheres, and of a folder the registry does not know | `priority`, `pushback`, `goals`, `constraints`, `sources` |
| `personal` | the sessions of the personal sphere only | none in version 1 |

A session receives the fields of its reach and of the wider ones above it. A field, or a key inside a field, that this
engine does not know has no known reach: it stays in the file and shows at `personal` only, so an older engine never
sends a newer brain's field too far.

## The dossier

One file per section, `notes/owner/dossier/<section>.yaml`, in the repo that holds it (`brain --project <its id> owner
...` reads another repo's). One file each, so that a confidential section is sealed alone and a private one stays
readable:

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

A section without a file, or without a line, is empty. A sealed one is `<section>.yaml.age` (`.gpg` or `.pgp` too): the
engine says it is there and reads nothing of it.

### The sections

The ids are frozen: one may be added, none is renamed. `brain owner sections` prints this table, and `--json` gives it
to a program (the contract `owner-sections`):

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

A file's class is its floor, or the stricter one it declares. A section or a class this engine does not know counts as
confidential.

**A confidential section's lines are never printed**, by any command: what a command prints, a cloud model may read.
`brain owner show` gives its state and its number of lines; its owner opens the file, or a local model's session does.
A key the engine does not know there is placed, never named: YAML reads `- a fact: its detail` as one (write it as
`- {text: "a fact: its detail"}`).

## The commands

All three only read.

- `brain owner show [--reach R] [--section ID] [--json]`: the card as a session at that reach receives it (`own` by
  default), the names of the fields left out, then the sections that hold something. `--section` prints one section's
  lines, when its class allows it. Exit 1 when a file breaks its format.
- `brain owner check [--json]`: exit 1 on an error, 0 with warnings alone.
- `brain owner sections [--json]`: the vocabulary above, from the engine alone; it reads no brain.

| `brain owner check` | |
|---|---|
| Error | a schema not kept; a `v` above the engine's; a person that `members.yaml` does not hold (when there is one); an amount of money in a constraint; a class under its section's floor; a section file named otherwise than its `section`; a line with neither text nor ref; a confidential section that holds a line and that git tracks in clear; a secret |
| Warning | a priority set more than 14 days ago; a source read after the card's `updated`, or changed on this machine since it was read; an `updated` in the future; a card over 40 lines once rendered |

An unknown key is kept and noted; in strict mode (CI) it is an error, as for every format ([formats.md](formats.md)).

## What never reaches a public repo

`brain check --public` refuses any file under a `notes/owner/` folder, whatever it holds, and the guard refuses the
commit that would record it. The owner's name itself is refused in a public repo's files, commit messages and pull
request texts ([guards.md](guards.md#a-public-repos-commits-a-chained-push-heredocs), `public:commit` and
`public:message`).

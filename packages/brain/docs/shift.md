# A shift's data and its sheet

(The code is `brain/shiftsheet.py`, read by `brain shift check`; the schema is `brain/schemas/shift.schema.json`.)

A shift is a planned series of gestures a person plays from a sheet, block by block: a disk moved, a server restarted.
The sheet is prose, for the person. A planner needs a few lines of data beside it: how long it takes, which hours are
forbidden, what it touches, where one may stop. This is the format of those lines, and the check that the sheet and
its data say the same thing.

**It plays nothing and approves nothing.** « The sheet and its data agree » is not « ready », and still less a go.

## The format

```yaml
v: 1
id: lab-db-move
title: Move the lab's database to the new disk
class: heavy                       # no way back, or it cuts an access; else light
requires: [ada, lab-pc, on-site]   # who and what must be there
touches: [lab-db, lab-disk]        # names of the project's own list
watch_h: 24                        # nothing else touches the same things for 24 h after it; 0: none
after: [{shift: lab-db-restart, delay_h: 24}]
tz: Europe/Paris                   # required with forbidden hours
forbidden: ["02:30-05:30"]         # every day; an end before its start is the next day's
steps:
  - {id: block-0, min: null, stop: true, then_within_h: 2}   # null: not known, never guessed
  - {id: block-1, min: 15, stop: false, wait_min: 15}        # stop: one may stop after it
  - {id: block-2, min: 5, stop: true}
outside: ["Block back-1"]          # a block of the sheet that is no step: a way back, another shift's
conditions:
  - {probe: node_ready, arg: lab-pc}         # a probe of the project's catalogue, by name
  - {human: the old disk is unplugged}       # what only a person can confirm
frozen: [{file: move.sh, sha256: "<64 hexadecimal digits>"}]
act: lab-db-move.freeze.md         # the record of the freeze; null: not frozen yet
repo:                              # null when it takes nothing from a git repo
  base: "abc1234"                  # the main branch when it was frozen
  branch: feat/db-disk             # the branch it merges, and the commit it was at; both null: none
  head: "def5678"
  paths: ["charts/db/**"]          # a change to these on the main branch breaks the freeze
```

- **What is not known is written.** Every key above is required but `tz`, `outside`, `block_word` and, in a step,
  `heading`, `then_within_h` and `wait_min`: an empty list or `null` says « none » or « not known »; a key left out
  is an error, so a forgotten `touches` cannot hide a conflict.
- **No slot.** Neither the data nor the blocks say when the shift is played: a sheet whose hour moves changes its hash,
  and falls out of its freeze for nothing. Write « block 1, after the go ». The check does not look for one.
- **What the freeze stands on is written, not judged.** `act`, `frozen` and `repo` give a project's own tool what it
  needs to say whether the freeze still holds. This check reads the hashes and stops there: it opens neither the repo
  nor the act, which has no hash here because it names the sheet's.
- **A condition is never a command.** It names a probe, or says what a person confirms. Any other key in it is
  refused, in every mode, so reading a sheet can start nothing.

## Where it lives

- **In the sheet**, a `.md` file: its YAML front matter, between two lines `---` at the top. One hash freezes both.
- **Beside a sheet already frozen**, which is never changed: a `.yaml` file with one more key,
  `sheet: {file: <path>, sha256: <digits>}`. Every path is relative to the file that holds the data.

One sheet may hold two shifts (day A, day B): two data files, each naming the other's blocks in `outside`.

## What the check refuses

`brain shift check FILE...` exits 1 when one file is refused, and says each reason:

- a step with no heading in the sheet, or with several;
- a block of the sheet that is neither a step nor in `outside`;
- a `sheet` or `frozen` file that is missing, or whose SHA-256 is another. A sheet that changed is not read further;
- a path that is not relative (a root, a drive, a network host), or holds a control character: it is never opened;
- a sheet whose code fence is never closed: the blocks after it would be code, and lost without a word;
- a key missing, of the wrong type, or written twice; a hash cut short;
- a condition that names neither a probe nor a person, or anything else besides;
- a `repo` with a branch and no head, or a head and no branch;
- a last step with `stop: false`, a step's id used twice, forbidden hours with no `tz`, a shift after itself.

A **block** is a heading that starts with `block_word` (default `Block`; `Bloc` for a sheet in French), then its label:
`## Block 2: read the bucket` is `block-2`. The label ends at a colon, a bracket or a spaced dash. A line in a code
fence is no heading. A step whose id is not its block's gives `heading`, the start of any heading of the sheet.

An unknown key is a newer brain's: noted in read mode, refused in strict mode (CI). `--json` prints each file's report:
`file`, `id`, `steps`, `unknown_min` (the steps whose duration is not known), `errors`, `notes`.

## The names in the French design

The format was designed in French; each key keeps the rule it had there.

| Here | In the design |
|---|---|
| `v`, `id`, `min`, `arg`, `sha256` | the same |
| `title` | `titre` |
| `class`: `heavy`, `light` | `classe` : `lourd`, `leger` |
| `requires`; `on-site` | `exige` ; `sur-place` |
| `touches` | `touche` |
| `watch_h` | `observe_h` |
| `after`: `shift`, `delay_h` | `apres` : `quart`, `delai_h` |
| `forbidden` | `interdit` |
| `steps`: `stop`, `then_within_h`, `wait_min` | `etapes` : `arret`, `suite_avant_h`, `attendre_min` |
| `conditions`: `probe`, `human` | `conditions` : `sonde`, `humain` |
| `frozen`: `file` | `gele` : `fichier` |
| `act` | `acte` |
| `repo`: `base`, `branch`, `head`, `paths` | `depot` : `base`, `branche`, `tete`, `chemins` |

Added here: `tz` (the design's hours were all of one place), `sheet` (the design asked for the file beside a frozen
sheet without naming the key), `block_word`, `heading` and `outside` (what the check needs to read a real sheet).

# The cockpit: commands, terminal, themes, French, text view

What runs from the cockpit, and how the cockpit is shown. Its tabs are in [cockpit-boards.md](cockpit-boards.md), its scope,
search and views in [cockpit.md](cockpit.md).

## A command is a block

A detail shows each of its commands whole, in a frame that says its folder and its shell.

| Key | What it does |
|---|---|
| `c` | copies the command, by the terminal (OSC 52) and by the desktop's own tool when there is one; refused when it holds a character a terminal acts on or does not show, or a word that Windows PowerShell 5.1 would change (a double quote in it, an empty word) |
| `T` | opens a terminal in its folder, nothing typed in it |
| `Enter`, or `A` | runs it, after the confirmation |

What is copied is the command as its entry wrote it, or quoted for the shell the block names. Marking the entry done is not
in it: only a run from here does that, once the command succeeded.

Where a command comes from decides what may run it:

| From | In the cockpit |
|---|---|
| A brain command, or the brain's installer | run after a confirmation that shows it whole |
| A call that was refused, by a guard or by a permission rule | copied, whatever the key; only a rule you grant lets it run |
| The same, queued as an action (`brain queue add --kind action --guard REF`) | by its command: a brain or installer command runs after the confirmation, which says a guard refused it; any other is copied |
| A session's own command | copied, never run from here |
| A command quoted in a sentence | copied |

`brain tui --detail ID --json` lists them as `blocks`, each with its `policy`.

## Where it runs

The confirmation offers three places (`c` there copies the command):

- `y`: in the background. Its output shows as it comes in the drawer under the panels. `e` shows or hides the drawer; in it,
  the arrows change run, `c` copies the output, `x` stops the run and every process it started. What looks like a secret is
  not shown.
- `t`: in a terminal, for a command that asks a question or a password. The cockpit opens `brain queue apply ID --tty`,
  which shows the command and asks before it runs it.
- `d`: in the cockpit's own terminal, drawn in the drawer. It needs the `terminal` extra (`pip install "brain[tui,terminal]"`).
  Your keys reach the command while it runs, and `ctrl+]` gives them back to the drawer, where `x` stops the command and
  `Enter` types again. If it ends while you type, your keys do nothing until `Enter` or `Escape`. Only a command you
  confirmed runs there, never a shell. `typing: off` in the settings (`,`) shows its output alone.

Leaving the cockpit while a command runs asks first: stay, or stop it and leave.

The output of `t` and `d` is neither kept nor logged: the ledger says that the command ran, and its exit code.

`terminal` in the settings says which terminal opens:

| Value | Opens |
|---|---|
| `auto` | Windows Terminal, else PowerShell; Terminal on macOS; the desktop's terminal on Linux; over SSH, as `suspend` |
| `wt`, `powershell` | that one |
| `suspend` | no window: the cockpit leaves the screen while the command runs, then comes back |
| a command with `{cwd}` | yours, as `kitty --directory {cwd} {command}` |

## Themes

`ctrl+p` lists every theme, `high-contrast` among them. « + Import a theme » takes a YAML file, or starts one from a template
with what each colour paints. An imported theme is kept in `$BRAIN_HOME/themes/`. The settings name three favourites, on
`F6`, `F7` and `F8`.

## French

The settings (`lang`), the palette or `--lang fr` put the cockpit's own words in French: titles, columns, keys, help, dialogs.
What the brain holds (a title, an identifier, a command, a state read from a file) is never translated. The words are in
`src/brain/words/cockpit-fr.yaml`; a test fails when one the code marks for translation is missing, or when a panel's
English help changed since. It does not see a sentence the code never marked.

## Without colours, glyphs or a full screen

- `NO_COLOR=1` takes the colours away. A level also has its sign: `!` to watch, `!!` critical.
- `icons` in the settings: `words` writes « copy » where a glyph stood. `auto` does it in a terminal known to lack the glyphs.
- `brain tui --changes` is for a screen reader. It prints the text view once, then adds only what changed, with the time, and
  never redraws the screen.

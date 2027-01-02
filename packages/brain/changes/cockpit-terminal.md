section: Added

- Each command of a cockpit's detail is a block that says its folder, its shell and what may run it: copy it, open a terminal
  there, or run it after the confirmation. A session's own command and one a guard refused are only copied
  (`wi-brain-tui-command-blocks`).
- What an action prints shows as it comes in a drawer under the panels, where it can be stopped and copied. A command that
  asks a question runs in a terminal (`brain queue apply ID --tty`) or in the cockpit's own, with the new `terminal` extra:
  your keys reach the command you confirmed, never a shell, and `typing: off` shows its output alone
  (`wi-brain-tui-embedded-terminal`).
- The cockpit speaks French: `--lang fr`, the palette or the settings (`wi-brain-tui-i18n`).
- Themes: a high-contrast one, yours imported from a file, three favourites on `F6` to `F8` (`wi-brain-tui-themes`).
- `brain tui --changes` prints the text view once, then only what changed, for a screen reader; signs beside the levels'
  colours, and words in place of glyphs where a terminal lacks them (`wi-brain-tui-accessibility`).

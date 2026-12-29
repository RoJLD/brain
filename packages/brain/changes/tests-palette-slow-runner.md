section: Fixes

- The engine's tests: those of the cockpit's column chooser and palette (`test_tui_palette.py`) wait for the state they
  check, 15 seconds at most, instead of a fixed pause that a slow runner outlasts.

section: Fixes

- `brain test` in a Python without pytest (an ordinary install leaves it out) says so and gives the line to install it,
  where `brain gate` and the merge queue quote it (`wi-brain-install-keeps-dev`).
- A `personal.json` written by Windows PowerShell 5.1, with a byte-order mark, is read by the engine as by the installer
  and the hooks; before, the engine found no personal brain (`wi-brain-installer-root-readers-agree`).
- A brain made by `brain init` classifies `members.yaml` from the start (`wi-brain-template-members-rule`).

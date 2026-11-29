section: Upgrade

1. **Install the engine**, in your own terminal, not from a Claude Code session: `brain update`, then `y`. It installs
   the tag, writes `engine.pin`, commits `config.json` and runs `brain sync`. A brain whose `config.json` declares
   `engine.installer`: merge the PR that moves `engine.pin`, then `brain release apply` instead. Set the new
   `branches` keys (`idle_days`, `delete_on_merge`, `archive`) only after the pin moves: an engine older than 0.7.2
   notes them, and its strict check (CI, `BRAIN_STRICT=1`) refuses a file that holds them; `alerts: levels: {branch:
   ...}` in projects.yaml is refused by an older engine in every mode (`wi-brain-repo-auto-delete-branches`).
2. **Restart the Claude Code sessions**, so that they run the hooks `brain sync` rendered.
3. **Refresh the public stamp**: a stamp is valid only under the engine that made it, so the push guard refuses the
   old one. `brain update` and the installer's `-Apply` refresh them (`brain check --public --refresh`); by hand,
   `brain check --public --history` in a checkout they skipped, before its next push.

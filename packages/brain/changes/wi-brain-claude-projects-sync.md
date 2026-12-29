section: Added

- `brain cloud`: the Claude projects whose threads keep notes on the courier's branch (`config.json` `coordination.courier.projects`).
  `brain cloud close NAME` gives the sentence to paste in a project's chat, then says « ready to close » once the project
  itself checked that nothing is missing and no page changed since; `brain cloud resume NAME` gives the sentence to paste in a new
  project, on any account. It writes nothing ([docs/cloud.md](docs/cloud.md); `wi-brain-claude-projects-sync`).

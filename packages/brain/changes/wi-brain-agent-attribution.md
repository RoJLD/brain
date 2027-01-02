section: Added

- Each action record says who acted: `actor`, the agent (claude, cursor...), its client, and what that name rests on
  (the client's own hook, its transcript, or its word). Records written before stay as they are, and the graph's
  Action nodes name the agent and the client of the new ones only. An older engine's `brain record ar --import` and
  `brain record backfill` stop at a record that carries `actor`, after a rollback too: import new records once the
  brain's CI runs this engine (docs/formats.md, « Who acted »).
- The Brain's MCP server counts every tool call by client, over HTTP too, where it now gives each client an
  `Mcp-Session-Id`; never an argument nor an answer, and nothing under `BRAIN_CAPTURE=0`. `brain usage` shows the
  calls of the agents whose transcripts it cannot read (docs/mcp.md, « Who called »; `wi-brain-agent-attribution`).

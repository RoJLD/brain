section: Added

- Each action record says who acted: `actor`, the agent (claude, cursor...), its client, and what that name rests on
  (the client's own hook, its transcript, or its word). Records written before stay as they are and read from their
  session's tool; the graph's Action nodes carry the agent and the client. A brain whose CI runs an older engine in
  strict mode imports new action records once that CI runs this one (docs/formats.md, « Who acted »).
- The Brain's MCP server counts every tool call by client, over HTTP too, where it now gives each client an
  `Mcp-Session-Id`; never an argument nor an answer. `brain usage` shows the calls of the agents whose transcripts it
  cannot read (docs/mcp.md, « Who called »; `wi-brain-agent-attribution`).

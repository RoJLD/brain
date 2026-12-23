section: Fixes

- `brain_spec_show` of `brain mcp serve`, and `brain spec show` by an id: a Doc id's path and a node's anchor stay
  inside the project, and so does a relative path that goes through a link. A full path (with its drive on Windows) or
  one with a `..` part, typed after `brain spec show`, opens as it did (`wi-brain-mcp-doc-path-in-root`).

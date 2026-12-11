section: Added

- The YAML memo of `research_graph.yamlio` may live on disk, across processes, within `yamlio.disk_cache(DIR,
  allow)`: a file a process has not parsed yet is read back from its entry when that entry was made from the same
  path, size and modification time by the same parser (layout version, loader, PyYAML's and research-graph's
  versions; a racy write checked against the text's digest, as in memory), else parsed and its entry written whole.
  Only a file `allow` accepts goes to disk; a refused one (or one `allow` raises on) stays in memory and its old entry
  is removed. Entries are read back by an unpickler that builds the types of a safe YAML load and refuses any other
  class; a cache that cannot be read or written is skipped; each process's first write sweeps the folder (entries
  older than 30 days, then the oldest past `DISK_MAX_BYTES`, 256 MiB); `RESEARCH_GRAPH_YAML_CACHE=0` turns it off
  (`wi-brain-perf-budgets`).

section: Added

- The YAML memo of `research_graph.yamlio` may live on disk, across processes: within `yamlio.disk_cache(DIR)` or
  under `RESEARCH_GRAPH_YAML_CACHE=DIR`, a store file a process has not parsed yet is read back from its entry when
  that entry was made from the same path, size and modification time (a racy write checked against the text's
  digest, as in memory), else parsed and its entry written whole. An entry is read back by an unpickler that builds
  the types of a safe YAML load and refuses any other class; a cache that cannot be read or written is skipped;
  entries not rewritten for 30 days are swept once a day; `RESEARCH_GRAPH_YAML_CACHE=0` turns it off
  (`wi-brain-perf-budgets`).

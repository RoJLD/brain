section: Added

- A read index: a command's run keeps what a read builds in `<BRAIN_HOME>/cache/index` (research_graph.snapshots), a
  store's graph, the other stores' nodes its edges name and the records per kind, read back while their files are
  unchanged (each folder's names, sizes and times, one listing per folder). Its gate (`brain.yamlcache.gates`) admits
  files up to confidential while the index's folder is classed sealed or stricter; a sealed, resident, secret, tenant
  or unknown class never goes there, nor anything when the classes cannot be read; the YAML cache keeps its private
  ceiling. A read under the gate's same fingerprint takes the verdict its snapshot was written under. On a store of
  one file per item, measured back to back on the measuring machine (p50): `brain item show` 10.7 s to 0.84 s,
  `brain items` 7.5 s to 0.79 s, `brain next` 11.8 s to 3.5 s, `brain queue` 20.2 s to 7.4 s; the read commands still
  break their 300 ms budget, docs/performance.md says why (`wi-brain-perf-budgets`).

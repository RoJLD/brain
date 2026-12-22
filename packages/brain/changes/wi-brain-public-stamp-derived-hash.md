section: Changes

- The public check's stamp is keyed by the denied terms as they match, apart from the other rules
  (`wi-brain-public-stamp-derived-hash`): a registry's change that adds no term keeps every stamp, and the public names a
  term may lie in now count among the rules. The stamp is `v` 3: an older engine refuses it as a newer brain's, this one
  refuses an older one. `brain merge-ready` (and `brain ship`) checks again by itself a head stamped once whose stamp no
  longer holds, its files and every commit its base lacks, and stamps it anew when it is green; a head never stamped
  still blocks.

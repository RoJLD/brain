section: Changes

- Readers tolerate what a later minor may add to a typology pack (`wi-brain-gp1-reader-leniency`, GP-1,
  docs/typologies.md « Readers tolerate, writers refuse »): a stage gate given as a mapping (`{id, text, check}`) is
  a note in read mode, read as its text, and a clause of done whose `evidence` this engine does not know is a note
  that `brain item clauses` lists; both stay errors in strict mode (CI) and in the engine's own files. The writers
  refuse them whatever the mode: `brain item close` refuses a done item that takes such a clause (`brain update`),
  and `brain typologies propose --apply` writes into no pack that holds one.

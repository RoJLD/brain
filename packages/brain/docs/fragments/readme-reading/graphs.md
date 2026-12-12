brain graphs [--project P | --all] [--json]    # every graph in one list: each store's layers grouped by speciality
                                               # (counts, written or generated, last commit), the catalogue's layers
                                               # it lacks, the code index, docgraph documents, the source files
                                               # (docs/graphs.md)
brain graphs --atlas [--project P | --all] [--json]
                                               # the graph atlas: what each graph is (typology, role, specialities,
                                               # backend, freshness and its reason, writer, readers), the shape of
                                               # each edge type, the relations (docs/graphs.md « The atlas »)
brain graphs search WORDS [--layer L] [--project P | --all] [--json]
                                               # every word in the nodes of every graph layer (ids, types, titles,
                                               # props), ranked by bm25 from one local FTS5 index rebuilt when a
                                               # store changes (docs/graphs.md « Searching the graphs »)
brain graphs pin PROJECT --from CLONE --ref REF [--graphs PATH] [--lenses PATH]
                                               # a read project's graph and lens registries pinned at a commit
                                               # (git show only) to $BRAIN_HOME/atlas/; the atlas reads them
                                               # (docs/graphs.md « A read project's registries »)

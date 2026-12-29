section: Fixes

- The check `screen.drawing` of `brain audit`: a screen sheet nested too deep for the parser is said, where it ended
  the audit in a traceback; a picture kept in Git LFS is judged by the hash its pointer names, where it read as not the
  one hashed; a picture or a drawn file over 32 MiB, and a sheet over 1,048,576 characters, are said and not judged
  (`wi-brain-drawings-review-lows`; docs/tests-graph.md).

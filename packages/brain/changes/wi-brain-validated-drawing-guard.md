section: Added

- A validated drawing is what a screen is judged against (`brain.drawings`, docs/tests-graph.md). `brain audit` reads
  the `drawing` of each screen sheet of a repo (`screens/*.screen.json`, a trial format) and says which screens name no
  validated drawing, do not list what they have not taken from it, or carry no accepted comparison that still holds,
  the drawing and the files that draw the screen unchanged since
  (check `screen.drawing`, info: on a touched sheet in `brain audit --diff`; ruleset 16). A repo with no such sheet is
  not measured.
- `brain close` and `brain item close` print one line for an item that has a mockup (`props.mockup`) and says neither
  how the delivery compares with it (`props.mockup_compared`) nor what it still misses (`props.mockup_gaps`). The
  software pack's definition of done gains the clause. Nothing is refused.

section: Added

- `brain shift check FILE...`: a shift's sheet and its data say the same thing. A shift, a planned series of gestures a
  person plays from a sheet, carries its steps, durations, stops, forbidden hours, what it touches and what must hold
  before it as data (the format `shift`, v 1): the sheet's front matter, or a file beside a sheet already frozen. The
  check refuses a step with no heading, a block with no step, a hash that is not the file's, and a condition that is
  a command. It reads only, and plays nothing (`docs/shift.md`).

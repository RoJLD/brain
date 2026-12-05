section: Added

- `brain sample [--for D] [--every S] [--out FILE] [--json]` and `brain sample --read FILE` (`wi-brain-sample-manual`):
  the machine sampled every S for D, one JSON line a sample of the new format `sample` (`sample.schema.json`, v 1):
  the CPU and its busiest core, the committed and available memory, each fixed drive's free space, the disk and
  network I/O, and one process snapshot (the top 5 processes by CPU and by memory with their ancestors, names only);
  then the peaks and what was on top of the CPU. On Windows the snapshot is one `NtQuerySystemInformation` call
  (~0.02 s for 650 processes). A measure that cannot be read is left out, never 0; a reader skips a key it does not
  know.

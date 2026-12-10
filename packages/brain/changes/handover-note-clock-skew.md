section: Fixes

- A coordinator's hand-over note written a moment ago is read on Windows under Python 3.10 to 3.12: there `time.time()` reads a coarser clock than the file's mtime, so the note could look a few microseconds ahead and the guards (the archive leftovers gate, the Remote Control handover) took it as not written yet. A note up to two seconds ahead is now; one hours ahead is still not read (`guards.CLOCK_SKEW_S`).

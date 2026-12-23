section: Added

- `brain agenda --ics FILE` writes the owner's tasks as an iCalendar file (RFC 5545 VTODO, the mapping of
  `docs/formats.md`, « Task fields »), for a calendar or a task application to read; `-` prints it. It only reads the
  stores, and nothing comes back from the application. The projects under a class floor of confidential or stricter
  are left out, and a file that is no calendar is never replaced. A recurring task keeps its `RRULE` when an
  application can repeat it rightly, and always its rule as written in `X-BRAIN-EVERY` (`wi-brain-tasks-interop`).

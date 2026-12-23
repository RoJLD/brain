section: Added

- A session's report says what it did with each item it names, read at zero token: `delivered` (a merged pull request it
  opened names the item), `acted` (a `brain item` command wrote it, proven by the line the command prints), `assigned`
  (its brief names it, or it claimed it) or only `mentioned`. The worked ones come first and are never cut; the cut at 20 takes the
  mentioned ones first (`wi-brain-session-item-links`).
  - `brain sessions tree` prints each child's items with their role, `brain sessions show` all of them by role, and for
    a session that started others, its children's items. `--json` carries the new keys.
  - `brain tui --detail` and the cockpit's detail: a session lists the items it worked on with their state and pull
    request, and those of the sessions it started, by wave; `o` opens an item. An item lists the sessions that worked on
    it, archived ones included. A session off the panel opens by its id or its name.
  - `sessions/<id>.report.json` gains two optional keys, its `v` still 1: `roles` (an item's id to its role) and, on a
    pull request the session opened, `items` (the ids it names). `items` stays a list of ids; a report written by an
    earlier engine reads as before.

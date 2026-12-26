section: Added

- **`brain update --to vX.Y.Z`: back to a version this machine kept.** Each update keeps the versions before it in
  their own slots, but going back to one took a Python call by hand. The option prints its plan, then on the owner's
  yes switches to that version with no download, and moves `engine.pin` with it as an update does. The version is first
  asked whether it reads this brain and this machine's files: when a newer format says no, nothing changes and the plan
  names the file. `brain update --check` lists the versions kept. As `brain update`, it never runs from a Claude Code
  session.

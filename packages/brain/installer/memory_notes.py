"""install.ps1's memory step: the personal brain's notes into this machine's project folders, and back (-ExportMemory).

    python -I memory_notes.py import --personal DIR [--apply]
    python -I memory_notes.py export --personal DIR

Both follow the memory sync's own rules (brain.memory, brain.memorykeys, of the engine this installer ships with),
never a copy of them:

- ``import`` copies a note of ``memory/<key>`` this machine lacks into the project folder of that key when the folder
  exists here (``BRAIN_MEMORY_MAP`` read); another machine's key creates nothing and is said. A local note is never
  overwritten. A plan without ``--apply``.
- ``export`` writes this machine's notes into the personal brain's checkout, for a PR by hand: only those of a key the
  sync recognizes, each after the secret scan (a note with a hit stays here, its line and pattern named, never its
  text). A note of the brain is replaced only when this machine's last sync says that it alone changed it; otherwise
  this machine's version goes beside it as ``<name>.conflict-<machine>.md``, and a newer one in the brain is kept.
  The checkout's file is the brain's note, an edit not committed included: an earlier export not committed yet counts
  as one, and a note edited again since goes beside it.

The import needs the standard library alone (a first plan runs before the brain command's venv exists); the export
needs the engine's dependencies.

Exit: 0; 1 when a note was held by the secret scan; 2 on a usage error; 3 when this Python has not what the export
needs.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))   # this installer's own engine

from brain import memorykeys  # noqa: E402


def say(what: str, text: str) -> None:
    print(f"{what:<8} {text}")


def shared_notes(folder: Path) -> list[Path]:
    """A key's notes in the personal brain, the conflict copies left out (the PR's reviewer merges them)."""
    return [f for f in sorted(folder.glob("*.md")) if f.is_file() and not memorykeys.CONFLICT_RX.search(f.name)]


def import_notes(brain: Path, apply: bool) -> int:
    root = brain / "memory"
    for folder in sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []:
        notes = shared_notes(folder)
        here = memorykeys.local_dir(folder.name)
        if here is None:
            if notes:
                say("skip", f"memory {folder.name}: {len(notes)} note(s), no such project folder on this machine (the "
                            "memory sync brings them once it exists; BRAIN_MEMORY_MAP names a project's key here)")
            continue
        for note in notes:
            to = here / note.name
            if to.exists():
                continue
            say("memory", str(to))
            if apply:
                here.mkdir(parents=True, exist_ok=True)
                to.write_bytes(note.read_bytes())
    return 0


def shared_keys(brain: Path) -> set[str]:
    """The keys with a note committed in the brain, as the sync counts main's (a folder an earlier installer's export
    left there uncommitted is none); without a commit to read, the folders that hold a note."""
    try:
        p = subprocess.run(["git", "-C", str(brain), "ls-tree", "-r", "-z", "--name-only", "HEAD", "--", "memory/"],
                           capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
    except (OSError, subprocess.SubprocessError):
        p = None
    if p and p.returncode == 0:
        paths = [f.split("/") for f in p.stdout.decode("utf-8", "replace").split("\0")]
        return {parts[1] for parts in paths if len(parts) == 3 and parts[2].endswith(".md")}
    root = brain / "memory"
    return {d.name for d in root.iterdir() if d.is_dir() and shared_notes(d)} if root.is_dir() else set()


def export_note(k: str, file: Path, root: Path, entry: dict) -> bool:
    """One note into the brain's checkout, as the sync decides it; False when the secret scan holds it here."""
    from brain import memory, secretscan

    data, to = memory.normalize(file.read_bytes()), root / k
    main = memory.blob_id(memory.normalize(to.read_bytes())) if to.is_file() else None
    action, _ = memory.decide(memory.blob_id(data), main, entry, set())
    if action not in ("export", "conflict"):
        if action != "same":
            say("keep", f"{to}: the brain's is the later one")
        return True
    hits = secretscan.scan_lines(data.decode("utf-8", "replace"))
    if hits:
        where = ", ".join(f"{k}:{line} {pattern}" for line, pattern in hits)
        say("held", f"{where}: a secret pattern, the note stays on this machine")
        return False
    if action == "conflict":
        to = to.with_name(f"{to.stem}.conflict-{memory.machine()}.md")
    to.parent.mkdir(parents=True, exist_ok=True)
    to.write_bytes(data)
    say("exported" if action == "export" else "conflict",
        f"{file} -> {to}" + ("" if action == "export" else " (merge it into the brain's note, then delete it)"))
    return True


def export_notes(brain: Path) -> int:
    try:
        import yaml  # noqa: F401 (the registry of the recognized keys: said here, before any note moves)

        from brain import memory
    except ImportError as exc:
        say("failed", f"nothing exported: {exc}; the export runs on the brain command's Python (install.ps1 -Apply "
                      "installs it)")
        return 3
    os.environ["BRAIN_PERSONAL"] = str(brain)   # the registry read for the recognized keys: this brain's
    notes = memorykeys.local_notes()
    keys = [k.split("/", 1)[0] for k in notes]
    known = memorykeys.recognized_keys(set(keys), shared_keys(brain))
    entries = memory.load_state().get("notes") or {}
    sent = [export_note(k, file, brain / "memory", entries.get(k) or {}) for k, file in sorted(notes.items())
            if k.split("/", 1)[0] in known]
    for key in sorted(set(keys) - known):
        say("skip", f"memory {key}: {keys.count(key)} note(s) of a folder no project of the brain claims, kept on this "
                    "machine (register the project, or map the key in BRAIN_MEMORY_MAP)")
    return 0 if all(sent) else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="memory_notes.py", description=__doc__.split("\n", 1)[0])
    ap.add_argument("way", choices=("import", "export"))
    ap.add_argument("--personal", required=True, type=Path, help="the personal brain's folder")
    ap.add_argument("--apply", action="store_true", help="import: write the notes (a plan without it)")
    args = ap.parse_args(argv)
    if not (args.personal / "config.json").is_file():
        ap.error(f"--personal {args.personal}: no config.json there")
    return import_notes(args.personal, args.apply) if args.way == "import" else export_notes(args.personal)


if __name__ == "__main__":
    sys.exit(main())

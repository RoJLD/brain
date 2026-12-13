"""One memory sync's pass over the notes and its export (brain.memory: the sync, both ways; its module docstring).

:func:`notes_pass` reads the notes here and on ``main``; :meth:`Pass.note` decides each note's action
(:func:`brain.memory.decide`) and does it: imported here, exported to the machine's branch, or both sides of a
conflict kept; :func:`export` pushes the files with a lease and opens or updates the PR; :func:`prune` keeps two weeks
of the state. Every helper of brain.memory is looked up there when called, so a test that replaces one replaces it here
too.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from . import memory, secretscan


@dataclass
class Pass:
    """One sync's pass over the notes: each note's action decided (:func:`brain.memory.decide`), and what it does:
    imported here, exported to the machine's branch (``files``, ``changes``), or both sides of a conflict kept
    (``conflicts``)."""
    s: memory.Sync
    state: dict
    report: memory.Report
    entries: dict
    local: dict[str, bytes]
    on_main: dict[str, str]
    history: dict[str, set[str]]
    notes: dict[str, Path]
    snap: dict
    known: set[str]
    left: list[str]
    keys: list[str] = field(default_factory=list)
    do_import: bool = True
    dry_run: bool = False
    exporting: bool = False
    files: dict[str, bytes] = field(default_factory=dict)
    changes: list[tuple[str, str]] = field(default_factory=list)
    conflicts: list[tuple[str, str]] = field(default_factory=list)

    def note(self, k: str) -> None:
        if k.split("/", 1)[0] not in self.known:   # a key no project claims: kept here, never exported
            self.report.actions[k] = "unmapped"
            return
        lb = memory.blob_id(self.local[k]) if k in self.local else None
        mb = self.on_main.get(k)
        entry = dict(self.entries.get(k) or {})
        action, base = memory.decide(lb, mb, entry, self.history.get(k, set()), self.s.conflict_open,
                                     self.s.conflict_merged)
        self.report.actions[k] = action
        if action in ("export", "conflict") and self._secret(k):
            return
        if action in ("same", "import", "resolved"):
            self._in(k, action, mb)
        elif action == "export":
            self._out(k, lb, mb, base)
        elif action == "conflict":
            self._both(k, lb, mb, base, entry)

    def _secret(self, k: str) -> bool:
        """The secret scan, note by note: a hit keeps that note here alone (True)."""
        hits = secretscan.scan_lines(self.local[k].decode("utf-8", "replace"))
        if hits:
            self.report.actions[k] = "secret"
            self.report.hits += [f"{k}:{line} {pattern}" for line, pattern in hits]
        return bool(hits)

    def _in(self, k: str, action: str, mb: str | None) -> None:
        """A note in sync, or main's version to import (unless the import is off): main's is the base."""
        if action != "same":
            if not self.do_import:
                return
            if not self.dry_run:
                memory._import(self.s, k, mb, self.notes, self.state, self.snap)
            self.report.imported.append(k)
        self.entries[k] = {"base": mb}

    def _out(self, k: str, lb: str | None, mb: str | None, base: str | None) -> None:
        """This machine's version to export."""
        self.files[f"memory/{k}"] = self.local[k]
        self.changes.append((f"memory/{k}", "new" if mb is None else "edited"))
        if self.exporting:   # what was sent: once main holds it, it is the base (decide)
            self.entries[k] = {"base": base, "sent": lb} if base else {"sent": lb}

    def _both(self, k: str, lb: str | None, mb: str | None, base: str | None, entry: dict) -> None:
        """A conflict: this machine's version beside main's, as its conflict copy, unless a PR someone else works on
        already carries it."""
        flagged = entry.get("conflict") or {}
        if flagged.get("local") == lb and flagged.get("main") == mb and self._elsewhere(flagged.get("branch")):
            self.report.conflicts.append(k)   # already on a PR someone else is working on: not carried again
            return
        key, name = k.split("/", 1)
        side = f"memory/{key}/{name[:-3]}.conflict-{self.s.machine}.md"
        self.files[side] = self.local[k]
        self.conflicts.append((k, f"`{self.s.machine}`'s version is `{side}`"))
        self.report.conflicts.append(k)
        if self.exporting:   # flagged only once a branch carries it: a held export flags nothing
            self.entries[k] = {"base": base, "conflict": {"local": lb, "main": mb, "branch": self.s.branch}}

    def _elsewhere(self, branch: str | None) -> bool:
        """A flagged conflict's PR this run does not supersede: a branch someone else pushed to, or reviewed."""
        s = self.s
        if not branch or branch == s.branch:
            return False
        try:
            pr = s.open_prs().get(branch)
        except (memory.SyncError, ValueError):
            return False
        return pr is not None and (branch in self.left or not s.own_head(branch, pr, self.state))


def notes_pass(s: memory.Sync, main: str, state: dict, report: memory.Report, left: list[str], *, do_import: bool,
               dry_run: bool, exporting: bool) -> Pass:
    """The pass over the notes of this machine and of ``main``: the keys recognized, their snapshot, the notes in
    order (a note of main only where its project's folder exists here); the state's entries themselves, or a copy on
    a dry run."""
    on_main = s.main_notes(main)
    history = s.history(main)
    notes = memory.local_notes()
    main_keys = {k.split("/", 1)[0] for k in on_main}
    known = memory.recognized_keys({k.split("/", 1)[0] for k in notes} | main_keys, main_keys)
    snap = memory.snapshot({k: f for k, f in notes.items() if k.split("/", 1)[0] in known})
    local = {k: memory.normalize(f.read_bytes()) for k, f in notes.items()}
    entries = state.setdefault("notes", {}) if not dry_run else dict(state.get("notes") or {})
    keys = sorted(set(local) | {k for k in on_main if memory.local_dir(k.split("/")[0]) is not None})
    return Pass(s, state, report, entries, local, on_main, history, notes, snap, known, left, keys,
                do_import=do_import, dry_run=dry_run, exporting=exporting)


def export(run: Pass, main: str, checkpoint) -> None:
    """The pass's files to the machine's branch (:func:`push`), the conflicts' branch settled, then its PR opened or
    updated (or the one the last run opened, when the branch already held them)."""
    s, state, report, entries = run.s, run.state, run.report, run.entries
    same, lease_lost = push(run, main, checkpoint)
    report.branch = s.branch
    for k in report.conflicts:   # the branch that carries them, once the lease settled it
        if (entries.get(k) or {}).get("conflict", {}).get("branch") in lease_lost:
            entries[k]["conflict"]["branch"] = s.branch
    if not same or s.branch not in (state.get("prs") or {}):  # or a PR the last run failed to open
        report.pr = s.open_pr(memory._title(s.machine, s.day, len(run.conflicts)),
                              memory.pr_body(report, run.changes, run.conflicts), state, report)
    else:
        report.pr = state["prs"][s.branch]


def push(run: Pass, main: str, checkpoint) -> tuple[bool, tuple[str, ...]]:
    """(the branch already held these files on this main, so nothing was pushed; the branches whose lease was lost):
    a commit of the files on main, pushed with a lease to the machine's branch, the next branch when someone pushed
    to it meanwhile."""
    s, state, report, files = run.s, run.state, run.report, run.files
    # the branch already holds these files on this main (the last push, from the state): no git at all
    digest = memory.blob_id(json.dumps(sorted((p, memory.blob_id(d)) for p, d in files.items())).encode("utf-8"))
    tree = ""
    lease_lost: tuple[str, ...] = ()
    while True:
        branch_head = s.heads.get(f"refs/heads/{s.branch}")
        pushed = (state.get("pushed") or {}).get(s.branch) or {}
        same = branch_head is not None and pushed == {"commit": branch_head, "main": main, "files": digest}
        if same:
            return same, lease_lost
        tree = tree or s.build(main, files)
        same = branch_head is not None and s.trees.get(f"refs/heads/{s.branch}") == tree
        if same:
            return same, lease_lost
        commit = s.commit(tree, main, commit_message(run))
        if s.push(commit, state):
            s.git("update-ref", f"refs/heads/{s.branch}", commit)
            state.setdefault("pushed", {})[s.branch] = {"commit": commit, "main": main, "files": digest}
            report.pushed = True
            if checkpoint:   # the push is recorded even if the PR step fails: never taken for someone else's
                checkpoint(state)
            return same, lease_lost
        lease_lost += (s.branch,)   # someone pushed between the fetch and the push: nothing overwritten
        report.left = s.pick_branch(state, skip=lease_lost)


def commit_message(run: Pass) -> str:
    """The export commit's message: the PR's title, then each file changed and each conflict."""
    s = run.s
    return (memory._title(s.machine, s.day, len(run.conflicts)) + "\n\n"
            + "\n".join(f"{p} ({what})" for p, what in run.changes + [(f"memory/{n}", "conflict")
                                                                    for n, _ in run.conflicts]) + "\n")


def prune(run: Pass) -> None:
    """The state after a run: the keys left out, the notes' snapshot, and two weeks of branches and imports."""
    state = run.state
    state["unmapped"] = sorted({k.split("/", 1)[0] for k in run.notes} - run.known)
    state["snapshot"] = run.snap
    cutoff = memory._days_ago(14, run.s.day)   # counted from the run's day, which is today unless a caller names one
    for k in ("prs", "pushed", "bodies"):  # two weeks of branches
        state[k] = {b: v for b, v in (state.get(k) or {}).items() if memory._branch_day(b) >= cutoff}
    state["imports"] = {n: v for n, v in (state.get("imports") or {}).items()
                        if str(v.get("at", ""))[:10] >= cutoff}

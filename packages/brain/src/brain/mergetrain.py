"""``brain ship --run --train [N]``: the merge train (wi-brain-merge-train; PL-1 of spec-brain-parallel-lots, §4 of
spec-brain-lot-convergence). Before the one-by-one queue, the merger groups the queued PRs that merge independently,
proves them once on the train's head, and merges them together; a failure bisects the train to the guilty PR.

One by one, ``brain ship --run`` catches each PR up with main, pushes the catch-up and awaits its CI before the merge:
a CI run and a push per PR, and every merge makes the next PR stale again. A train, per repo and base, in the queue's
order, at most N cars (8 by default):

1. **Boarding.** Each queued PR passes the merge gate as ship's does (brain.ship.Merger: a block refuses it, a fork or
   a branch that is the base is refused, a red base makes it wait), its ``fresh`` check left to the train's proof. A
   car also needs its CI proved: at least one check of its head concluded with success (a rollup that is all
   skipped or neutral proves nothing: the item's ``train_requirements``), unless the repo declares no CI (its local
   checks: the train's proof). A PR that cannot board goes one by one, after the trains, as before.
2. **Integration.** The cars merged on the base's tip in order by brain.mergetogether.integrate, as GitHub will merge
   them: with the repo's merge driver, and as plain text (GitHub runs no driver) once those before them merged. A car
   that conflicts either way leaves the train (it needs a catch-up: the one-by-one path does it) and the others are
   integrated again without it. Nothing is checked out, nothing is pushed.
3. **The proof, once**, on the train's head: the commit GitHub's merges will make (``Step.github`` of the last car).
   In a scratch worktree: a graph store's views regenerated and its store checked (``brain refresh --offline
   --no-tidy``, the views then put back: the PRs carry none, the one writer writes them after the run), then the
   targeted tests from the base (``brain test --changed <base> --strict``: missing evidence widens to the whole
   suite). A train whose change from the base is generated views only runs no test.
4. **Green**: each car merged in order at its own head (``gh pr merge --match-head-commit``, the repo's merge method):
   no push, no new CI run. Before each merge the base's tip is read again and must be the tip the train was proved on,
   or the previous car's merge commit; after it, the merge commit's tree must be the proved chain's tree at that car.
   Any difference stops the train there: its cars left go back to the queue and form the next train on the new tip.
5. **Red**: a bisection over the train's chain (the proof at a middle car, so log2 of the cars) finds the first car
   the proof fails from, and the proof runs there again: a pass is a flaky proof, and the train's cars go one by one;
   a second failure names the car guilty: it is marked failed with the proof's answer, the prefix before it (proved
   green by the bisection) is merged, and the cars after it go back to the queue for the next train. A proof that
   cannot run (a tool missing, no answer in time, a scratch worktree refused) sends the train's cars one by one.

Each car merged joins ship's batch of its repo and base: the full suite every ``--batch`` merges, its confirmed
bisection and the red base stand as they are; the claims of the items a merge closed are released; the views are
written once per repo after the run (brain.views, the one writer). Each car's merge-ready stamp names the train and
the proved commit (``together``). The train's external calls go through the merger's runner, so its tests fake git,
gh and pytest; the integration runs git itself (``integrate`` is injectable).
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import mergeready, mergetogether, ship

TRAIN = 8         # cars per train at most (--train N)
MAX_TRAINS = 50   # trains in one run at most: each one merges or sets aside a car, so a run ends well before
MERGE_RETRY = 15  # seconds before a car's refused merge is tried once more (GitHub's mergeability still computing)

PASS, FAIL, ERROR = "pass", "fail", "error"


@dataclass
class Car:
    entry: dict
    gate: mergeready.Gate

    @property
    def pr(self) -> int:
        return int(self.entry["pr"])

    @property
    def head(self) -> str:
        return self.gate.head


@dataclass
class TrainReport:
    repo: str
    base: str
    tip: str = ""                                       # the base's tip the train was integrated on
    cars: list[int] = field(default_factory=list)       # the PRs proved together, in order
    head: str = ""                                      # the train's head: the commit GitHub's merges make
    proof: str = ""                                     # pass | fail | error
    detail: str = ""
    culprit: int | None = None
    merged: list[int] = field(default_factory=list)
    back: list[int] = field(default_factory=list)       # back to the queue: the next train
    solo: list[int] = field(default_factory=list)       # to the one-by-one path
    stopped: str = ""

    def to_json(self) -> dict:
        return dict(vars(self))


def ci_proved(rollup) -> bool:
    """Whether the head's checks prove it: at least one concluded with success (a check run's SUCCESS, a status's
    SUCCESS); a rollup all skipped or neutral is green for the gate, not a proof for the train. The statuses brain
    posts itself (the review stamp, brain.mergeready.ci_checks) prove nothing."""
    if not isinstance(rollup, list):
        return False
    for c in mergeready.ci_checks(rollup):
        if not isinstance(c, dict):
            continue
        state = c.get("state") if c.get("__typename") == "StatusContext" else c.get("conclusion")
        if str(state or "") == "SUCCESS":
            return True
    return False


class Trains:
    """The trains of one ``brain ship --run``, on the merger ``m`` (its runner, gate, lock, queue and report).
    ``integrate`` (brain.mergetogether.integrate) and ``prove`` (:meth:`prove`) are injectable."""

    def __init__(self, m: ship.Merger, size: int = TRAIN,
                 integrate: Callable | None = None, prove: Callable | None = None):
        self.m, self.size = m, max(1, int(size))
        self.integrate = integrate or mergetogether.integrate
        self.prove = prove or self._prove
        self.solo: set = set()   # the entries left to the one-by-one path
        self.done: set = set()   # the entries a train finished (merged, failed, refused)

    # --- helpers ---

    def _log(self, line: str) -> None:
        self.m._log(line)

    def _key(self, e: dict) -> tuple[str, int]:
        return ship._key(str(e["repo"]), int(e["pr"]))

    def _to_solo(self, e: dict, why: str, rep: TrainReport | None = None) -> None:
        self.solo.add(self._key(e))
        ship.update(e["repo"], e["pr"], status="queued", reason=f"one by one: {why}")
        self._log(f"{e['repo']}#{e['pr']}: ONE BY ONE: {why}")
        if rep is not None:
            rep.solo.append(int(e["pr"]))

    def _back(self, cars: list[Car], why: str, rep: TrainReport) -> None:
        for c in cars:
            ship.update(c.entry["repo"], c.pr, status="queued", reason=f"the next train: {why}")
            rep.back.append(c.pr)
        if cars:
            self._log(f"{rep.repo}: back to the queue, the next train: {', '.join(f'#{c.pr}' for c in cars)} ({why})")

    def _finished(self, e: dict, status: str, why: str) -> None:
        self.done.add(self._key(e))
        self.m._done(e, status, why)

    def _tree(self, top: Path, commit: str) -> str:
        r = self.m._git(top, "rev-parse", "--verify", f"{commit}^{{tree}}")
        sha = r.out.strip().splitlines()[-1] if r.ok and r.out.strip() else ""
        return sha if ship.SHA.fullmatch(sha) else ""

    def _fetch(self, top: Path, remote: str, base: str) -> str:
        self.m._git(top, "fetch", "--quiet", remote, f"+refs/heads/{base}:refs/remotes/{remote}/{base}")
        return self.m._sha(top, f"{remote}/{base}")

    # --- boarding ---

    def candidates(self) -> list[list[dict]]:
        """The queued entries no train finished nor sent one by one, grouped by repo and checkout, in queue order."""
        groups: dict[tuple, list[dict]] = {}
        for e in ship.entries():
            if e.get("status") != "queued" or self._key(e) in self.solo | self.done:
                continue
            groups.setdefault((str(e["repo"]).lower(), str(e.get("dir") or ""), str(e.get("remote") or "origin")),
                              []).append(e)
        return list(groups.values())

    def board(self, rows: list[dict]) -> tuple[str, list[Car]]:
        """(the base, its cars: at most ``size``, in queue order) of one repo's queued entries; each one gated, the
        others of that repo left for a later train."""
        base, cars = "", []
        for e in rows:
            if len(cars) >= self.size:
                break
            top = Path(str(e.get("dir") or ""))
            if not e.get("dir") or not top.is_dir():
                self._to_solo(e, f"its checkout {top} is gone")
                continue
            holder = self.m.lock.holder() if self.m.lock is not None else {}
            ship.update(e["repo"], e["pr"], status="running", reason="",
                        merger={k: holder.get(k) for k in ("pid", "pstart", "host", "token")})
            g = self.m._gated(e, top, str(e.get("remote") or "origin"))
            if isinstance(g, str):   # refused or failed, as ship marks it
                self.done.add(self._key(e))
                continue
            gbase = g.base or "main"
            if base and gbase != base:   # another base: a later train
                ship.update(e["repo"], e["pr"], status="queued", reason="")
                continue
            if ship.red().get(ship._base_key(str(e["repo"]), gbase)) and not self.m.force:
                self._to_solo(e, f"{gbase}'s last full suite was red: it waits")   # ship says so in its turn
                continue
            local = any(c.get(mergeready.LOCAL) for c in g.checks)
            data = self.m._pr_data.get(ship._key(str(e["repo"]), int(e["pr"])), {})
            if not local and not ci_proved(data.get("statusCheckRollup")):
                self._to_solo(e, "no check of its head concluded with success (skipped or neutral only): the train "
                                 "needs a proved CI")
                continue
            base = gbase
            cars.append(Car(e, g))
        return base, cars

    def couple(self, top: Path, tip: str, cars: list[Car], rep: TrainReport) -> tuple[list[Car], list[str]]:
        """(the cars that merge as GitHub will, their chain commits): those that conflict, with the driver or as
        text once the cars before them merged, sent one by one, the rest integrated again without them."""
        while cars:
            try:
                _, steps = self.integrate(top, tip, [(c.pr, c.head) for c in cars])
            except Exception as exc:   # git refused: the cars go one by one, where ship says why
                for c in cars:
                    self._to_solo(c.entry, f"the train's integration failed ({type(exc).__name__}: {exc})", rep)
                return [], []
            bad = {s.pr: s for s in steps if not s.merged or s.as_text or not s.github}
            if not bad:
                return cars, [s.github for s in steps]
            before: list[int] = []
            for c, s in zip(cars, steps, strict=True):
                if c.pr in bad:
                    files = ", ".join((s.conflicts or s.as_text)[:6]) or "no tree"
                    after = ", ".join(f"#{n}" for n in before) or "the base"
                    self._to_solo(c.entry, f"it conflicts after {after} on {files}: a catch-up first", rep)
                else:
                    before.append(c.pr)
            cars = [c for c in cars if c.pr not in bad]
        return [], []

    # --- the proof ---

    def _prove(self, top: Path, base_ref: str, sha: str) -> tuple[str, str]:
        """(pass | fail | error, a detail): the train's proof on ``sha`` in a scratch worktree (module docstring)."""
        m = self.m
        m._renew()
        try:
            scratch = m._worktree(top, sha)
        except ship.StepFailed as exc:
            return ERROR, str(exc)
        try:
            if (scratch / "notes" / "graph" / "schema.yaml").is_file():
                r = m.runner(m._brain("--root", str(scratch), "refresh", "--offline", "--no-tidy"), scratch,
                             ship.CHECK_TIMEOUT)
                if r.rc in (124, 127):
                    return ERROR, f"brain refresh: {r.why()}"
                if not r.ok:
                    return FAIL, f"brain refresh (the views regenerated, the store checked): {r.why()}"
                m._git(scratch, "reset", "--hard", "--quiet")   # the views as the cars have them: the writer's job
                m._git(scratch, "clean", "-fdq")
            d = m._git(scratch, "diff", "--name-only", "--no-renames", base_ref, "HEAD")
            files = [f for f in d.out.splitlines() if f.strip()] if d.ok else []
            if files and all(_is_view(scratch, f) for f in files):
                return PASS, f"{len(files)} generated view(s) only: no test"
            r = m.runner(m._brain("test", "--changed", base_ref, "--repo-dir", str(scratch), "--strict"), scratch,
                         ship.TEST_TIMEOUT, env=m._env(scratch))
            if r.rc in (124, 127):
                return ERROR, f"the targeted tests: {r.why()}"
            if not r.ok:
                return FAIL, f"the targeted tests (brain test --changed --strict): {r.why()}"
            return PASS, "the targeted tests green"
        finally:
            m._remove(top, scratch)

    def bisect(self, top: Path, base_ref: str, cars: list[Car], chain: list[str], name: str) -> tuple[int, str]:
        """(the index of the first car the proof fails from, confirmed by a second proof there, '') or (-1, why
        there is none: flaky, or the proof could not run). The chain's last commit is known red."""
        lo, hi = -1, len(chain) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            res, det = self.prove(top, base_ref, chain[mid])
            self._log(f"{name}: bisection: the proof after #{cars[mid].pr}: {res.upper()}")
            if res == ERROR:
                return -1, f"the bisection stopped ({det})"
            hi, lo = (mid, lo) if res == FAIL else (hi, mid)
        res, det = self.prove(top, base_ref, chain[hi])
        self._log(f"{name}: the proof again after #{cars[hi].pr}: {res.upper()}")
        if res == PASS:
            return -1, f"flaky: the proof passed again after #{cars[hi].pr}"
        if res == ERROR:
            return -1, f"the guilty car cannot be confirmed ({det})"
        return hi, ""

    # --- the merges ---

    def merge(self, top: Path, remote: str, base: str, tip: str, cars: list[Car], chain: list[str],
              rep: TrainReport) -> None:
        """Each car merged in order at its head, the base's tip and the merge's tree checked around each merge; a
        difference stops the train there, its cars left going back to the queue."""
        m, repo = self.m, rep.repo
        expected = tip
        together = {"train": [c.pr for c in cars], "proved": chain[-1] if chain else "", "base": tip}
        for i, (car, proved) in enumerate(zip(cars, chain, strict=True)):
            m._renew()
            now = self._fetch(top, remote, base)
            if now != expected:
                rep.stopped = (f"{base} moved under the train to {now[:8] or '?'} ({expected[:8]} expected) before "
                               f"#{car.pr}")
                self._back(cars[i:], rep.stopped, rep)
                return
            try:
                oid = self._merge_car(top, repo, car)
            except ship.StepFailed as exc:
                self._finished(car.entry, "failed", f"the train's merge: {exc}")
                rep.stopped = f"#{car.pr} did not merge: {exc}"
                self._back(cars[i + 1:], rep.stopped, rep)
                return
            except ship.Stop as exc:
                self._finished(car.entry, "failed", str(exc))
                self._back(cars[i + 1:], f"the run stopped: {exc}", rep)
                raise
            self._fetch(top, remote, base)
            got, want = self._tree(top, oid), self._tree(top, proved)
            self._merged(car, oid, expected, together, rep)
            if not got or got != want:
                rep.stopped = (f"#{car.pr}'s merge {oid[:8]} is not the proved tree "
                               f"({got[:8] or 'unreadable'} against {want[:8] or 'unreadable'})")
                self._back(cars[i + 1:], rep.stopped, rep)
                return
            expected = oid

    def _merge_car(self, top: Path, repo: str, car: Car) -> str:
        """gh pr merge at the car's head (ship's merge, read back); a refusal while the PR is still open is tried once
        more after :data:`MERGE_RETRY` seconds: GitHub may still be computing its mergeability after the car before
        it merged."""
        try:
            return self.m._merge(top, repo, car.pr, car.head)
        except ship.StepFailed as exc:
            self._log(f"{repo}#{car.pr}: the merge refused ({exc}): once more in {MERGE_RETRY} s")
            self.m.sleep(MERGE_RETRY)
            return self.m._merge(top, repo, car.pr, car.head)

    def _merged(self, car: Car, oid: str, before: str, together: dict, rep: TrainReport) -> None:
        m, e, top = self.m, car.entry, Path(str(car.entry["dir"]))
        g = car.gate
        for c in g.checks:   # the train's proof on the merged tree answers fresh and a no-CI repo's ci
            if c["check"] == "fresh" and not c["ok"]:
                c.update(ok=True, detail=f"answered by the merge train's proof at {together['proved'][:8]}")
        mergeready.answer_local(g, car.head)
        if g.ready:
            with contextlib.suppress(OSError):
                mergeready.stamp(g, together)
        self._finished(e, "merged", f"in a train of {len(together['train'])}, proved once at "
                                    f"{together['proved'][:8]}{mergeready.by_eye(g)}")
        ship.update(e["repo"], e["pr"], head=car.head, merged=oid, train=together)
        rep.merged.append(car.pr)
        m._claims(e, top, oid)
        m.batches.setdefault((rep.repo.lower(), rep.base), []).append(ship.Merged(e, before, oid))
        m.merged_into.setdefault(rep.repo, top)

    # --- one train, then the run ---

    def one(self, rows: list[dict]) -> TrainReport | None:
        """One train of one repo's queued entries; None when none boards."""
        base, cars = self.board(rows)
        if not cars:
            return None
        e0 = cars[0].entry
        top, remote, repo = Path(str(e0["dir"])), str(e0.get("remote") or "origin"), str(e0["repo"])
        rep = TrainReport(repo, base)
        self.m.report.trains.append(rep)
        base_ref = f"{remote}/{base}"
        rep.tip = self._fetch(top, remote, base)
        name = f"{repo} train"
        if not rep.tip:
            for c in cars:
                self._to_solo(c.entry, f"{base_ref} cannot be read", rep)
            return rep
        cars, chain = self.couple(top, rep.tip, cars, rep)
        if not cars:
            return rep
        rep.cars, rep.head = [c.pr for c in cars], chain[-1]
        self._log(f"{name}: {', '.join(f'#{c.pr}' for c in cars)} on {base} {rep.tip[:8]}: the proof once at "
                  f"{rep.head[:8]}")
        rep.proof, rep.detail = self.prove(top, base_ref, rep.head)
        self._log(f"{name}: the proof: {rep.proof.upper()} ({rep.detail})")
        if rep.proof == PASS:
            self.merge(top, remote, base, rep.tip, cars, chain, rep)
            return rep
        if rep.proof == ERROR:
            for c in cars:
                self._to_solo(c.entry, f"the train's proof could not run ({rep.detail})", rep)
            return rep
        hi, why = self.bisect(top, base_ref, cars, chain, name)
        if hi < 0:
            rep.detail += f"; {why}"
            for c in cars:
                self._to_solo(c.entry, f"the train's proof failed, no guilty car: {why}", rep)
            return rep
        guilty = cars[hi]
        rep.culprit = guilty.pr
        self._finished(guilty.entry, "failed", f"the merge train's bisection: the proof fails from its car on "
                                               f"({chain[hi][:8]}): {rep.detail}")
        self._log(f"{name}: GUILTY #{guilty.pr}")
        self._back(cars[hi + 1:], f"#{guilty.pr} left the train", rep)
        if hi:
            self.merge(top, remote, base, rep.tip, cars[:hi], chain[:hi], rep)
        return rep

    def run(self) -> bool:
        """Trains until none boards; False when the run stops (a batch's full suite red)."""
        for _ in range(MAX_TRAINS):
            formed = False
            for rows in self.candidates():
                rep = self.one(rows)
                if rep is None:
                    continue
                formed = True
                key = (rep.repo.lower(), rep.base)
                if len(self.m.batches.get(key, [])) >= self.m.batch and not self.m.verify(key):
                    self.m.report.stopped = f"the full suite is not green on {rep.repo} {rep.base}: the run stops"
                    return False
            if not formed:
                return True
        return True


def _is_view(top: Path, path: str) -> bool:
    from . import views
    f = top / path
    return views.is_view(path, views.head_of(f) if f.is_file() else "")


def plan_lines(size: int) -> list[str]:
    """--dry-run's words for the trains, before the one-by-one plan."""
    return [f"  first the trains (at most {size} cars each, per repo and base, in queue order): each PR gated (fresh "
            "left to the proof; a CI that proves nothing, skipped or neutral only, goes one by one), the cars "
            "integrated on the base's tip as GitHub merges them (a conflicting car goes one by one), the proof once "
            "on the train's head (the views regenerated and the store checked, the targeted tests --strict), then "
            "each car merged at its head, the tip and the merged tree checked; a red proof bisects to the guilty "
            "car, the prefix merged, the rest to the next train. Then, one by one, what no train took:"]

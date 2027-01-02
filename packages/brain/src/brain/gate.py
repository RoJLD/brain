"""``brain gate``: the pre-push checks of a branch in one call, each step's log in a file, a three-line verdict
(brain.verdict); exit 0 only when every step that applies passes.

The steps, in order (the cheap ones first; each runs even when one before it failed, unless ``--fail-fast``):

1. **clean**: no file changed, added or left untracked outside ``.gitignore`` that HEAD lacks (a push carries the
   commit, not the working tree: a new module never added passes the audit, which reads the working tree, and is
   missing from the push). On a branch of a repo with a graph store, the generated views stay out of the commits
   (brain.views, wi-brain-lot-views-unstaged): the gate runs ``brain views --unstage`` on views staged after
   ``git add`` and fails on a view still staged; a view changed in the working tree only is no change left out;
   the views the branch's commits change since the base are named (each makes the PR meet the default branch's
   next views);
2. **merge-check**: ``brain merge-check`` against the base, a remote one (``origin/main``) fetched again first: the
   branch lost nothing main brought. A branch **behind** the base is sent to merge it (after ``brain views --reset``
   on a branch that keeps its views out) only when something asks for the merge (wi-brain-gate-before-push): a
   conflict (git's own merge of the two, nothing checked out), a file both sides changed (``brain merge-ready``
   refuses such a head: brain.mergeready.stale_files) or the push guard's rule (brain.mergecheck.stale). Merely
   behind, on other files only, it passes and is told so; what it had merged before is still checked. A node field
   both sides changed is told, « check it by eye », and fails nothing, but for what main alone added or
   changed inside it (wi-brain-merge-check-both-changed);
3. **review**: ``brain review stamp`` recorded the review of HEAD with no finding open but a low filed as an item
   (or HEAD is only git's own merge of the base into a reviewed head: brain.mergeready.carried_review); a change whose every
   file config.json ``merge.repos.<owner/name>.review_exempt`` covers (records, docs, views) needs none
   (brain.mergeready.review_exempt);
4. **views**: in a repo with a graph store (``notes/graph/schema.yaml``), ``brain refresh --offline``: the views
   regenerated and the store checked (``brain check``); a file it rewrote is a change to commit, but a view on a
   branch (it stays in the working tree, out of the commit);
5. **audit**: ``brain audit --diff BASE``, the scout on the change: 0 NEW, 0 LEFT (``--store DIR``: the code store
   of a worktree, for a change that spans two repos);
6. **public**: for a public repo (config.json ``public.repos``), ``brain check --public --history`` on HEAD (a head
   whose stamp is valid passes without running it again);
7. **contract**: in the engine's repo (a contract registry's lock, brain.contracts), the check its CI makes on a PR,
   ``brain contracts check`` from the merge base, run by the checkout's own code as the CI installs it: each public
   contract the branch changes, and the ``Contract:`` line that resolves it, in a commit or in the open PR's body
   (``gh pr list``, asked only when no commit has it). It reports and fails nothing before 1.0: a change without its
   line passes and is told; a check that cannot run is skipped with its reason;
8. **tests**: ``brain test --changed BASE`` (the targeted tests, run by ``--python`` when the repo's tests need
   their own interpreter; ``--strict`` runs the whole suite when the selection widens); the failed tests' ids in the
   verdict.

What a step that passed has to tell (a branch merely behind, a contract with no line yet) is in the verdict's second
line, after what failed: ``failed: none; to see: contract: ...``.

A step that does not apply (no graph store, a private repo) is skipped with its reason. ``--skip STEP`` skips one on
purpose: the verdict says INCOMPLETE and the exit is 1 even when nothing failed (a skipped check is no pass). Each
step's command and output go to ``<n>-<step>.log`` in the run's folder (brain.verdict:
``<temp>/brain-gate/<repo>-<head>-<UTC stamp>/``, or ``--logs``), the verdict to ``verdict.json``. The steps'
commands run with this Python (``-m brain``: the engine running the gate), through one injectable runner with a
timeout that stops the whole process tree (brain.ship.run): the tests fake it.
"""

from __future__ import annotations

import codecs
import json
import os
import re
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from . import verdict
from .inventory import AuditError, git

KIND = "gate"
STEPS = ("clean", "merge-check", "review", "views", "audit", "public", "contract", "tests")
CHECK_TIMEOUT = 900
TEST_TIMEOUT = 3600
GH_TIMEOUT = 60
OWN_CODE = ("packages/brain/src", "src")   # the engine's repo: what its CI installs, on PYTHONPATH here
GRAPH = Path("notes") / "graph" / "schema.yaml"
_NO_RANGE = (("refused: a shallow clone", "git fetch --unshallow (the check read no finding: the clone's history is cut)"),
             ("refused: the default branch of ", "run the git remote set-branches line of its note (brain check --public "
                                                 "--history: the remote's default branch is unknown here)"))
ON_PURPOSE = "--skip"   # the detail of a step skipped by --skip


class GateError(Exception):
    pass


@dataclass
class Step:
    name: str
    ok: bool | None          # None: skipped (it does not apply, or --skip)
    detail: str = ""         # why it failed, or what it found
    next: str = ""           # the command to run next when it failed
    log: str = ""            # its log file (posix), '' when it ran nothing
    told: bool = False       # it passed, and its detail is still to read: the verdict's second line says it


@dataclass
class Report:
    repo: str
    head: str
    base: str
    logs: str
    steps: list[Step] = field(default_factory=list)

    @property
    def skipped_on_purpose(self) -> list[str]:
        return [s.name for s in self.steps if s.ok is None and s.detail == ON_PURPOSE]

    @property
    def ok(self) -> bool:
        """No step failed, and none was skipped on purpose (a skipped check is no pass)."""
        return all(s.ok is not False for s in self.steps) and not self.skipped_on_purpose

    def lines(self) -> list[str]:
        failed = [s for s in self.steps if s.ok is False]
        if failed:
            nxt = failed[0].next
        elif self.skipped_on_purpose:
            nxt = f"brain gate without --skip ({', '.join(self.skipped_on_purpose)}) before the push"
        else:
            nxt = "git push (then gh pr create, or brain ship PR once the PR is open)"
        out = verdict.three_lines(KIND, [s.name for s in self.steps if s.ok],
                                  [(s.name, s.detail) for s in failed],
                                  [(s.name, s.detail) for s in self.steps if s.ok is None],
                                  Path(self.logs) if self.logs else None, nxt,
                                  state="" if failed or not self.skipped_on_purpose else "INCOMPLETE")
        told = "; ".join(f"{s.name}: {s.detail}" for s in self.steps if s.ok and s.told)
        return [out[0], out[1] + (f"; to see: {told}" if told else ""), out[2]]

    def to_json(self) -> dict:
        return {"ok": self.ok, "repo": self.repo, "head": self.head, "base": self.base, "logs": self.logs,
                "steps": [asdict(s) for s in self.steps], "verdict": self.lines()}


def _path(line: str) -> str:
    """The path of a ``git status --porcelain`` line (a rename's new one; a path git quoted, core.quotePath's octal
    escapes included, decoded)."""
    path = line[3:].split(" -> ")[-1].strip()
    if len(path) > 1 and path[0] == path[-1] == '"':
        try:
            path = codecs.escape_decode(path[1:-1].encode("ascii", "backslashreplace"))[0].decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            path = path[1:-1]
    return path


def _some(paths: list[str], n: int = 3) -> str:
    return ", ".join(paths[:n]) + (", ..." if len(paths) > n else "")


def _unresolved(data: dict) -> list[dict]:
    """The contract changes of brain contracts check's JSON that no Contract: line resolves."""
    return [c for c in data.get("changes") or [] if isinstance(c, dict) and not c.get("resolved")]


def _contract_findings(data: dict) -> list[str]:
    """What the contract step tells of brain contracts check's JSON: a lock the code no longer matches, a version that
    goes down, the changes with no line yet and where the line goes; [] when there is nothing to do."""
    stale = [str(x) for x in data.get("stale") or []]
    # --write writes the lock of the engine that runs it: this checkout's own, not the installed one
    out = [f"the lock is stale for {', '.join(stale)}: python -m brain contracts --write with this checkout's code "
           f"(PYTHONPATH={os.pathsep.join(OWN_CODE)}), then a Contract line for each"] if stale else []
    lines, ids = [], []
    for c in _unresolved(data):
        need = str(c.get("need") or "")
        asked = re.search(r"'(Contract: [^']+)'", need)
        if asked:
            ids.append(f"{c.get('id')} {c.get('change')}")
            lines.append(f"'{asked.group(1)}'")
        else:   # a version that goes down: no line resolves it
            out.append(f"{c.get('id')} {need}")
    if ids:
        out.append(f"{', '.join(ids)}, no Contract line yet: put {' and '.join(lines)} in a commit or in the PR's body "
                   "(the CI's contract check fails without it)")
    return out


def _default_runner():
    from . import ship
    return ship.run


def _is_public(top: Path) -> tuple[bool, str]:
    from . import config, public
    cfg = config.load()
    _, slug = public.remote_of(top, cfg)
    return public.is_public(slug, cfg), slug


def _review_exempt(top: Path, files: list[str]) -> str:
    from . import config, mergeready, public
    cfg = config.load()
    return mergeready.review_exempt(public.remote_of(top, cfg)[1], cfg, files)


def _stamp_valid(slug: str, head: str) -> bool:
    from . import config, public
    return public.stamped(slug, head) and not public.stamp_refusal(slug, head, config.load())


@dataclass
class ViewsOut:
    """What the clean step did with a branch's views (brain.views): unstaged, still staged, kept in the working tree
    only (``git status --porcelain`` lines), committed since the base."""
    unstaged: list[str] = field(default_factory=list)
    left: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    committed: list[str] = field(default_factory=list)

    def log_lines(self, base: str) -> list[str]:
        return ([f"view kept out of the commit: {_path(x)}" for x in self.kept]
                + [f"view unstaged: {x}" for x in self.unstaged] + [f"view still staged: {x}" for x in self.left]
                + [f"view committed since {base}: {x}" for x in self.committed])

    def notes(self, base: str) -> list[str]:
        out = [f"{len(self.unstaged)} view(s) unstaged"] if self.unstaged else []
        out += [f"{len(self.kept)} view(s) kept out of the commit"] if self.kept else []
        if self.committed:
            out.append(f"{len(self.committed)} view(s) committed since {base} ({_some(self.committed)}): the merge "
                       "driver keeps one side of each")
        return out


class Gate:
    """One gate's run over the checkout ``top``. ``runner`` (brain.ship.Runner), ``is_public``, ``stamp_valid`` and
    ``review_exempt`` are injectable."""

    def __init__(self, top: Path, base: str = "", *, skip: tuple[str, ...] = (), strict: bool = False,
                 fail_fast: bool = False, python: str = "", workers: str = "", logs: Path | None = None,
                 store: str = "", runner=None,
                 is_public: Callable[[Path], tuple[bool, str]] | None = None,
                 stamp_valid: Callable[[str, str], bool] | None = None, say: Callable[[str], None] | None = None,
                 review_exempt: Callable[[Path, list[str]], str] | None = None):
        unknown = sorted(set(skip) - set(STEPS))
        if unknown:
            raise GateError(f"--skip {', '.join(unknown)}: not a step (the steps: {', '.join(STEPS)})")
        self.top = top
        self.skip, self.strict, self.fail_fast, self.store = set(skip), strict, fail_fast, store
        self.python = python or sys.executable   # the tests' interpreter (brain test --python)
        self.engine = sys.executable              # the one that runs every brain step: this engine
        self.workers = workers                    # the tests' pytest-xdist workers (brain test -n)
        self.runner = runner or _default_runner()
        self.is_public, self.stamp_valid = is_public or _is_public, stamp_valid or _stamp_valid
        self.review_exempt = review_exempt or _review_exempt
        self.say = say or (lambda line: None)
        try:
            self.head = git(top, "rev-parse", "HEAD").strip()
        except AuditError as exc:
            raise GateError(str(exc)) from None
        from . import mergecheck
        self.base = base or mergecheck.default_base(top)
        if not self._base_sha() and not (self._fetch_remote_base() and self._base_sha()):
            raise GateError(f"--base {self.base}: not a commit of this checkout, nor of its remote")
        self.folder = logs if logs is not None else verdict.run_folder(KIND, f"{top.name}-{self.head[:8]}")
        self.folder.mkdir(parents=True, exist_ok=True)
        self.report = Report(top.name, self.head, self.base, self.folder.as_posix())
        self._n = 0
        self._keeps: bool | None = None

    # --- helpers ---

    def _brain(self, *args: str) -> list[str]:
        return [self.engine, "-m", "brain", *args]

    def _log_path(self, name: str) -> Path:
        self._n += 1
        return self.folder / f"{self._n}-{name}.log"

    def _run(self, name: str, cmd: list[str], timeout: float, env: dict | None = None):
        """The step's command, its log written: (Result, the log's path)."""
        r = self.runner(cmd, self.top, timeout, env)
        log = verdict.write_log(self._log_path(name), cmd, r.rc, r.out, r.err)
        return r, log.as_posix()

    def _merge_base(self) -> str:
        return git(self.top, "merge-base", self.base, self.head, allow=(0, 1)).strip()

    def _dirty(self) -> list[str]:
        out = git(self.top, "status", "--porcelain", "--untracked-files=normal")
        return [line for line in out.splitlines() if line.strip()]

    def keeps_views_out(self) -> bool:
        """Whether the views stay out of this checkout's commits: a graph store's repo, on a branch (brain.views)."""
        if self._keeps is None:
            from . import views
            self._keeps = (self.top / GRAPH).is_file() and views.place(self.top).where == "branch"
        return self._keeps

    def _views_in(self, lines: list[str]) -> set[str]:
        """Those of ``git status --porcelain`` lines whose path is a generated view the branch leaves out (a carried
        one, brain.views.carried, is a change to commit like data)."""
        from . import views
        paths = {line: _path(line) for line in lines}
        found = {p for p in views._views_of(self.top, sorted(set(paths.values()))) if not views.carried(p)}
        return {line for line, path in paths.items() if path in found}

    def _committed_views(self) -> list[str]:
        """The views the branch's commits change since its merge base with the base."""
        from . import views
        mb = git(self.top, "merge-base", self.base, self.head, allow=(0, 1)).strip()
        if not mb:
            return []
        out = git(self.top, "diff", "--name-only", "--relative", "-z", mb, self.head, "--", allow=(0, 1))
        return [p for p in views._views_of(self.top, [p for p in out.split("\0") if p]) if not views.carried(p)]

    def _fetch_remote_base(self) -> bool:
        """A remote base (``origin/x``) this checkout never fetched: its remote fetched once; whether it was one."""
        remote = self.base.split("/", 1)[0] if "/" in self.base else ""
        if remote not in git(self.top, "remote").split():
            return False
        git(self.top, "fetch", "--quiet", remote, allow=(0, 1, 128))
        return True

    def _base_sha(self) -> str:
        return git(self.top, "rev-parse", "--verify", f"{self.base}^{{commit}}", allow=(0, 128)).strip()

    # --- the steps ---

    def _views_out(self) -> ViewsOut:
        """On a branch that keeps its views out: the views staged after git add unstaged (brain views --unstage),
        those still staged, and those the branch's commits change since the base."""
        out = ViewsOut()
        if not self.keeps_views_out():
            return out
        from . import views
        if views.staged(self.top):
            out.unstaged = views.unstage(self.top)
            out.left = [v for v in views.staged(self.top) if not views.carried(v)]
        out.committed = self._committed_views()
        return out

    def clean(self) -> Step:
        vo = self._views_out()
        dirty = self._dirty()
        if self.keeps_views_out():
            vo.kept = sorted(self._views_in(dirty))
            dirty = [x for x in dirty if x not in vo.kept]
        log = verdict.write_log(self._log_path("clean"), "git status --porcelain --untracked-files=normal", 0,
                                "\n".join(dirty + vo.log_lines(self.base))).as_posix()
        if vo.left:
            return Step("clean", False, f"{len(vo.left)} view(s) still staged after brain views --unstage "
                                        f"({_some(vo.left)})",
                        f"git reset -q -- {' '.join(vo.left[:3])}{' ...' if len(vo.left) > 3 else ''} (the views "
                        "stay out of the commit), then brain gate", log)
        if dirty:
            add = ("git add -A && brain views --unstage && git commit" if self.keeps_views_out()
                   else "git add -A && git commit")
            return Step("clean", False, f"{len(dirty)} file(s) changed or untracked, not in HEAD "
                                        f"({_some([x[3:] for x in dirty])})",
                        f"{add} (or .gitignore what is not the change's), then brain gate", log)
        return Step("clean", True, "; ".join(["nothing left out of HEAD", *vo.notes(self.base)]), log=log)

    def _merge_checked(self, base: str, *more: str) -> tuple[dict | None, Step, str]:
        """(brain merge-check's JSON against ``base``, the step it makes of what was lost, what is to check by eye:
        the fields both sides changed, '' without any); no JSON: None and the step that says why."""
        r, log = self._run("merge-check", self._brain("merge-check", "--repo", str(self.top), "--base", base, *more,
                                                      "--json"), CHECK_TIMEOUT)
        try:
            data = json.loads(r.out)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return None, Step("merge-check", False, f"brain merge-check: {verdict.last_line(r.err, r.out) or r.rc}",
                              f"brain merge-check --base {base}", log), ""
        from . import mergecheck
        found = {"lost": data.get("lost") or []}
        lost = len(mergecheck.only_lost(found)) + len(data.get("lost_ids") or [])
        by_eye = mergecheck.by_eye(found)
        if lost or r.rc:
            step = Step("merge-check", False, f"{lost} line(s), node change(s) or id(s) of {self.base} lost{by_eye}",
                        f"brain merge-check --base {base} (put each lost line back), then brain gate", log)
            return data, step, by_eye
        return data, Step("merge-check", True, f"holds {self.base} ({str(data.get('base_sha', ''))[:8]}), nothing lost"
                                               + by_eye, log=log, told=bool(by_eye)), by_eye

    def merge_check(self) -> Step:
        data, step, by_eye = self._merge_checked(self.base)
        if data is None or not data.get("behind"):
            return step
        # behind: what it had merged before is checked first, against the commit of the base it holds
        mb, log = self._merge_base(), step.log
        if mb:
            _, step, by_eye = self._merge_checked(mb, "--no-fetch")
            if not step.ok:
                return step
        why = self._merge_asked()
        if why:
            reset = "brain views --reset && " if self.keeps_views_out() else ""
            return Step("merge-check", False, f"behind {self.base}: {why}{by_eye}",
                        f"{reset}git merge {self.base}, resolve, commit, then brain gate", log)
        n = git(self.top, "rev-list", "--count", f"{self.head}..{self.base}").strip()
        return Step("merge-check", True, f"behind {self.base} by {n} commit(s), on other files only: no conflict, no "
                                         f"rule asks for a merge; nothing lost{by_eye}", log=step.log, told=True)

    def _merge_asked(self) -> str:
        """What asks a branch behind the base to merge it, '' when nothing does: a conflict; a file both sides changed
        (brain merge-ready's fresh check); the push guard's rule on a merge resolved against an older base. What cannot
        be compared asks for it, as any branch behind did."""
        from . import mergecheck, mergeready
        try:
            conflicts = self._conflicts()
            if conflicts:
                return f"{len(conflicts)} file(s) conflict with it ({_some(conflicts)})"
            _, both = mergeready.stale_files(self.top, self._base_sha(), self.head)
            if both:
                return (f"it moved under {len(both)} file(s) the branch changes ({_some(both)}): brain merge-ready "
                        "asks for the merge")
            return mergecheck.stale(self.top, self.head, self._project(), self.base, fetch=False)
        except (mergeready.GateError, AuditError, OSError) as exc:
            return f"the two could not be compared ({' '.join(str(exc).split())[:120]})"

    def _conflicts(self) -> list[str]:
        """The files git's own merge of the base into HEAD leaves in conflict, the repo's merge driver run, nothing
        checked out (brain.mergetogether.merge_tree)."""
        from . import mergeready, mergetogether  # noqa: F401 - mergeready first: mergetogether imports it
        with tempfile.TemporaryDirectory(prefix="brain-gate-") as d:
            attrs = Path(d) / "attributes"
            attrs.write_text(mergetogether._attributes(self.top, self.base), encoding="utf-8")
            return mergetogether.merge_tree(self.top, self.head, self._base_sha(), mergetogether._driver(self.top),
                                            attrs)[1]

    def _project(self):
        """The registered project of this checkout, None for another one."""
        from . import resume
        try:
            p = resume.project_for(self.top)
        except (OSError, ValueError):
            return None
        return p if p and p.registered else None

    def review(self) -> Step:
        from . import mergeready, review
        base_sha = self._base_sha()
        st, how = review.check(self.head), ""
        if st is None and base_sha:
            st, how = mergeready.carried_review(self.top, self.head, base_sha)
        if st is None and base_sha:   # a records, docs or views change needs no stamp (mergeready.review_exempt)
            mb = git(self.top, "merge-base", base_sha, self.head, allow=(0, 1)).strip()
            exempt = self.review_exempt(self.top, sorted(mergeready._names(self.top, mb, self.head))) if mb else ""
            if exempt:
                return Step("review", True, exempt)
        log = verdict.write_log(self._log_path("review"), f"brain review check {self.head}", 0,
                                json.dumps(st, indent=1) if st else "no stamp", how).as_posix()
        if st is None:   # brain gate runs before the push: the stamp of HEAD, without --pr (it needs the pushed head)
            return Step("review", False, f"no review stamp for HEAD {self.head[:12]}",
                        "review the branch, then brain review stamp HEAD --note FILE (or --findings N --fixed M; "
                        "--pr N once pushed)", log)
        left = review.standing(st)[0]
        if left:
            return Step("review", False, f"{left} finding(s) left open on {self.head[:12]}",
                        "fix them, commit, review the fix, then brain review stamp HEAD --note FILE (--pr N once "
                        "pushed); a low may be filed instead: brain item add, its id first on the finding's line", log)
        return Step("review", True, review.said(st) + (f" ({how})" if how else ""), log=log)

    def views(self) -> Step:
        if not (self.top / GRAPH).is_file():
            return Step("views", None, "no graph store")
        before = set(self._dirty())
        r, log = self._run("views", self._brain("--root", str(self.top), "refresh", "--offline", "--no-tidy"),
                           CHECK_TIMEOUT)   # a gate checks: tidy.auto's removals are refresh's own, not the gate's
        if not r.ok:
            return Step("views", False, f"brain refresh: {verdict.last_line(r.err, r.out) or f'exit {r.rc}'}",
                        "brain refresh (read its log), fix, then brain gate", log)
        changed = sorted(set(self._dirty()) - before)
        kept = sorted(self._views_in(changed)) if self.keeps_views_out() else []
        changed = [x for x in changed if x not in kept]
        if changed:
            more = ", ..." if len(changed) > 3 else ""
            return Step("views", False, f"refresh rewrote {len(changed)} file(s) "
                                        f"({', '.join(x[3:] for x in changed[:3])}{more})",
                        "git add -A && git commit (the regenerated views), then brain gate", log)
        if kept:
            return Step("views", True, f"{len(kept)} view(s) regenerated in the working tree, kept out of the commit "
                                       f"(brain views --reset before a merge of {self.base}), the store checked",
                        log=log)
        return Step("views", True, "views current, the store checked", log=log)

    def audit(self) -> Step:
        r, log = self._run("audit", self._brain("audit", "--diff", self.base, "--repo-dir", str(self.top),
                                                *(["--store", self.store] if self.store else [])), CHECK_TIMEOUT)
        scout = [x for x in r.out.splitlines() if x.startswith("scout:")]
        said = scout[-1] if scout else verdict.last_line(r.err, r.out)
        if not r.ok:
            return Step("audit", False, said or f"exit {r.rc}",
                        f"brain audit --diff {self.base}: fix its NEW and LEFT lines, then brain gate", log)
        return Step("audit", True, said, log=log)

    def public(self) -> Step:
        pub, slug = self.is_public(self.top)
        if not pub:
            return Step("public", None, "not a public repo")
        if self.stamp_valid(slug, self.head):
            return Step("public", True, f"{slug}: the stamp of {self.head[:12]} is valid")
        r, log = self._run("public", self._brain("check", "--public", "--history"), CHECK_TIMEOUT)
        if not r.ok:
            said = verdict.last_line(r.out, r.err) or f"exit {r.rc}"
            fetch = next((cure for why, cure in _NO_RANGE if why in said), "")
            if fetch:
                return Step("public", False, f"brain check --public: {said}", f"{fetch}, then brain gate", log)
            return Step("public", False, f"brain check --public: {said}",
                        "brain check --public --history (read its findings); a commit on top never clears one of a "
                        "commit: make the branch again without it (a new branch once it is pushed), then brain gate",
                        log)
        return Step("public", True, f"{slug}: HEAD stamped", log=log)

    def contract(self) -> Step:
        """The CI's contract check, told and never failed: what stops it is its reason to be skipped."""
        try:
            return self._contract()
        except (AuditError, OSError, ValueError) as exc:
            return Step("contract", None, f"could not be checked: {' '.join(str(exc).split())[:120]}")

    def _contract(self) -> Step:
        from . import contracts
        if not ((self.top / contracts.LOCK_PATH).is_dir() or (self.top / contracts.LEGACY_PATH).is_file()):
            return Step("contract", None, "no contract registry")
        data, log, why = self._contracts_checked()
        unread = ""
        if data and _unresolved(data):   # no commit has the line: the open PR's body may
            body, unread = self._pr_body()
            if body:
                file = self.folder / "contract-pr-body.md"
                file.write_text(body, encoding="utf-8", newline="\n")
                data, log, why = self._contracts_checked("--pr-body", str(file))
        if data is None:
            return Step("contract", None, f"could not be checked: {why}", log=log)
        found = _contract_findings(data)
        if found:
            unread = f"; the open PR's body could not be read ({unread})" if unread else ""
            return Step("contract", True, "; ".join(found) + unread, log=log, told=True)
        n = len(data.get("changes") or [])
        return Step("contract", True, f"{n} contract change(s), each with its Contract line" if n else
                    "no contract changed", log=log)

    def _contracts_checked(self, *more: str) -> tuple[dict | None, str, str]:
        """(brain contracts check's JSON from the merge base, its log, why there is none), run by the checkout's own
        code (PYTHONPATH), as the CI runs it once the branch is installed: a lock the branch's code no longer matches is
        seen by that code alone. From the merge base: against the base's tip, a contract main changed since would read
        as the branch's own."""
        path = os.pathsep.join([*(str(self.top / d) for d in OWN_CODE), *filter(None, [os.environ.get("PYTHONPATH")])])
        r, log = self._run("contract", self._brain("contracts", "check", "--against", self._merge_base() or self.base,
                                                   "--repo-dir", str(self.top), *more, "--json"), CHECK_TIMEOUT,
                           {**os.environ, "PYTHONPATH": path})
        try:
            data = json.loads(r.out)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return None, log, verdict.last_line(r.err, r.out) or f"exit {r.rc}"
        return data, log, ""

    def _pr_body(self) -> tuple[str, str]:
        """(the body of the branch's open PR, why it could not be read): ('', '') without an open PR."""
        from . import ship
        branch = git(self.top, "symbolic-ref", "--quiet", "--short", "HEAD", allow=(0, 1)).strip()
        if not branch:
            return "", ""
        r = self.runner([ship._gh(), "pr", "list", "--head", branch, "--state", "open", "--json", "number,body",
                         "--limit", "1"], self.top, GH_TIMEOUT)
        try:
            rows = json.loads(r.out) if r.ok else None
        except ValueError:
            rows = None
        if not isinstance(rows, list):
            return "", verdict.last_line(r.err, r.out) or f"gh: exit {r.rc}"
        return (str(rows[0].get("body") or "") if rows and isinstance(rows[0], dict) else ""), ""

    def tests(self) -> Step:
        cmd = self._brain("test", "--changed", self.base, "--repo-dir", str(self.top),
                          *(["--strict"] if self.strict else []), "--python", self.python,
                          *(["-n", self.workers] if self.workers else []))
        r, log = self._run("tests", cmd, TEST_TIMEOUT)
        s = verdict.pytest_summary(r.out + "\n" + r.err)
        counts = ", ".join(f"{n} {k}" for k, n in sorted(s.counts.items()))
        widened = "shadow mode: the whole suite is the answer" in r.err
        wide = "; widened: the CI runs the whole suite" if widened else ""
        if not r.ok:
            ids = ", ".join(s.failed[:5]) + (f" and {len(s.failed) - 5} more" if len(s.failed) > 5 else "")
            why = (f"{counts}: {ids}" if ids else counts) or verdict.last_line(r.err, r.out) or f"exit {r.rc}"
            return Step("tests", False, why, f"python -m pytest {' '.join(s.failed[:3]) or '<the failed tests>'} "
                                             f"(in the suite's folder; the log: {log}), fix, then brain gate", log)
        if "no test module to run" in r.err:
            return Step("tests", True, ("no test module selected" if widened else "no test module the change "
                                                                                  "touches") + wide, log=log)
        return Step("tests", True, (counts or "ran") + wide, log=log)

    # --- the run ---

    def run(self) -> Report:
        for name in STEPS:
            if name in self.skip:
                step = Step(name, None, ON_PURPOSE)
            else:
                try:
                    step = getattr(self, name.replace("-", "_"))()
                except (AuditError, OSError, ValueError) as exc:
                    step = Step(name, False, f"could not run: {exc}"[:verdict.DETAIL],
                                f"run the {name} step's command by hand (brain gate's docs), fix, then brain gate")
            self.report.steps.append(step)
            self.say(f"brain gate: {name}: " + {True: "ok", False: "FAILED", None: "skipped"}[step.ok]
                     + (f": {step.detail}" if step.detail else ""))
            if step.ok is False and self.fail_fast:
                break
        (self.folder / "verdict.json").write_text(json.dumps(self.report.to_json(), indent=1) + "\n",
                                                  encoding="utf-8", newline="\n")
        return self.report

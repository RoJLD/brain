"""``brain merge-ready PR --with PR...``: PRs green alone checked as they will be merged, together
(wi-brain-merge-ready-together; packages/brain/docs/merge-driver.md, « The merge gate »).

Each PR first passes the merge gate alone (brain.mergeready.gate); a PR given twice counts once, and a set needs two.
Then the set is integrated on the base, in the order given, at zero token and with nothing checked out: each head
merged into the result so far by ``git merge-tree`` with the repo's merge driver (``merge=brain``: the attributes of
the base's ``.gitattributes``, the driver of the repo's git config, else this engine's own), its tree committed by
``git commit-tree`` for the next one. A head that conflicts is listed with its files and left out (it conflicts with a
PR before it: one of them merges the other's change first); the order that merges is the merge order said.

GitHub merges with no driver. So the same merges are also made as plain text, on a chain of their own (the text
result where it is clean, the driver's where GitHub would have needed a local merge): a head whose text merge
conflicts once those before it merged needs a new head (the base merged into it locally, where the driver resolves
it, pushed, its CI again) before its own merge: it is not ready as it is, and gets no stamp.

The tests are chosen by the files the set touches (brain.impact, from the base to the integrated commit);
``--test`` runs them in a scratch worktree of that commit (``<python> -m pytest -q``, the checkout's ``src`` folders
first on PYTHONPATH, no git hook run), removed afterwards (pruned when its removal fails). Under ``--test``, a test
choice that failed is not ready. Ready means every PR ready alone, every head merged as it is, and the tests green
when they ran; each head ready as it is gets its stamp (brain.mergeready.stamp), which names the PRs it was checked
with, even when the set is not ready (the first ones may merge while a later one gets its new head).

The merged tree, for the merge guard (brain.mergedoor): :func:`prove` is one PR's. A head that holds the base's tip is
its own merged tree, once one of its checks ran there; a PR behind the base on other files is tested by ``brain merge-ready PR --test``, on the commit
GitHub's merge makes. :func:`prove_set` is a set's: its green tests prove the last PR once the others merged, never
the ones before it, whose own merge was not tested alone. Its proof names the tree the others leave and the commit
where its head leaves them (``merge_base``): a PR stacked on one that GitHub then squashes or rebases leaves the base
further back, and merges into another tree. Its own change has tests of its own, as alone. In a repo that asks for the
proof (``merge.repos.<owner/name>.ready_required``) a PR without one blocks (``merged-tree``).
"""

from __future__ import annotations

import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

from . import mergedoor, mergedriver, mergeready
from .inventory import AuditError, git

TEXT_DRIVER = "git merge-file --marker-size=%L %A %O %B"   # a merge with no driver of its own, as GitHub's
TEST_TIMEOUT = 1800


@dataclass
class Step:
    pr: int
    head: str
    merged: bool = False
    conflicts: list[str] = field(default_factory=list)   # with the driver: the files left conflicted
    as_text: list[str] = field(default_factory=list)     # GitHub's merge after those before it: the files that conflict
    own_text: list[str] = field(default_factory=list)    # GitHub's merge onto the base alone: the files that conflict
    github: str = ""   # GitHub's chain once this head merged: the commit main will be ('' when it did not merge)

    @property
    def needs_new_head(self) -> bool:
        """Merged by the driver, but GitHub's merge conflicts once those before it merged (not on the base alone)."""
        return self.merged and bool(self.as_text) and not self.own_text


@dataclass
class Together:
    gates: list[mergeready.Gate]
    base: str = ""                                       # the base's commit
    result: str = ""                                     # the integrated commit
    steps: list[Step] = field(default_factory=list)      # in the order tried
    tests: list[str] = field(default_factory=list)       # the test modules impact chose
    tests_note: str = ""
    tests_rc: int | None = None                          # pytest's exit, when --test ran them
    tests_error: str = ""                                # under --test: why no test could be chosen or run
    error: str = ""
    tests_run: bool = False                              # --test: the chosen tests were run (none chosen: none to run)
    own: list[str] = field(default_factory=list)         # under --test: those of the last PR's own change, run too

    @property
    def order(self) -> list[int]:
        return [s.pr for s in self.steps if s.merged]

    @property
    def github(self) -> str:
        """The commit GitHub's merges of the heads that merged make, in order (the base when none merged)."""
        return next((s.github for s in reversed(self.steps) if s.merged and s.github), self.base)

    @property
    def left(self) -> list[Step]:
        """The heads that did not merge."""
        return [s for s in self.steps if not s.merged]

    @property
    def ready(self) -> bool:
        return (not self.error and all(g.ready for g in self.gates) and not self.left and not self.tests_error
                and not any(s.needs_new_head for s in self.steps) and self.tests_rc in (None, 0))

    def stampable(self) -> list[mergeready.Gate]:
        """The heads ready as they are: ready alone, merged, no new head needed, the tests green when they ran."""
        if self.error or self.tests_error or self.tests_rc not in (None, 0):
            return []
        ok = {s.pr for s in self.steps if s.merged and not s.needs_new_head}
        return [g for g in self.gates if g.ready and g.pr in ok]

    def to_json(self) -> dict:
        return {"ready": self.ready, "base": self.base, "result": self.result, "github": self.github,
                "order": self.order,
                "steps": [{**vars(s), "needs_new_head": s.needs_new_head} for s in self.steps], "tests": self.tests,
                "tests_note": self.tests_note, "tests_rc": self.tests_rc, "tests_error": self.tests_error,
                "error": self.error, "prs": [g.to_json() for g in self.gates]}


def _attributes(repo: Path, base: str) -> str:
    try:
        return git(repo, "show", f"{base}:.gitattributes", allow=(0, 128))
    except AuditError:
        return ""


def _driver(repo: Path) -> str:
    """The repo's own merge.brain.driver, else this engine's (its module run by this Python, as the replay does)."""
    cur = git(repo, "config", f"merge.{mergedriver.NAME}.driver", allow=(0, 1)).strip()
    return cur or f'"{Path(sys.executable).as_posix()}" -m brain.mergedriver %O %A %B %P %L'


def merge_tree(repo: Path, ours: str, theirs: str, driver: str, attrs: Path) -> tuple[str, list[str]]:
    """(the merged tree, the conflicted paths) of ``git merge-tree``, the driver ``driver`` for merge=brain and only
    the attributes file ``attrs``. Git runs from the scratch folder ``attrs`` sits in, the repo named by GIT_DIR: the
    driver's temporary files land there, never in a checkout; the driver marks no view (a check, not a merge)."""
    common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").strip()
    env = {**os.environ, mergedriver.NO_MARK: "1", "GIT_DIR": common}
    try:
        r = subprocess.run(["git", "-c", f"core.attributesFile={attrs.as_posix()}", "-c",
                            f"merge.{mergedriver.NAME}.driver={driver}", "merge-tree", "--write-tree", "--name-only",
                            "--no-messages", ours, theirs], cwd=attrs.parent, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=600, env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise mergeready.GateError(f"git merge-tree: {exc}") from None
    if r.returncode not in (0, 1):
        raise mergeready.GateError(f"git merge-tree {ours[:8]} {theirs[:8]}: {r.stderr.strip() or r.returncode}")
    lines = [x for x in r.stdout.splitlines() if x]
    return (lines[0] if lines else ""), lines[1:]


def _commit(repo: Path, tree: str, parents: list[str], pr: int) -> str:
    args = ["commit-tree", tree, *(x for p in parents for x in ("-p", p)), "-m", f"brain merge-ready --with: #{pr}"]
    env = {"GIT_AUTHOR_NAME": "brain", "GIT_AUTHOR_EMAIL": "brain@localhost", "GIT_COMMITTER_NAME": "brain",
           "GIT_COMMITTER_EMAIL": "brain@localhost"}
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=120,
                           env={**os.environ, **env}, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise mergeready.GateError(f"git commit-tree: {exc}") from None
    if r.returncode:
        raise mergeready.GateError(f"git commit-tree: {r.stderr.strip() or r.returncode}")
    return r.stdout.strip()


def integrate(repo: Path, base: str, heads: list[tuple[int, str]]) -> tuple[str, list[Step]]:
    """(the integrated commit, the steps): each head merged in order into the result so far; a conflicting one is
    left out and the next merged without it (a merge only adds: it would conflict at any later place too). Beside it,
    GitHub's chain: the plain-text merges, the driver's result taken where the text conflicts (the new head merged);
    each merged step names its commit (``Step.github``): where no step conflicts as text, the commit main is once
    GitHub merged the heads up to it (the merge train proves and bisects these, brain.mergetrain)."""
    driver = _driver(repo)
    with tempfile.TemporaryDirectory(prefix="brain-together-") as d:
        attrs = Path(d) / "attributes"
        attrs.write_text(_attributes(repo, base), encoding="utf-8")
        cur, gh_cur, steps = base, base, []
        for pr, head in heads:
            step = Step(pr, head)
            tree, step.conflicts = merge_tree(repo, cur, head, driver, attrs)
            text_tree, step.as_text = merge_tree(repo, gh_cur, head, TEXT_DRIVER, attrs)
            if step.as_text:
                _, step.own_text = merge_tree(repo, base, head, TEXT_DRIVER, attrs)
            if not step.conflicts and tree:
                cur, step.merged = _commit(repo, tree, [cur, head], pr), True
                gh_cur = cur if step.as_text else _commit(repo, text_tree, [gh_cur, head], pr)
                step.github = gh_cur
            steps.append(step)
    return cur, steps


def chosen_tests(repo: Path, base: str, result: str, project: str = "") -> tuple[list[str], str, str]:
    """(the test modules brain impact names for the change base..result, a note, the error when impact failed)."""
    from . import impact
    try:
        rep = impact.run(SimpleNamespace(repo_dir=str(repo), diff=f"{base}..{result}", depth=None,
                                         project=project or None, stakes=False), None)
    except Exception as exc:   # the gate says why it chose none, never stops on it
        why = f"brain impact failed: {type(exc).__name__}: {exc}"
        return [], why, why
    mods = sorted({t["path"] for t in rep.tests if t.get("framework") == "pytest" and t["path"].endswith(".py")})
    return mods, f"brain impact ({rep.mode}): {len(mods)} test module(s)", ""


def _src_path(top: Path) -> str:
    roots = [top / "src", *sorted(top.glob("packages/*/src"))]
    return os.pathsep.join(str(r) for r in roots if r.is_dir())


def _remove(repo: Path, scratch: Path) -> str:
    """The scratch worktree removed; when git cannot (a process still holds a file), its folder deleted and the
    worktree pruned. '' or what was left."""
    git(repo, "worktree", "remove", "--force", str(scratch), allow=(0, 128))
    if not scratch.exists():
        return ""
    shutil.rmtree(scratch, ignore_errors=True)
    git(repo, "worktree", "prune", allow=(0, 128))
    return f"the scratch worktree {scratch} could not be removed whole" if scratch.exists() else ""


@contextlib.contextmanager
def scratch_worktree(repo: Path, commit: str):
    """A worktree of ``commit`` in the temp folder, no git hook run, removed afterwards."""
    scratch = Path(tempfile.mkdtemp(prefix="brain-together-wt-"))
    shutil.rmtree(scratch)
    hooks = tempfile.mkdtemp(prefix="brain-together-hooks-")   # no post-checkout hook runs in the scratch
    try:
        git(repo, "-c", f"core.hooksPath={Path(hooks).as_posix()}", "worktree", "add", "--detach", "--quiet",
            str(scratch), commit)
    finally:
        shutil.rmtree(hooks, ignore_errors=True)
    try:
        yield scratch
    finally:
        left = _remove(repo, scratch)
        if left:
            print(f"brain merge-ready: warning: {left}", file=sys.stderr)


def run_tests(repo: Path, commit: str, tests: list[str], python: str = "") -> tuple[int, str]:
    """pytest on ``tests`` in a scratch worktree of ``commit`` (removed afterwards): (its exit, its last lines);
    127 when the Python does not start, 124 when pytest does not answer in time."""
    with scratch_worktree(repo, commit) as scratch:
        from .tempsweep import pytest_env   # pytest's temp root out of a shared /tmp, as brain test's (review of #465)
        argv = [python or sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *tests]
        env = {**pytest_env(os.environ, argv), "PYTHONPATH": os.pathsep.join(
            x for x in (_src_path(scratch), os.environ.get("PYTHONPATH", "")) if x)}
        try:
            r = subprocess.run(argv,
                               cwd=scratch, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=TEST_TIMEOUT, env=env, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return 124, f"pytest: no answer in {TEST_TIMEOUT} s"
        except OSError as exc:
            return 127, f"{python or sys.executable}: {exc}"
        return r.returncode, "\n".join((r.stdout or r.stderr).strip().splitlines()[-5:])


def _gates(repo: Path, prs: list[str], slug: str, remote: str, fetch: bool, view, cfg,
           wait=None) -> list[mergeready.Gate]:
    """Each PR's gate, a PR given twice (by number, URL or branch) once; ``wait``: a check still running on a head
    awaited (brain.mergeready.await_ci). A gate that waited makes every gate before it as old as its wait: those are
    run again, at once and with no wait, so that no stamp is written on a check older than the last wait."""
    gates: list[mergeready.Gate] = []
    for pr in prs:
        g = mergeready.gate(repo, pr, slug, remote, fetch=fetch, view=view, cfg=cfg, wait=wait)
        if g.pr not in {x.pr for x in gates}:
            gates.append(g)
    last = max((i for i, g in enumerate(gates) if g.waited), default=0)
    gates[:last] = [mergeready.gate(repo, str(g.pr), slug, remote, fetch=fetch, view=view, cfg=cfg)
                    for g in gates[:last]]
    return gates


def check(repo: Path, prs: list[str], slug: str = "", remote: str = "", fetch: bool = True, test: bool = False,
          python: str = "", project: str = "", view=None, cfg=None, wait=None) -> Together:
    """The merge gate for ``prs`` merged together, in that order (module docstring); ``view``: gh pr view's answer
    (default brain.mergeready.gh_view); ``wait``: each head's running CI awaited (brain.mergeready.CiWait)."""
    t = Together(_gates(repo, prs, slug, remote, fetch, view or mergeready.gh_view, cfg, wait))
    bases = {g.base for g in t.gates}
    if len(t.gates) < 2:
        t.error = "a set of one PR: --with names another (brain merge-ready PR alone checks one)"
    elif len(bases) != 1:
        t.error = f"the PRs merge into different bases: {', '.join(sorted(bases))}"
    if t.error:
        return t
    t.base = git(repo, "rev-parse", "--verify", f"{remote or 'origin'}/{bases.pop()}^{{commit}}").strip()
    t.result, t.steps = integrate(repo, t.base, [(g.pr, g.head) for g in t.gates])
    if t.left:
        return t
    t.tests, t.tests_note, failed = chosen_tests(repo, t.base, t.result, project)
    t.tests_run = test
    if test and not failed:   # what the last PR changes is tested whole, as alone: base..result may hide a file of it
        t.own, _, failed = chosen_tests(repo, t.steps[-2].github, t.steps[-1].github, project)
        t.tests = sorted({*t.tests, *t.own})
    if test and failed:
        t.tests_error = failed
    elif test and t.tests:
        t.tests_rc, tail = run_tests(repo, t.result, t.tests, python)
        t.tests_note += f"; pytest exit {t.tests_rc}" + (f": {tail}" if tail else "")
    elif test:
        t.tests_note += "; none to run"
    return t


def _tree(repo: Path, commit: str) -> str:
    return git(repo, "rev-parse", "--verify", f"{commit}^{{tree}}").strip() if commit else ""


# What a change may hold for an empty choice of tests to prove its merge. No .txt: requirements.txt, constraints.txt,
# CMakeLists.txt and the data files a program reads are no prose.
PROSE = (".md", ".rst")


def _fork(repo: Path, ours: str, head: str) -> str:
    """The one commit where ``head`` leaves ``ours``, '' when there is none or more than one (a criss-cross merge)."""
    found = git(repo, "merge-base", "--all", ours, head, allow=(0, 1, 128)).split()
    return found[0] if len(found) == 1 else ""


def _holds(p: dict, g: mergeready.Gate, repo: Path, tree: str) -> bool:
    """Whether the proof ``p`` is of ``g``'s merge onto the base this gate read (brain.mergedoor.holds)."""
    return mergedoor.holds(p, g.base_sha, tree, lambda: _fork(repo, g.base_sha, g.head))


def untested_code(repo: Path, base: str, result: str, tests: list[str]) -> str:
    """Why an empty choice of tests proves nothing: the change holds more than prose (a script, a schema, any language:
    nothing ran on it). '' when tests were chosen, or it is prose alone."""
    if tests:
        return ""
    code = sorted(f for f in mergeready._names(repo, base, result) if not f.lower().endswith(PROSE))
    return (f"no test was chosen for {len(code)} file(s) that are not prose: {', '.join(code[:3])} (merge the base "
            "into the PR: its own CI then runs on the merged tree)") if code else ""


def carried(g: mergeready.Gate, repo: Path) -> list[dict]:
    """The proofs an earlier stamp of this same head holds that still count: of a merge onto the base this gate read,
    or of a set's (its tree is judged at the merge). [] when there is none, or it cannot be read."""
    try:
        rec = mergedoor.read_stamp(g.slug, g.head)
        if rec is None or mergedoor._stamp_refusal(rec, g.slug, g.pr, g.head) or rec.get("base") != g.base:
            return []
        tree = _tree(repo, g.base_sha)
    except (mergedoor.DoorError, AuditError):
        return []
    return [p for p in mergedoor.proofs(rec) if p["how"] == "together" or _holds(p, g, repo, tree)]


def _proved_now(g: mergeready.Gate, repo: Path) -> str:
    """How the merged tree of ``g`` is proved on the base it read, '' when it is not."""
    tree = _tree(repo, g.base_sha)
    p = next((p for p in g.tested if _holds(p, g, repo, tree)), None)
    if p is None:
        return ""
    if p["how"] == "head":
        return f"the head holds {g.base} at {g.base_sha[:8]}: its own checks ran on the merged tree"
    before = ", ".join(f"#{n}" for n in p.get("after") or []) if p["how"] == "together" else ""
    ran = f"{p['tests']} test module(s)" if "tests" in p else f"the targeted tests of {p.get('by') or 'a merger'}"
    return (f"{ran} green on the merge onto {g.base} at {g.base_sha[:8]}"
            + (f", with {before} before it" if before else ""))


def _test_merge(g: mergeready.Gate, repo: Path, python: str, project: str) -> str:
    """The tests of GitHub's merge of ``g``'s head onto the base it read: '' with the proof added, else what is not."""
    result, steps = integrate(repo, g.base_sha, [(g.pr, g.head)])
    s = steps[0]
    if not s.merged or s.as_text:
        return f"its merge conflicts on {', '.join(s.conflicts or s.as_text) or '(no tree)'}: merge {g.base} into it"
    tests, note, failed = chosen_tests(repo, g.base_sha, s.github, project)
    if not failed and _fork(repo, g.base_sha, g.head) != g.base_sha:   # else its own CI saw this tree, and skipped it
        failed = untested_code(repo, g.base_sha, s.github, tests)
    if failed:
        return failed
    if tests:
        rc, tail = run_tests(repo, s.github, tests, python)
        if rc:
            return f"{note}; pytest exit {rc} on the merged tree: {tail}"
    g.tested.append({"how": "tests", "onto": g.base_sha, "commit": s.github, "tests": len(tests)})
    return ""


def prove(g: mergeready.Gate, repo: Path, required: bool, test: bool = False, python: str = "",
          project: str = "") -> None:
    """The check ``merged-tree`` of one PR (module docstring), added when the repo asks for it (``required``) or under
    ``test``; the tests run only when the head needs them and nothing else blocks it."""
    _carry(g, repo)
    if not (required or test):
        return
    if not _proved_now(g, repo):
        if not test:
            holds = _fork(repo, g.base_sha, g.head) == g.base_sha
            why = ((f"it holds {g.base} at {g.base_sha[:8]}, but none of its checks ran (all skipped or neutral)" if holds else
                    f"behind {g.base}, and its merge onto {g.base_sha[:8]} was not tested") + f": brain merge-ready {g.pr} --test")
        elif not g.ready:
            why = "not tested: what blocks above comes first"
        else:
            why = _test_merge(g, repo, python, project)
        if why:
            g.add(mergeready.MERGED_TREE, False, why)
            return
    g.add(mergeready.MERGED_TREE, True, _proved_now(g, repo))


def _carry(g: mergeready.Gate, repo: Path) -> None:
    g.tested += [p for p in carried(g, repo) if p not in g.tested]


def _set_proof(t: Together, repo: Path) -> tuple[dict | None, str]:
    """(the proof the set's green tests give its last head, why there is none): its merge onto the tree the ones before
    it leave, from the commit where it leaves them. None without ``--test``, with red tests, when the last head's own
    change has no test (another PR's prove nothing of it), when GitHub's merges make another tree, or when the head
    leaves the others at more than one commit."""
    if len(t.steps) < 2 or t.left or not t.tests_run or t.tests_error or t.tests_rc not in (None, 0):
        return None, ""
    before, last = t.steps[-2].github, t.steps[-1]
    if last.as_text or _tree(repo, last.github) != _tree(repo, t.result):
        return None, ("GitHub merges with no driver, into another tree than the one tested here: once they merged, merge "
                      f"{t.gates[-1].base} into it")
    why, fork = untested_code(repo, before, last.github, t.own), _fork(repo, before, last.head)
    if why or not fork:
        return None, why or f"it leaves the PRs before it at more than one commit: once they merged, merge {t.gates[-1].base} into it"
    return {"how": "together", "onto_tree": _tree(repo, before), "merge_base": fork, "commit": t.result,
            "tests": len(t.tests), "after": [s.pr for s in t.steps[:-1]]}, ""


def _proved_in_order(g: mergeready.Gate, t: Together, repo: Path) -> str:
    """How ``g`` is proved once the PRs before it in the set's order merged onto the base as this check read it, '' when
    it is not: a proof of the same set on an older base is of another tree."""
    merged = [s for s in t.steps if s.merged]
    i = next((k for k, s in enumerate(merged) if s.pr == g.pr), 0)
    before = [s.pr for s in merged[:i]]
    ok = before and any(p["how"] == "together" and p["onto_tree"] == _tree(repo, merged[i - 1].github)
                        and p["merge_base"] == _fork(repo, merged[i - 1].github, g.head) for p in g.tested)
    return f"tests green with {', '.join(f'#{n}' for n in before)} before it: it merges after them" if ok else ""


NOT_RUN = (124, 127)   # run_tests: no answer in time, no Python: nothing was seen red


def _red_again(t: Together, repo: Path) -> None:
    """The set's tests are red: an earlier green run on the same merged tree, in whatever order, proves nothing any
    more, so the stamp of each head that holds such a proof is removed."""
    if not t.tests_run or t.tests_rc in (None, 0, *NOT_RUN) or len(t.steps) < 2 or t.left:
        return
    red, before = _tree(repo, t.result), _tree(repo, t.steps[-2].github)
    last = t.steps[-1].pr

    def same(p: dict, pr: int) -> bool:   # the same order by its tree (a commit of another clone may not be here), or any
        if pr == last and p["onto_tree"] == before:
            return True
        with contextlib.suppress(AuditError):
            return _tree(repo, str(p.get("commit") or "")) == red
        return False
    for g in t.gates:
        with contextlib.suppress(mergedoor.DoorError):
            if any(p["how"] == "together" and same(p, g.pr) for p in mergedoor.proofs(mergedoor.read_stamp(g.slug, g.head))):
                mergeready.forget(g.slug, g.head)


def prove_set(t: Together, repo: Path, required: bool) -> None:
    """The proofs of a set (module docstring): its last head's, then, in a repo that asks for one, the check
    ``merged-tree`` of each head."""
    if t.error:
        return
    _red_again(t, repo)
    proof, why = _set_proof(t, repo)
    if why:
        t.tests_note += f"; #{t.steps[-1].pr} gets no proof of its merge after the others: {why}"
    for g in t.gates:
        _carry(g, repo)
        if proof and g.pr == t.steps[-1].pr and proof not in g.tested:
            g.tested.append(proof)
        if required:
            how = _proved_now(g, repo) or _proved_in_order(g, t, repo)
            said = f"; in the set, {why}" if why and g.pr == t.steps[-1].pr else ""
            g.add(mergeready.MERGED_TREE, bool(how), how or f"its own merge onto {g.base} at {g.base_sha[:8]} was not "
                                                            f"tested: brain merge-ready {g.pr} --test{said}")


def stamps(t: Together) -> list[Path]:
    """The stamp of each head ready as it is, naming the PRs it was checked with and the merge order."""
    order = t.order
    return [mergeready.stamp(g, {"with": [p for p in order if p != g.pr], "order": order, "integrated": t.result,
                                 "tests": t.tests, "tests_rc": t.tests_rc}) for g in t.stampable()]


def _step_line(s: Step, before: list[int]) -> str:
    """One head's line: left out, to merge the base into after those before it, its own text conflict, or clean."""
    after = ", ".join(f"#{n}" for n in before)
    if not s.merged:
        return f"  BLOCK #{s.pr} conflicts after {after or 'the base'}: " + ", ".join(s.conflicts or ["(no tree)"])
    if s.needs_new_head:
        return (f"  then  #{s.pr}: once {after} merged, GitHub sees a conflict on {', '.join(s.as_text)}: merge the "
                "base into it locally (the driver resolves it), push, CI again; no stamp for this head")
    if s.as_text:
        return f"  note  #{s.pr}: its own merge conflicts as text on {', '.join(s.as_text)} (GitHub)"
    return f"  ok    #{s.pr} merges clean"


def lines(t: Together) -> list[str]:
    out = []
    for g in t.gates:
        out += mergeready.lines(g)
    if t.error:
        return out + [f"together: {t.error}"]
    out.append(f"together onto {t.base[:8]}: " + ("READY" if t.ready else "not ready")
               + f"; merge order: {', '.join(f'#{n}' for n in t.order) or 'none'}")
    before: list[int] = []
    for s in t.steps:
        out.append(_step_line(s, before))
        if s.merged:
            before.append(s.pr)
    out.append(f"  tests {t.tests_note or 'not chosen (a head did not merge)'}")
    if t.tests_error:
        out.append(f"  BLOCK tests: {t.tests_error}")
    if t.tests:
        out.append("        pytest " + " ".join(t.tests))
    return out

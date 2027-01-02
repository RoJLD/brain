"""``brain adr``: the project's decision log (notes/decisions.md), append-only, and its ADRs read back; a log with
its fragments' folder (notes/decisions/) gets each new ADR as a file of its own (brain.notes, research_graph.fragments)."""

from __future__ import annotations

import contextlib
import errno
import hashlib
import os
import re
import shlex
import shutil
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

from .. import filelock, graph, notes, pins, reads, revisit, targets
from ._common import _print_json, _project, _read_stores, _store, _text

ORDER = 80   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 80   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain adr show REF [--titles] [--json]   instead of reading the decision log by hand: the ADR REF names (its id,
                 its title, or the start of its id), else the ADRs that decide the node REF (a rule, an item, a spec),
                 each with its text and whether a later ADR supersedes it; --titles: their headings only
  brain adr new TITLE --context C --decision D --why W --revisit R [--why-not-script S] [--decides ID]...   appended
                 to the log, or, once its fragments' folder exists (notes/decisions/), written as notes/decisions/<id>.md
                 (docs/formats.md, « A log's fragments »); its edges next: exit 1 when one cannot be written, named
                 with the command that adds it, the ADR kept in its log
  brain adr new --reverses ADR --trigger T --decision D --why W --migration M ...   REVERSAL: <title>, supersedes
  brain adr new ... --scope S --target ID=COMPAT[:note]... [--leaves-open T]   a one-way door (a persisted format, a
                 public contract or CLI key, a licence, a security invariant, an identity or key, the graph's schema):
                 its Scope (what it covers, up to which wave or era) and its Target compatibility (each future need it
                 touches, COMPAT compatible, extension-point or to-review, and what it leaves open); one without the
                 other is written TODO (docs/adr-target.md)
  brain adr new ... --rests-on ID[=HOLDS]... --revisit-when ID=WHEN...   its premises as graph edges (rests_on,
                 revisit_when; docs/premises.md), from the new ADR to existing nodes, checked before the log is written
  brain adr new ... --affects ID=EFFECT[:VIA]... [--no-affects]   what the new ADR does to the decisions in force:
                 affects edges (EFFECT invalidates, weakens, enables, confirms); with --reverses or --decides, the
                 ones brain decision impact computes from the ADR it supersedes and the nodes it decides (one level)
                 are recorded too, and the choices to review are printed (--no-affects: neither)
  brain adr pin ID [--touches PATH|CODEREF...] [--holds LINE] [--alias NAME] [--date D]   pin an ADR, an SDR or an
                 answered DDR to the code it governs, in pins.yaml beside the decision log (docs/pins.md): the
                 invariant it holds (one line, never edited: an override is a new ADR, brain adr new --reverses) and
                 its touches (a file, a folder/, a glob or a CodeRef; given again, added; needed for a new pin); brain
                 impact --diff lists the pinned decisions a change touches, and brain review check --pr N / brain
                 merge-ready refuse until the PR body says Keeps ID or Overrides ID: why. --alias: the pin's public
                 name, which a public repo's PR body says in place of the private ID (Keeps NAME; default
                 pin-<8 hex of the ID's sha-256>)
  brain adr target [--needs] [--json]   the advisory target check of the one-way-door ADRs (decision.target-compat-
                 missing, decision.review-trigger-missing, decision.target-unreferenced: an open need of a module the
                 ADR decides that its target compatibility does not cite; decision.premise-missing: one that rests on
                 no premise, in a store with the decisions layer v2); --needs: the register of future needs it
                 reads (the planned features, the pending milestones with a trigger, the open items of later waves and
                 of the pending eras), computed from the graph; exit 0 (advisory)
  brain adr revisit [--all] [--today D] [--json]   the ADRs in force whose « Revisit if » is already met or lapsed,
                 read from their prose at zero token (docs/revisit.md): a node it names now done, reached, have,
                 retired, answered, integrated or archived (dropped: lapsed), a wave closed, a day or a span (« after a
                 month ») reached, a key of config.json whose value differs from the ADR's day; each with its
                 evidence. A flagged ADR that a later ADR names by its id, dated on or after its newest trigger, is
                 reviewed and left out (--all shows it); --today D: the day the dates and spans are checked against
                 (the graph and config.json are read as they are); exit 0 (a report), 1 on a malformed --today
"""
DECLARE = {   # what each form does (brain.commands._declare)
    "adr show": {"kind": "read", "expose": "core"},
    "adr target": {"kind": "read", "expose": "records"},
    "adr revisit": {"kind": "read", "flags": {"--all": "read"}, "expose": "records"},
    "adr new": {"kind": "write", "expose": "records"},
    "adr pin": {"kind": "write", "expose": "records"},
}


def cmd_show(args, root: Path) -> int:
    """``brain adr show``: an ADR's text, or the ADRs that decide a node (brain.reads)."""
    try:
        out = reads.adr_show(_project(args, root), root, _read_stores(args, root), args.ref)
    except reads.ReadError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    if args.json:
        _print_json(out)
    else:
        print("\n".join(reads.render_adrs(out, titles=args.titles)))
    return 0


def _one_way(args, fields: dict) -> dict:
    """``fields`` with a one-way door's Target compatibility (``--target``, ``--leaves-open``); one of Scope and Target
    given alone, the other is written TODO. ValueError on a malformed ``--target``."""
    fields = {**fields, "target": targets.target_text(args.target or [], _text(args.leaves_open) or "")}
    if fields["scope"] or fields["target"]:
        fields.update(scope=fields["scope"] or notes.TODO, target=fields["target"] or notes.TODO)
    return fields


def _explicit_affects(values) -> list[tuple[str, dict]]:
    """``--affects ID=EFFECT[:VIA]`` values as (id, props)."""
    from .. import premises
    out = []
    for raw in values or []:
        nid, eq, rest = str(raw).partition("=")
        effect, _, via = rest.partition(":")
        if not nid.strip() or not eq or not effect.strip():
            raise premises.PremiseError(f"--affects {raw!r}: ID=EFFECT[:VIA] (EFFECT invalidates, weakens, enables, "
                                        "confirms)")
        out.append((nid.strip(), {"effect": effect.strip(), **({"via": via.strip()} if via.strip() else {})}))
    return out


def _check_adr_edges(store: Path, decides: list[str], reverses: str) -> None:
    """GraphError, before the log is written, when an edge of the new ADR cannot be: its type not in the schema, a
    --decides node unknown, or an edge outside the schema's endpoints (graph.check_edges, the new ADR typed ADR)."""
    from .. import premises
    etypes = graph.load_schema(store).get("edge_types") or []
    for etype, wanted in (("supersedes", reverses), ("decided_by", decides)):
        if wanted and etype not in etypes:
            raise graph.GraphError(f"{etype}: not an edge type of {store / 'schema.yaml'}")
    index = graph.node_index(store)
    for target in decides:
        if target not in index:
            raise graph.GraphError(f"{target}: unknown node (--decides)")
    new = premises.PENDING_ADR
    graph.check_edges(store, [{"from": t, "to": new, "type": "decided_by"} for t in decides]
                      + [{"from": new, "to": r, "type": "supersedes"} for r in [reverses] if r], {new: "ADR"})


# What Windows answers for a moment while an indexer, an antivirus or another reader holds a file: tried again. The rest
# (a full disk, a read-only file system) is not, and is said at once.
TRANSIENT = frozenset({errno.EINVAL, errno.EACCES, errno.EPERM, errno.EBUSY, errno.EAGAIN})
TRY_S, MOVE_S = 2.0, 1.0   # how long one layer file is tried, the first second to move the new one in its place
LOCK_TTL, LOCK_WAIT = 60.0, 20.0
_COPY_RE = re.compile(r"\.(.+\.yaml)\.([0-9]+)(?:\.[0-9]+)?\.tmp")   # _beside's names: the layer's, the process
# The files of one ADR together, past which each gets two tries: the next adr new waits on them. A file cut short has
# its own TRY_S to be put back.
ALL_S = LOCK_WAIT / 2


@contextlib.contextmanager
def _store_lock(store: Path):
    """One ``brain adr new`` at a time on a store (a lease of BRAIN_HOME/locks): its log and its edges files are read,
    then written whole. A lock that cannot be had is said and done without: never a refusal."""
    key = hashlib.sha256(os.path.normcase(str(store.resolve())).encode("utf-8")).hexdigest()[:12]
    lock = filelock.Lock(f"graph-{key}", LOCK_TTL, what="brain adr new (a store's log and edges)")
    try:
        lock.acquire(wait=LOCK_WAIT)
    except (filelock.Held, filelock.LockError, OSError) as exc:
        print(f"brain: warning: {exc}: written without the lock", file=sys.stderr)
        yield
        return
    with lock:
        yield


def _patiently(do, until: float | None = None):
    """``do()``, tried again until ``until`` (a monotonic time; :data:`TRY_S` seconds by default) while the system
    refuses it for a moment (:data:`TRANSIENT`); once more at least, for a machine that takes that long to read the
    store."""
    until, pause, tried = time.monotonic() + TRY_S if until is None else until, 0.05, False
    while True:
        try:
            return do()
        except OSError as exc:
            if exc.errno not in TRANSIENT or tried and time.monotonic() + pause > until:
                raise
        time.sleep(pause)
        pause, tried = min(2 * pause, 0.4), True


def _append(store: Path, group: list[dict], name: str, note: str, types: dict[str, str], move_until: float) -> None:
    """``group`` at the end of the layer file ``name``, by graph.append_edges on a copy of it, put in its place in one
    move: a write refused or cut anywhere leaves the file as it was. A file another writer changed meanwhile is read
    again (EAGAIN: :func:`_patiently`); one a reader still holds open at ``move_until``, which Windows then refuses to
    replace, is written in place, as is one whose folder still takes no new file then."""
    graph.check_edges(store, group, types)   # against the store's own nodes, which the copy does not hold
    path = graph.layer_file(store, name)
    path = path.resolve() if path.is_symlink() else path   # the file itself is written, never the link
    before = path.read_bytes() if path.is_file() else None
    if before is not None and not os.access(path, os.W_OK):
        raise PermissionError(errno.EACCES, "read-only", str(path))
    after = _with_edges(store, group, name, note)
    path.parent.mkdir(exist_ok=True)
    fresh, moved = _beside(path), False
    try:
        try:
            fresh.write_bytes(after)
        except PermissionError:
            if before is None or time.monotonic() < move_until:
                raise
            fresh = _elsewhere(path, after)
            _unchanged(path, before)
        else:
            if before is not None:
                shutil.copymode(path, fresh)
            moved = _moved(fresh, path, before, move_until)
    except BaseException:
        _drop(fresh)
        raise
    if not moved:
        _in_place(path, before, after, fresh)


def _with_edges(store: Path, group: list[dict], name: str, note: str) -> bytes:
    """The layer file ``name`` with ``group`` at its end: graph.append_edges on a copy, in a temporary folder."""
    try:
        with tempfile.TemporaryDirectory(prefix="brain-adr-") as tmp:
            copy = Path(tmp)
            for rel in ("schema.yaml", graph.WORK_EDGES, name):   # the work layer's: the line ends of a new file
                (copy / rel).parent.mkdir(exist_ok=True)
                if (store / rel).is_file():
                    (copy / rel).write_bytes((store / rel).read_bytes())
            graph.append_edges(copy, group, name, note)
            return (copy / name).read_bytes()
    except OSError as exc:
        if exc.filename and Path(exc.filename).is_relative_to(store):
            raise
        raise OSError(exc.errno, f"the temporary folder: {exc.strerror or exc}") from exc   # not the layer's trouble


def _beside(path: Path) -> Path:
    """The name of a copy beside ``path`` (a move within one disk): one no file has, since a copy left by a process that
    had our number may hold the only content there is."""
    names = (path.with_name(f".{path.name}.{os.getpid()}{n}.tmp") for n in ("", *(f".{i}" for i in range(1, 1000))))
    return next(f for f in names if not f.exists())


def _writing(pid: int) -> bool:
    """Whether another process ``pid`` runs; never this one, which has written nothing yet."""
    try:
        return pid != os.getpid() and filelock.pid_alive(pid)
    except OverflowError:   # no process has such a number
        return False


def _elsewhere(path: Path, after: bytes) -> Path:
    """``after`` in a file of the temporary folder, for a ``path`` whose own folder takes no new file."""
    fd, name = tempfile.mkstemp(prefix=f"brain-{path.stem}-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(after)
    except BaseException:
        _drop(Path(name))
        raise
    return Path(name)


def _drop(fresh: Path) -> None:
    with contextlib.suppress(OSError):
        fresh.unlink(missing_ok=True)


def _say_leftovers(store: Path) -> None:
    """The copies (:func:`_append`) that a ``brain adr new`` killed in the middle left beside the layers, its process
    gone: one whose layer holds all it has is removed, any other is named on stderr, since it may hold the only copy
    of some edges."""
    folders = {f.resolve().parent: f.resolve().parent for f in (store / "edges").glob("*.yaml") if f.is_symlink()}
    folders[(store / "edges").resolve()] = store / "edges"
    for f in (f for d in folders.values() for f in sorted(d.glob(".*.yaml.*.tmp"))):
        m = _COPY_RE.fullmatch(f.name)
        if not m or _writing(int(m.group(2))):
            continue
        name = m.group(1)
        try:
            whole = f.with_name(name).read_bytes().startswith(f.read_bytes())
        except OSError:   # no layer to compare it with: it may be the only copy
            whole = False
        if whole:
            _drop(f)
        else:
            print(f"brain: warning: {f}: left by a brain adr new that was stopped; it may hold edges that {name} "
                  "lacks: compare them, then delete it", file=sys.stderr)


def _unchanged(path: Path, before: bytes | None) -> None:
    """EAGAIN when ``path`` no longer holds ``before``: another writer changed it."""
    if (path.read_bytes() if path.is_file() else None) != before:
        raise BlockingIOError(errno.EAGAIN, "changed by another writer meanwhile", str(path))


def _moved(fresh: Path, path: Path, before: bytes | None, until: float) -> bool:
    """``fresh`` put in ``path``'s place, which still holds ``before`` (else EAGAIN: another writer changed it); False
    when a reader still holds it open at ``until``."""
    pause = 0.05
    while True:
        _unchanged(path, before)
        try:
            os.replace(fresh, path)
            return True
        except PermissionError:
            if time.monotonic() + pause > until:
                return False
        time.sleep(pause)
        pause = min(2 * pause, 0.4)


def _in_place(path: Path, before: bytes | None, after: bytes, fresh: Path) -> None:
    """``after`` written over ``before`` (None: no file). A write refused as the file opens has put nothing in it, and
    what it holds is left. One cut short, by the system or by an interrupt, is put back (what holds anything but the
    start of ``after`` is another writer's: left), and one refused once whole is done. ``fresh``, the whole copy, goes
    once ``path`` is known to be whole."""
    try:
        path.write_bytes(after)
    except BaseException as exc:
        if isinstance(exc, OSError) and exc.filename is not None:   # open() names its file, a write does not
            _drop(fresh)
            raise
        until, cut = time.monotonic() + TRY_S, False
        try:
            now = _patiently(lambda: path.read_bytes() if path.exists() else before, until)
            cut = now not in (before, after) and after.startswith(now)
            if cut:
                _patiently(path.unlink if before is None else lambda: path.write_bytes(before), until)
        except BaseException as left:   # a second interrupt too
            why = getattr(left, "strerror", "") or str(left) or type(left).__name__
            kept = f"{fresh.name}, beside it" if fresh.parent == path.parent else str(fresh)
            said = (f"cut short, and not put back ({why}): its whole content is in {kept}" if cut else
                    f"maybe cut short, it cannot be read ({why}): compare it with {kept}, the whole content it was to "
                    "have")
            if isinstance(exc, OSError) and isinstance(left, OSError):
                raise OSError(errno.EIO, said) from left
            print(f"brain: {path}: {said}", file=sys.stderr)
            raise (exc if isinstance(left, OSError) else left) from None   # the interrupt goes on
        if now != after or not isinstance(exc, OSError):
            _drop(fresh)
            raise
    _drop(fresh)


def _slot(edge: dict) -> tuple:
    """What an edge takes: a pair of nodes holds one edge, and one premise of each type (graph.link)."""
    etype = edge.get("type")
    return edge.get("from"), edge.get("to"), etype if etype in graph.PREMISE_EDGES else ""


def _held_edges(store: Path) -> dict[tuple, tuple[dict, str]]:
    """{slot: (edge, file)} of the store's edges; GraphError when a layer does not read."""
    out = {}
    for f in [store / "edges.yaml", *sorted((store / "edges").glob("*.yaml"))]:
        try:
            out.update({_slot(e): (e, f.name) for e in graph.load_yaml_list(f) if isinstance(e, dict)})
        except (ValueError, graph._yaml().YAMLError) as exc:   # ValueError: not UTF-8
            raise graph.GraphError(f"{f}: not readable, nothing written: {' '.join(str(exc).split())}") from exc
    return out


class _Edges:
    """The new ADR's edges, written once its log is: one write per layer file, not one per edge. Nothing here raises:
    ``written``, and ``missing``: (edge, its file, why) of each edge the store does not hold."""

    def __init__(self, store: Path, new: str, today: str = "", pending: tuple = (), held: dict | None = None) -> None:
        self.store, self.types = store, dict.fromkeys([new, *pending], "ADR")
        self.note = f"{today or date.today().isoformat()}: {new} (brain adr new)"
        self.held = held or {}   # the edges the store had before this ADR
        self.left = ALL_S   # the time left to all its files
        self.written: list[dict] = []
        self.missing: list[tuple[dict, str, str]] = []

    def write(self, edges: list[dict], file: str) -> list[dict]:
        """The edges of ``edges`` written to ``file`` (a node with files of its own: to its edges file)."""
        groups: dict[str, list[dict]] = {}
        now = time.monotonic()
        end = now + self.left
        until = min(now + TRY_S, end)   # for the reads of all of them
        for e in edges:
            have, there = self.held.get(_slot(e), ({}, ""))
            if have:   # an ADR written again after its log was put back: never a second edge
                said = f"already linked ({have.get('type')} in {there})"
                same = e["type"] not in graph.PREMISE_EDGES or (have.get("props") or {}) == (e.get("props") or {})
                if have.get("type") == e["type"] and same:
                    print(f"note: {e['from']} -> {e['to']}: {said}, kept as it is", file=sys.stderr)
                else:
                    self._miss([e], file, f"{said}, with other values" if have.get("type") == e["type"] else said)
                continue
            try:
                own = _patiently(lambda src=e["from"]: graph._own_edges_file(self.store, src)
                                 if file == graph.WORK_EDGES else "", until)
            except OSError as exc:
                self._miss([e], file, exc)
                continue
            groups.setdefault(own or file, []).append(e)
        done = []
        for name, group in groups.items():
            now = time.monotonic()
            move_until = min(now + MOVE_S, end)
            try:
                _patiently(lambda g=group, n=name, t=move_until: _append(self.store, g, n, self.note, self.types, t),
                           min(now + TRY_S, end))
            except (graph.GraphError, OSError, ValueError, graph._yaml().YAMLError) as exc:
                self._miss(group, name, exc)
            else:
                done += group
        self.left = max(0.0, end - time.monotonic())
        self.written += done
        return done

    def _miss(self, group: list[dict], file: str, why) -> None:
        if isinstance(why, OSError):
            why = f"{why.strerror or why} (OSError {why.errno})"
        self.missing += [(e, file, " ".join(str(why).split())) for e in group]


def _how(edge: dict, file: str, brain: str) -> str:
    """The command that adds an edge ``brain adr new`` could not write (its values quoted for a POSIX shell)."""
    if edge["type"] not in graph.PREMISE_EDGES:
        own = file == graph.WORK_EDGES or file == f"edges/{edge['from']}.yaml"
        return (f"{brain} item link {edge['from']} {edge['type']} {edge['to']}"
                + ("" if own else f" --edges-file {shlex.quote(file)}"))
    props = "".join(f" --{k}={shlex.quote(str(v))}" for k, v in (edge.get("props") or {}).items())
    return f"{brain} decision premise add {edge['from']} --{edge['type'].replace('_', '-')} {edge['to']}{props}"


def _say_missing(args, new: str, missing: list[tuple[dict, str, str]]) -> None:
    """Each edge of ``new`` that is not written, on stderr, with why and the command that adds it."""
    whys = dict.fromkeys(f"{file}: {why}" for _, file, why in missing)
    brain = "brain" + "".join(f" --{k} {shlex.quote(str(getattr(args, k)))}" for k in ("root", "project", "store")
                              if getattr(args, k, None))
    print(f"brain: {len(missing)} edge(s) of {new} not written ({'; '.join(whys)}); the ADR is in its log: run brain "
          "sync, then add each:", file=sys.stderr)
    for edge, file, why in missing:
        if why.startswith("already linked"):   # the edge that holds its place goes first
            print(f"  {brain} " + (f"decision premise rm {edge['from']} {edge['to']} --type {edge['type']}"
                                   if edge["type"] in graph.PREMISE_EDGES else
                                   f"item unlink {edge['from']} {edge['to']}"), file=sys.stderr)
        print(f"  {_how(edge, file, brain)}", file=sys.stderr)


def _distinct(planned: list[tuple[str, str, dict]]) -> list[tuple[str, str, dict]]:
    """The premises asked for, one given twice kept once; PremiseError when it is given with two different values."""
    from .. import premises
    out: dict[tuple[str, str], dict] = {}
    for etype, target, props in planned:
        if out.setdefault((etype, target), props) != props:
            raise premises.PremiseError(f"{target}: given twice as {etype}, with different values")
    return [(etype, target, props) for (etype, target), props in out.items()]


def _affect_rows(root: Path, store: Path, supersedes: str, decides: list[str], given: set[str]) -> list[dict]:
    """What brain decision impact finds one level from what the new ADR changes (the ADR it supersedes, as removed;
    the nodes it decides, as changed), read before any edge of the new ADR is written (the store still loads); an id
    ``given`` by --affects left as given; [] in a store with no decisions layer v2."""
    from .. import decisionimpact as di
    from .. import premises
    changed = [di.Changed(supersedes, "removed", after="superseded", source="adr")] if supersedes else []
    changed += [di.Changed(t, "changed", source="adr") for t in decides]
    if not changed or not premises.supported(store):
        return []
    try:
        g, _ = di.load(store, root)
        rows = di.walk(g, changed, 1) if g is not None else []
    except Exception as exc:  # noqa: BLE001 - the log is written: its edges come first, the affects are a bonus
        print(f"brain: warning: affects not computed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return []
    # a decided ADR's own affects and supersedes are its own, never the new ADR's
    return [r for r in rows if r["id"] not in given and r["edge"] not in ("affects", "supersedes")]


def _computed_affects(store: Path, new: str, rows: list[dict], today: str,
                      out: _Edges | None = None) -> tuple[list[dict], list[str]]:
    """The affects edges of ``rows`` (an effect of v1) written from the new ADR, in one write, and the ids to
    review."""
    from .. import decisionimpact as di
    from .. import premises
    out = out or _Edges(store, new, today)
    edges, review = [], []
    for r in rows:
        if r["id"] == new:
            continue
        if r["effect"] not in di.EFFECTS:
            review.append(r["id"])
            continue
        outside = graph.endpoint_problems(store, [{"from": new, "to": r["id"], "type": premises.AFFECTS}],
                                          {new: "ADR"})
        if outside:   # said and left to review, never dropped in silence (the log is written already)
            print(f"note: {'; '.join(outside)}: the computed affects edge is not written", file=sys.stderr)
            review.append(r["id"])
            continue
        try:
            edges.append(premises.check_add(store, new, premises.AFFECTS, r["id"],
                                            {"effect": r["effect"], "via": r["via"]}, pending={new}))
        except premises.PremiseError:   # already written (a re-run): kept as it is
            continue
    return out.write(edges, premises.FILE), review


def _write_adr(args, root: Path, store: Path, path: Path, fields: dict, decides: list[str],
               planned: list[tuple[str, str, dict]]) -> tuple[dict, _Edges, list[str]]:
    """The ADR in its log, then its edges, every one checked before the log is written: (what notes.adr_new wrote,
    the edges written and missing, the ids to review)."""
    from .. import premises
    edged = planned or decides or args.reverses
    held = _held_edges(store) if edged else {}   # a layer that does not read is said here, before the log is written
    premise_edges = [premises.check_add(store, premises.PENDING_ADR, etype, target, props,   # its id: not known yet
                                        pending={premises.PENDING_ADR}) for etype, target, props in planned]
    out = notes.adr_new(path, args.title or "", fields, day=args.date, reverses=args.reverses or "")
    new, old = out["id"], out["supersedes"]
    rows = [] if args.no_affects else _affect_rows(root, store, old, decides,
                                                   {t for e, t, _ in planned if e == premises.AFFECTS})
    edges = _Edges(store, new, args.date or "", (old,) if old else (), held)
    edges.write([{"from": new, "to": old, "type": "supersedes"}] * bool(old)
                + [{"from": t, "to": new, "type": "decided_by"} for t in decides], args.edges_file)
    edges.write([{**e, "from": new} for e in premise_edges], premises.FILE)
    review = []
    try:
        _, review = _patiently(lambda: _computed_affects(store, new, rows, args.date or "", edges))
    except (graph.GraphError, OSError, ValueError, graph._yaml().YAMLError) as exc:   # a bonus: said, the rest stands
        print(f"brain: warning: the computed affects are not written: {type(exc).__name__}: {exc} (brain decision "
              f"impact {new} lists them)", file=sys.stderr)
    return out, edges, review


def cmd_adr(args, root: Path) -> int:
    path = Path(args.file).resolve() if args.file else _project(args, root).decisions
    fields = {k: _text(getattr(args, k)) for k in ("context", "decision", "why", "revisit", "why_not_script",
                                                    "trigger", "migration", "scope")}
    try:
        fields = _one_way(args, fields)
    except ValueError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    store = _store(args, root)
    from .. import premises
    try:
        rests, revisits = premises.parse_rests(args.rests_on), premises.parse_revisits(args.revisit_when)
    except premises.PremiseError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    decides = list(dict.fromkeys(args.decides or []))
    try:
        if not (store / "schema.yaml").is_file():   # checked before anything is written, as every edge is
            raise graph.GraphError(f"{store}: no graph store here (no schema.yaml): brain init, or --store")
        _check_adr_edges(store, decides, args.reverses or "")   # before writing: every edge possible
        if decides or args.reverses:   # the edges' file, checked before the log is written
            graph.layer_file(store, args.edges_file)
        planned = [(premises.REST, t, p) for t, p in rests] + [(premises.REVISIT, t, p) for t, p in revisits]
        planned += [(premises.AFFECTS, t, p) for t, p in _explicit_affects(args.affects)]
        with _store_lock(store):
            _say_leftovers(store)
            out, edges, review = _write_adr(args, root, store, path, fields, decides, _distinct(planned))
    except (notes.NotesError, graph.GraphError, premises.PremiseError) as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:   # a log or layer file that cannot be written: said, never a traceback
        print(f"brain: {exc.filename or path}: {exc.strerror or exc}", file=sys.stderr)
        return 1
    where = path.name if out["file"] == path else f"{path.stem}/{out['file'].name} (a fragment of {path.name})"
    print(f"adr: {out['id']} appended to {where}" + (f"; {len(edges.written)} edge(s)" if edges.written else "")
          + "; then brain sync and brain check")
    affected = [e for e in edges.written if e.get("type") == "affects"]
    if affected:
        print(f"affects ({len(affected)}): " + ", ".join(f"{e['to']} {e['props']['effect']}" for e in affected))
    if not args.no_affects and review:
        print(f"to review ({len(review)}; brain decision impact {out['id']}): {', '.join(review[:8])}"
              + (" ..." if len(review) > 8 else ""))
    if out["todo"]:
        print(f"brain: warning: fields left TODO: {', '.join(out['todo'])} (fill them before the commit)")
    if edges.missing:
        _say_missing(args, out["id"], edges.missing)
        return 1
    return 0


def cmd_pin(args, root: Path) -> int:
    """``brain adr pin``: a decision pinned to the code it governs (brain.pins)."""
    try:
        pin, verb = pins.add(_project(args, root), args.id, list(args.touches or []), _text(args.holds) or "",
                             args.date or date.today().isoformat(), alias=args.alias or "")
    except pins.PinError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    print(f"pin: {pin['decision']} {verb} ({len(pin['touches'])} touch(es)): holds {pin['holds']!r}; public alias "
          f"{pins.alias_of(pin)}; {pins.FILE} beside the decision log, then brain check")
    return 0


def cmd_target(args, root: Path) -> int:
    """``brain adr target``: the advisory check of the one-way-door ADRs against the register (brain.targets)."""
    project, store = _project(args, root), _store(args, root)
    needs = targets.register(store, root)
    if args.needs:
        if args.json:
            _print_json(needs)
        else:
            print("\n".join(f"{n['kind']:<9} {n['id']} ({n['native_status']}, {n['phase']}"
                            f"{', ' + n['module'] if n['module'] else ''}): {n['title'][:90]}" for n in needs)
                  or "no future need in the graph")
        return 0
    logs = [p for p in (project.decision_logs or [project.decisions]) if p]
    decs = targets.decisions(store, logs, root)
    found = targets.check(decs, needs)
    from .. import premises   # a one-way door with no premise (decision.premise-missing, advisory)
    found += [targets._finding("decision.premise-missing", d, "a one-way door that rests on no premise (brain decision "
                               "premise add)") for d in premises.bare_doors(store, logs, root)]
    if args.json:
        _print_json({"decisions": len(decs), "needs": len(needs), "findings": found})
        return 0
    print(f"target check: {len(decs)} one-way-door ADR(s), {len(needs)} future need(s), {len(found)} finding(s) "
          "(advisory)")
    print("\n".join(f"  warning: {f['id']} {f['subjects'][0].partition(':')[2]}: {f['message']}" for f in found))
    return 0


def cmd_revisit(args, root: Path) -> int:
    """``brain adr revisit``: the Revisit-if triggers met or lapsed (brain.revisit)."""
    project, store = _project(args, root), _store(args, root)
    from ..premiseeval import is_day
    if args.today and not is_day(args.today):   # compared as text with the ADRs' days: 20260601 is refused
        print(f"brain: --today {args.today!r}: YYYY-MM-DD", file=sys.stderr)
        return 1
    logs = [p for p in (project.decision_logs or [project.decisions]) if p]
    rep = revisit.report(store, logs, project.root, args.today or "", show_all=args.all)
    if args.json:
        _print_json(rep)
    else:
        print("\n".join(revisit.render(rep)))
    return 0


def register(sub, ctx) -> None:
    ad = sub.add_parser("adr", help="the project's decision log (notes/decisions.md), append-only: show, "
                                    "new").add_subparsers(
        dest="adr_cmd", required=True)
    sh = ad.add_parser("show", help="an ADR's text (by id, title or the start of its id), else the ADRs that decide "
                                    "a node (a rule, an item, a spec)")
    sh.add_argument("ref", help="an ADR id or title, or a node id (rule-x, wi-x, spec-x)")
    sh.add_argument("--titles", action="store_true", help="the ADRs' headings only, not their text")
    sh.add_argument("--json", action="store_true", help="{ref, node, adrs: [{id, day, title, file, line, text}], "
                                                        "inherited}")
    an = ad.add_parser("new", help="append a dated ADR (Context, Decision, Why, Revisit if; a reversal with "
                                   "--reverses); a missing field is written TODO; a log with its fragments' folder "
                                   "(notes/decisions/) gets it as notes/decisions/<id>.md")
    an.add_argument("title", nargs="?", help="the heading's title (a reversal's default: REVERSAL: <original>)")
    an.add_argument("--context")
    an.add_argument("--decision", help="the decision (a reversal: the new decision)")
    an.add_argument("--why")
    an.add_argument("--revisit", help="Revisit if")
    an.add_argument("--why-not-script", help="for a new or extended rule: why a script cannot do it")
    an.add_argument("--reverses", help="the ADR reversed, by id or title: adds Supersedes and a supersedes edge")
    an.add_argument("--trigger", help="a reversal: what made the old decision wrong")
    an.add_argument("--migration", help="a reversal: what changes, in order")
    an.add_argument("--decides", action="append", help="node decided by this ADR: a decided_by edge (repeatable)")
    an.add_argument("--scope", help="a one-way door: what it covers, up to which wave or era")
    an.add_argument("--target", action="append", metavar="ID=COMPAT[:note]",
                    help="a one-way door: a future need it touches (a planned feature, a later item, a milestone) and "
                         "how it leaves it: compatible, extension-point or to-review (repeatable)")
    an.add_argument("--leaves-open", help="a one-way door: what it leaves open (never a later phase's design)")
    an.add_argument("--rests-on", action="append", metavar="ID[=HOLDS]",
                    help="a premise: a node the decision assumes, with the value or state assumed (repeatable; "
                         "edges/decisions.yaml, docs/premises.md)")
    an.add_argument("--revisit-when", action="append", metavar="ID=WHEN",
                    help="a premise: a node whose change would reopen it, WHEN one of done, changed, above:N, below:N, "
                         "after:DATE, wave-closed, published, judgement (repeatable)")
    an.add_argument("--affects", action="append", metavar="ID=EFFECT[:VIA]",
                    help="what the new ADR does to a decision in force: EFFECT invalidates, weakens, enables, confirms "
                         "(repeatable; an affects edge, docs/premises.md)")
    an.add_argument("--no-affects", action="store_true",
                    help="record no affects computed from --reverses and --decides (brain decision impact)")
    an.add_argument("--date", help="YYYY-MM-DD (default: today)")
    an.add_argument("--file", help="the log (default: the project's, notes/decisions.md)")
    an.add_argument("--edges-file", default="edges/work.yaml")
    pn = ad.add_parser("pin", help="pin an ADR or an answered DDR to the code it governs: the invariant it holds "
                                   "and its touches (pins.yaml, docs/pins.md)")
    pn.add_argument("id", help="the ADR, SDR or answered DDR id")
    pn.add_argument("--touches", action="append", metavar="PATH|CODEREF",
                    help="a file, a folder ending with /, a glob, or code:<repo>:<path>[::<symbol>] (repeatable; "
                         "needed for a new pin)")
    pn.add_argument("--holds", help="one line: the invariant the decision keeps (needed for a new pin)")
    pn.add_argument("--alias", help="the pin's public name, said in a public repo's PR body in place of the private "
                                    "id (Keeps NAME); default pin-<8 hex of the id's sha-256>")
    pn.add_argument("--date", help="YYYY-MM-DD (default: today)")
    at = ad.add_parser("target", help="the advisory target check of the one-way-door ADRs against the register of "
                                      "future needs (brain.targets); exit 0")
    at.add_argument("--needs", action="store_true", help="the register of future needs instead")
    at.add_argument("--json", action="store_true", help="stable keys: decisions, needs, findings (--needs: the "
                                                        "needs)")
    ar = ad.add_parser("revisit", help="the ADRs whose Revisit if is already met or lapsed (a node closed, a wave "
                                       "closed, a day past, a config key changed), each with its evidence; exit 0 "
                                       "(1 on a malformed --today)")
    ar.add_argument("--all", action="store_true", help="also the ADRs a later ADR already reviewed (names them by id, "
                                                       "dated on or after their newest trigger)")
    ar.add_argument("--today", help="YYYY-MM-DD: the day the dates and spans are checked against (default: today); "
                                    "the graph and config.json are read as they are")
    ar.add_argument("--json", action="store_true", help="stable keys (v 1): v, today, logs, adrs, with_revisit, "
                                                        "flagged [{id, day, title, file, line, revisit, triggers "
                                                        "[{kind, ref, state, day, evidence}], reviewed_by}], "
                                                        "reviewed, counts")


def run(args, root: Path) -> int:
    return {"show": cmd_show, "target": cmd_target, "pin": cmd_pin,
            "revisit": cmd_revisit}.get(args.adr_cmd, cmd_adr)(args, root)

"""``brain adr``: the project's decision log (notes/decisions.md), append-only, and its ADRs read back; a log with
its fragments' folder (notes/decisions/) gets each new ADR as a file of its own (brain.notes, research_graph.fragments)."""

from __future__ import annotations

import sys
from pathlib import Path

from .. import graph, notes, pins, reads, revisit, targets
from ._common import _print_json, _project, _read_stores, _store, _text

ORDER = 80   # its place in brain --help's list of commands (brain.commands)
USAGE_ORDER = 80   # its usage lines' place in brain --help's epilog
USAGE = """\
  brain adr show REF [--titles] [--json]   instead of reading the decision log by hand: the ADR REF names (its id,
                 its title, or the start of its id), else the ADRs that decide the node REF (a rule, an item, a spec),
                 each with its text and whether a later ADR supersedes it; --titles: their headings only
  brain adr new TITLE --context C --decision D --why W --revisit R [--why-not-script S] [--decides ID]...   appended
                 to the log, or, once its fragments' folder exists (notes/decisions/), written as notes/decisions/<id>.md
                 (docs/formats.md, « A log's fragments »)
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


def _computed_affects(store: Path, new: str, rows: list[dict], today: str) -> tuple[list[dict], list[str]]:
    """The affects edges of ``rows`` (an effect of v1) written from the new ADR, and the ids to review."""
    from .. import decisionimpact as di
    from .. import premises
    written, review = [], []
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
            written.append(premises.add(store, new, premises.AFFECTS, r["id"], {"effect": r["effect"], "via": r["via"]},
                                        today=today, via="brain adr new", pending={new}))
        except premises.PremiseError:   # already written (a re-run): kept as it is
            continue
    return written, review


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
    review: list[str] = []
    from .. import premises
    try:
        rests, revisits = premises.parse_rests(args.rests_on), premises.parse_revisits(args.revisit_when)
    except premises.PremiseError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    try:
        if not (store / "schema.yaml").is_file():   # checked before anything is written, as every edge is
            raise graph.GraphError(f"{store}: no graph store here (no schema.yaml): brain init, or --store")
        _check_adr_edges(store, args.decides or [], args.reverses or "")   # before writing: every edge possible
        if args.decides or args.reverses:   # the edges' file, checked before the log is written
            graph.layer_file(store, args.edges_file)
        planned = [(premises.REST, t, p) for t, p in rests] + [(premises.REVISIT, t, p) for t, p in revisits]
        planned += [(premises.AFFECTS, t, p) for t, p in _explicit_affects(args.affects)]
        pending = {premises.PENDING_ADR}   # the new ADR's id, not known before the log is written
        for etype, target, props in planned:   # every premise checked before the log is written
            premises.check_add(store, premises.PENDING_ADR, etype, target, props, pending=pending)
        out = notes.adr_new(path, args.title or "", fields, day=args.date, reverses=args.reverses or "")
        rows = [] if args.no_affects else _affect_rows(root, store, out["supersedes"], args.decides or [],
                                                       {t for e, t, _ in planned if e == premises.AFFECTS})
        edges = []
        if out["supersedes"]:
            edges.append(graph.link(store, out["id"], "supersedes", out["supersedes"], args.edges_file,
                                    pending={out["id"], out["supersedes"]}, via="brain adr new"))
        for target in args.decides or []:
            edges.append(graph.link(store, target, "decided_by", out["id"], args.edges_file, pending={out["id"]},
                                    via="brain adr new"))
        for etype, target, props in planned:
            edges.append(premises.add(store, out["id"], etype, target, props, today=args.date or "",
                                      via="brain adr new", pending={out["id"]}))
        computed, review = _computed_affects(store, out["id"], rows, args.date or "")
        edges += computed
    except (notes.NotesError, graph.GraphError, premises.PremiseError) as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:   # a log or layer file that cannot be written: said, never a traceback
        print(f"brain: {exc.filename or path}: {exc.strerror or exc}", file=sys.stderr)
        return 1
    where = path.name if out["file"] == path else f"{path.stem}/{out['file'].name} (a fragment of {path.name})"
    print(f"adr: {out['id']} appended to {where}" + (f"; {len(edges)} edge(s)" if edges else "")
          + "; then brain sync and brain check")
    affected = [e for e in edges if e.get("type") == "affects"]
    if affected:
        print(f"affects ({len(affected)}): " + ", ".join(f"{e['to']} {e['props']['effect']}" for e in affected))
    if not args.no_affects and review:
        print(f"to review ({len(review)}; brain decision impact {out['id']}): {', '.join(review[:8])}"
              + (" ..." if len(review) > 8 else ""))
    if out["todo"]:
        print(f"brain: warning: fields left TODO: {', '.join(out['todo'])} (fill them before the commit)")
    return 0


def cmd_pin(args, root: Path) -> int:
    """``brain adr pin``: a decision pinned to the code it governs (brain.pins)."""
    from datetime import date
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

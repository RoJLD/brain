"""``brain decision``: the owner's decision queue (records/ddr): ask, pending, answer, ack."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .. import answerapply, answers, batch, config, decisions, defaults, graph, nightmark, notes, notify, projects
from .. import queue, records, skew
from ._common import (
    _notify_project,
    _now,
    _on_main,
    _print_json,
    _project,
    _queue_changed,
    _scope,
    _store,
    _text,
    _whole,
)

ORDER = 90   # its place in brain --help's list of commands (brain.commands)
PHASE = "both"   # its handlers: early first, then run with the root (brain.commands)
USAGE_ORDER = 90   # its usage lines' place in brain --help's epilog
RUNS_VIA = {   # brain perf --usage: how a subcommand that may never run from the CLI is reached (brain.adoption)
    "decision announce": "wired: the SessionStart hook announce.sh runs hooks/announce.py, not the CLI",
    "decision view": "wired: brain sync and each command that changes the queue write its view",
}
USAGE = """\
  brain decision ask --title T --question Q --option "A: consequences"... --why W [--multi] [--blocking] ...
                 [--low-stakes]: applied at once, provisionally, final by default 24 h later without an answer;
                 refused on keys, money, accounts, visibility, publication, rules, arming and scheduled tasks
  brain decision pending [--all] [--json]     what waits on {owner}: the queue, items' props.open, spec questions
  brain decision answer ID CHOICE... [--other TEXT] [--dry-run]   {owner}'s choice (label, number or start of the
                 label); the question tool's capture of it is marked recorded (--captured leaves it); --dry-run prints
                 the DDR as it would be written and writes nothing (--batch too)
  brain decision answer --batch @FILE|-|JSON [--via ask-tool --by {owner}]   a morning session's answers in one call:
                 {"<DDR id or question>": "<label>" | ["<label>"...] | {"choices", "other", "notes"}}; exact labels
                 ("(Recommandé)" ignored, a multi_select's labels joined by ", ") or an option's number (2, not "2"),
                 the only way to name one of two that "(Recommandé)" alone tells apart; {owner}'s own text only as
                 {"other": "..."}; a BOM is fine; every key is checked before any DDR is written
  brain decision answer --captured [--session ID] [--no-merge] [--retries 3] [--dry-run]   the answers this
                 session's question tool captured (each tied to the DDR brain decision batch printed), recorded in a
                 worktree, one PR, merged with its retries; an answer whose DDR only the asking session's branch
                 holds (asked there, not merged yet) is committed and pushed on that branch, whose PR carries it,
                 both in one run (--dry-run says where each goes); its commits hold the DDRs answered alone, never a
                 file the refresh rewrote; refused with an engine other than engine.pin; an answer whose DDR the
                 default branch removed or renamed cannot be recorded: said once with the answer (exit 1), retired;
                 in an agent's session an answer relayed by a message is never recorded (apply it, then ack)
  brain decision defaulted [--all] [--apply] [--seen [ID...]] [--on-main] [--json]   the review list: the decisions
                 taken by default, the provisional ones, the reversed ones (reverse one: answer ID <option> --again);
                 --apply and --seen never write a main checkout on main unless --on-main
  brain decision batch [--project P | --all] [--size 4] [--zen [--minutes 5]] [--json]   the zen mode: the pending
                 decisions in batches for the question tool (AskUserQuestion: up to 4 questions, a header of 12
                 characters, 2 to 4 options, the recommended one first and marked "(Recommandé)"), the blocking ones
                 first and flagged, then by what they unblock; a brainstorm's numbered questions (Q1.., BRIQUE-1..)
                 together, else one item's or one spec's; --json: each batch's questions, the tool's input as is, and
                 its DDR ids; --zen: the morning digest, the batches that fit in --minutes (0: all), then the rest
  brain decision ack ID --applied WHERE...    read and applied (ADR, item, spec), then archived (--keep: not yet)
  brain decision apply [ID]... [--spec S] [--title T] [--date D] [--write] [--json]   the answered decisions applied
                 at zero token but the prose: the ADR's skeleton (Context from the questions, Decision from the answers;
                 Why and Revisit if left TODO for the session), decided_by edges from the items each DDR names, their
                 props.decided_<date>[_<code>], the answers table in each spec they name (the end of the section that
                 first mentions the first code), then each acknowledged and archived; the plan, then --write
  brain decision archive [ID]... | view [--all] [--write [--force]] | announce
                 a --blocking ask is also sent through the notification channels (brain notify; --no-notify: not)
  brain decision premise add NODE --rests-on ID [--kind K] [--holds V] [--since D]   a premise of any decision-bearing
                 node (an ADR, a DDR, a spec, a rule, an item, a milestone, a feature, a lesson...): what it assumes
                 (docs/premises.md); --revisit-when ID --when W [--then T]: what would reopen it (W: done, changed,
                 above:N, below:N, after:DATE, wave-closed, published, judgement); --affects ID --effect E [--via V]
                 from an ADR (E: invalidates, weakens, enables, confirms); --assume STATEMENT [--slug S] [--class
                 checkable|watchable|judgement] [--check v1:...] [--review-by D] rests it on an Assumption node
                 (asm-<project>-<slug>, made once, frozen); K: item, people, measure, outcome, dependency,
                 technology, decision, config, calendar, doctrine; written to edges/decisions.yaml, then brain check
  brain decision premise list [NODE] [--json] | rm NODE ID [--type T]   every premise (or a node's), or one removed
  brain decision premise list --propose [NODE] [--live] [--json]   the premises the prose names by id and the store
                 lacks, proposed at zero token, nothing written (the backfill; docs/premises.md): a revisit_when per
                 node, wave or config Setting an ADR's Revisit if names, a rests_on per node a reason prop names
                 (priority_reason, decided_*, a milestone's trigger); each with its state (open, met, known: closed
                 by the ADR's day, judgement), live or not, and its line; a met or known one has none: recorded,
                 the next sync files it at once as a revisit DDR (files_at_once); --live: with --propose only
  brain decision premise eval [NODE] [--write] [--offline] [--today D] [--json]   the checkable Assumptions' checks
                 (v1: node, config through its Setting node, measure, date, visibility) and the premise triggers,
                 evaluated at zero token; --write records the status changes (dated, props.history) and files each met
                 trigger once as a revisit DDR in the decision queue (brain sync does both; docs/premises.md)
  brain decision premises NODE [--json]   what NODE rests on, what would reopen it, what it affects, and the reverse:
                 what rests on it, is revisited when it changes, or is affected by it (v 1 keys)
  brain decision impact NODE|ADR|SETTING|DDR [--as V] [--depth N] [--json]   what a change of NODE would do to the
                 decisions in force, grouped by effect (invalidates, weakens, enables, confirms, review): the choices
                 resting on it, revisited with it, decided by or built from it, an ADR's recorded affects, then what
                 rests on those (--depth, default 2), across the registry's stores; --as V: if its value or status
                 becomes V (a held value compared); SETTING: its id or key (guards.x, permissions:allow); DDR: each
                 option's touches; a WorkItem's criticality from the last saved forecast (brain.decisionimpact)
  brain decision impact --diff [BASE|A..B] [--repo-dir D] [--json]   the same from a change: the entry adapters (code
                 to CodeRefs, settings files to Settings, docs, the ADRs appended, records/ddr, the store's nodes,
                 locks to Packages), as brain impact --diff's « decisions at stake »
"""
NO_PROJECT = {"announce"}   # its parsers that take no --project after them


def cmd_premise(args, root: Path) -> int:
    """``brain decision premise add|list|rm`` and ``brain decision premises NODE`` (brain.premises)."""
    from .. import crossstore, premises
    store = _store(args, root)
    try:
        if args.decision_cmd == "premises":
            doc = premises.of(store, args.node)
            _print_json(doc) if args.json else print("\n".join(premises.render(doc)))
            return 0
        if args.premise_cmd == "list":
            return _premise_list(args, root, store, premises)
        if args.premise_cmd == "eval":
            return _premise_eval(args, root, store)
        if args.premise_cmd == "rm":
            edge, f = premises.remove(store, args.node, args.target, args.type or "")
            print(f"removed {edge['from']} -{edge['type']}-> {edge['to']} from {f.name}; then brain check")
            return 0
        return _premise_add(args, root, store, premises, crossstore)
    except premises.PremiseError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"brain: {exc.filename or store}: {exc.strerror or exc}", file=sys.stderr)
        return 1


def _premise_list(args, root: Path, store: Path, premises) -> int:
    """``brain decision premise list``: the premises recorded, or (--propose, --live) the ones proposed."""
    if args.propose or args.live:
        return _premise_propose(args, root, store)
    doc = premises.listing(store, args.node or "")
    _print_json(doc) if args.json else print("\n".join(premises.render_list(doc)))
    return 0


def _premise_propose(args, root: Path, store: Path) -> int:
    """``brain decision premise list --propose``: the premises the prose names, proposed (brain.premisepropose);
    nothing written."""
    from .. import premisepropose
    if not args.propose:
        print("brain: --live filters the proposals: with --propose only", file=sys.stderr)
        return 1
    project = _project(args, root)
    logs = [p for p in (project.decision_logs or [project.decisions]) if p]
    doc = premisepropose.propose(store, logs, project.root, project.name, args.node or "",
                                 flag_project=getattr(args, "project", None) or "")
    if args.live:
        doc["proposals"] = [p for p in doc["proposals"] if p["live"]]
        doc["counts"] = premisepropose._counts(   # what was left out counts every source (docs/premises.md)
            doc["proposals"], {k: doc["counts"][k] for k in ("recorded", "decided", "no_node")})
    _print_json(doc) if args.json else print("\n".join(premisepropose.render(doc)))
    return 0


def _premise_eval(args, root: Path, store: Path) -> int:
    """``brain decision premise eval``: the checks and the triggers read now (brain.premiseeval); --write records and
    files what a sync would."""
    from .. import premiseeval
    if args.today and not premiseeval.is_day(args.today):
        print(f"brain: --today {args.today!r}: YYYY-MM-DD", file=sys.stderr)
        return 1
    project = _project(args, root).name
    doc = premiseeval.report(store, root, project, args.today or "", offline=args.offline, node=args.node or "")
    try:
        wrote = premiseeval.write(store, root, project, doc) if args.write else None
    except (graph.GraphError, decisions.QueueError) as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    if wrote and wrote["filed"]:   # the records' graph and the queue view follow, as brain sync writes them
        if "DDR" in (graph.load_schema(store).get("node_types") or []):
            records.write_graph(root, store)
        here = _project(args, root)
        decisions.write_view(root, here.shares_root_with or here.name)   # no line: --json prints one document
    _print_json(doc) if args.json else print("\n".join(premiseeval.render(doc, wrote)))
    return 0


def _premise_add(args, root: Path, store: Path, premises, crossstore) -> int:
    targets = [(t, v) for t, v in ((premises.REST, args.rests_on), (premises.REVISIT, args.revisit_when),
                                   (premises.AFFECTS, args.affects), ("assume", args.assume)) if v]
    if len(targets) != 1:
        raise premises.PremiseError("premise add takes one of --rests-on, --revisit-when, --affects, --assume")
    etype, target = targets[0]
    given = {k: getattr(args, k) for k in ("kind", "holds", "since", "when", "then", "effect", "via")
             if getattr(args, k) not in (None, "")}
    own = [f"--{k.replace('_', '-')}" for k in ("slug", "cls", "check", "review_by", "status") if getattr(args, k)]
    if own and etype != "assume":
        raise premises.PremiseError(f"{', '.join(own).replace('--cls', '--class')}: an Assumption's, with --assume")
    foreign = crossstore.registry_ids(root, store)
    props = dict(given)
    if etype == "assume":
        project = _project(args, root).name
        premises.ready(store, assumption=True)
        if args.node not in graph.node_index(store) and args.node not in foreign:   # before the Assumption is made
            raise premises.PremiseError(f"{args.node}: unknown node")
        props.pop("kind", None)   # the Assumption's own kind
        premises._strict_props(premises.REST, props)   # the edge's props, checked before the Assumption is made
        node, made = premises.assume(store, project, _text(target), slug=args.slug or "",
                                     cls=args.cls or "judgement", kind=args.kind or "", check=args.check or "",
                                     review_by=args.review_by or "", status=args.status or "unknown",
                                     today=args.date or "")
        etype, target = premises.REST, node["id"]
        print(f"{'made' if made else 'reused'} {node['id']} ({premises.NODES_FILE})")
    edge = premises.add(store, args.node, etype, target, props, today=args.date or "", foreign=foreign)
    print(f"premise {edge['from']} -{edge['type']}-> {edge['to']} written to {premises.FILE}; then brain check")
    return 0


def cmd_impact(args, root: Path) -> int:
    """``brain decision impact NODE | --diff`` (brain.decisionimpact)."""
    from .. import decisionimpact as di
    from .. import projects
    from ..inventory import AuditError
    try:
        if args.diff is not None:
            if args.node or args.as_value is not None:
                raise di.ImpactError("decision impact takes NODE [--as V] or --diff, not both")
            doc = di.diff_doc(args, root)
        elif not args.node:
            raise di.ImpactError("decision impact takes a node, an ADR, a setting, a DDR, or --diff")
        else:
            doc = di.node_doc(_store(args, root), root, _project(args, root).name, args.node, args.as_value,
                              args.stake_depth)
    except (di.ImpactError, AuditError, projects.RepoError) as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    _print_json(doc) if args.json else print("\n".join(di.render(doc)))
    return 0


def _touches(values, options: list[str]) -> dict[int, list[str]]:
    """``--touches N=ID[,ID]`` (N: an option's number, 1-based, or its label) as {option index: ids}."""
    labels = [decisions.parse_option(o)["label"] for o in options or []]
    out: dict[int, list[str]] = {}
    for raw in values or []:
        which, eq, ids = str(raw).partition("=")
        which = which.strip()
        idx = int(which) - 1 if which.isdigit() else labels.index(which) if which in labels else -1
        found = [i.strip() for i in ids.split(",") if i.strip()]
        if not eq or not found or not 0 <= idx < len(labels):
            raise decisions.QueueError(f"--touches {raw!r}: N=ID[,ID...], N an option's number (1-{len(labels)}) or "
                                       "label")
        out.setdefault(idx, [])
        out[idx] += [i for i in found if i not in out[idx]]
    return out


def _ask_touches(args, root: Path) -> dict[int, list[str]]:
    """The options' touches, every id checked in the store (or another store of the registry) before asking."""
    if not args.touches:
        return {}
    from .. import crossstore
    touches = _touches(args.touches, args.option)
    store = _store(args, root)
    known = set(graph.node_index(store)) | set(crossstore.registry_ids(root, store))
    unknown = sorted({t for ids in touches.values() for t in ids} - known)
    if unknown:
        raise decisions.QueueError(f"--touches: unknown node(s): {', '.join(unknown)} (an id the store holds; a "
                                   "setting's id cfg:<project>:<file>:<key>)")
    return touches


def _touch_lines(args, root: Path, ddr: dict) -> list[str]:
    """What each option touches, by effect (brain decision impact DDR), printed after the ask."""
    from .. import decisionimpact as di
    if not any(o.get("touches") for o in ddr.get("options") or []):
        return []
    store = _store(args, root)
    g, why = di.load(store, root)
    if g is None:
        return [f"brain: warning: touches not walked: {why}"]
    out = []
    for o in di.touches_of(ddr):
        if o["touches"]:
            rows = di.stake(g, store, root, _project(args, root).name,
                            [di.Changed(t, "asked", source="option") for t in o["touches"]], di.DEPTH, [])
            c = di.counts(rows)
            out.append(f"  option {o['label']!r} touches {', '.join(o['touches'])}: "
                       + (", ".join(f"{n} {e}" for e, n in c.items() if n) or "no decision at stake"))
    return ["what each option touches (brain decision impact " + ddr["id"] + "):", *out]


def cmd_decision(args, root: Path) -> int:
    sub = args.decision_cmd
    if sub in ("premise", "premises"):
        return cmd_premise(args, root)
    if sub == "impact":
        return cmd_impact(args, root)
    try:
        if sub == "pending":
            return cmd_pending(args, root)
        if sub == "batch":
            return cmd_batch(args, root)
        if sub == "apply":
            return cmd_apply(args, root)
        if sub == "view":
            if args.all:
                if args.write:
                    raise SystemExit("brain: decision view --write takes one project (brain refresh --all writes "
                                     "every project's views)")
                for p in _scope(args, root):
                    if p.shares_root_with:   # the root's queue is its owner's, printed once
                        continue
                    print(decisions.view(p.root, p.name) if p.root.is_dir() else f"# {p.name}: {p.root} not found\n",
                          end="")
                return 0
            here = _project(args, root)
            name = here.shares_root_with or here.name
            if args.write:
                if skew.refuse_view(root, "decision view --write", args.force, f"the committed {decisions.VIEW}"):
                    return 1
                _queue_changed(root, args)
            else:
                print(decisions.view(root, name), end="")
            return 0
        now = args.at or _now()
        if sub == "ask":
            touches = _ask_touches(args, root)
            ddr, out = decisions.ask(
                root, title=args.title, question=_text(args.question), options=args.option, why=_text(args.why),
                at=now, context=_text(args.context), blocks=args.blocks or "", multi=args.multi,
                blocking=args.blocking, due=args.due or "", recommend=args.recommend or "", items=args.item,
                specs=args.spec, adrs=args.adr, project=_project(args, root).name, session=args.session or "",
                slug=args.slug or "", dry_run=args.dry_run, low_stakes=args.low_stakes, rules=args.rule,
                notes=args.note, touches=touches,
                scope=queue.id_scope(_project(args, root), root, projects.load(root)))
            if out is None:
                print(records._dump_yaml(ddr), end="")
                if args.blocking and not args.no_notify:
                    print("\n".join(notify.decision(_notify_project(args, root), ddr, dry_run=True)))
                return 0
            print(f"asked {ddr['id']} ({out.relative_to(root).as_posix()}); {config.name_of()} answers: "
                  f"brain decision answer {ddr['id']} <option>")
            try:
                touched = _touch_lines(args, root, ddr)
            except Exception as exc:  # noqa: BLE001 - the DDR is asked: its options' impact is a bonus
                touched = [f"brain: warning: touches not walked: {type(exc).__name__}: {exc}"]
            if touched:
                print("\n".join(touched))
            if ddr.get("default"):
                print(f"low-stakes: apply {ddr['default']['option']!r} now, provisionally; it is final by default at "
                      f"{ddr['default']['after']} unless {config.name_of()} answers (brain decision defaulted)")
            if args.blocking and not args.no_notify:
                print("\n".join(notify.decision(_notify_project(args, root), ddr)))
        elif sub == "answer" and not args.dry_run and nightmark.refusal("brain decision answer"):
            raise decisions.QueueError(nightmark.refusal("brain decision answer"))
        elif sub == "answer" and args.captured:
            return cmd_answer_captured(args, root)
        elif sub == "defaulted":
            return cmd_defaulted(args, root)
        elif sub == "answer" and args.batch:
            if args.id or args.choice or args.other or args.notes:
                raise decisions.QueueError("--batch takes the answers from its JSON: no ID, CHOICE, --other or "
                                           "--notes")
            done = batch.answer_batch(root, _answers(args.batch), by=args.by, via=args.via, at=now,
                                      again=args.again, check=answers.refusal, dry_run=args.dry_run)
            print(("dry run: would answer" if args.dry_run else "answered")
                  + f" {len(done['answered'])} decision(s) via {args.via} by {args.by}:")
            print("\n".join(f"  {d['id']}: {decisions._answer_text(d)}" for d in done["answered"]))
            if done["skipped"]:
                print(f"left pending (no answer): {', '.join(done['skipped'])}")
            if args.dry_run:
                print("nothing written")
                return 0
            _settle(args, root, done["answered"])
            print("the model in charge applies each answer, then brain decision ack ID --applied <where>")
        elif sub == "answer":
            if not args.id:
                raise decisions.QueueError("answer takes a DDR id and a choice, or --batch with the answers")
            ddr = decisions.answer(root, args.id, args.choice, other=_text(args.other), notes=_text(args.notes),
                                   by=args.by, via=args.via, at=now, again=args.again, check=answers.refusal,
                                   dry_run=args.dry_run)
            if args.dry_run:
                print(records._dump_yaml(ddr), end="")
                print(f"dry run: would answer {ddr['id']}: {decisions._answer_text(ddr)}; nothing written")
                return 0
            _settle(args, root, [ddr])
            print(f"answered {ddr['id']}: {decisions._answer_text(ddr)}; the model in charge applies it, then "
                  f"brain decision ack {ddr['id']} --applied <where>")
        elif sub == "ack":
            ddr, unknown = decisions.ack(root, args.id, args.applied, session=args.session or "", at=now,
                                         archive=not args.keep, store=_store(args, root))
            print(f"{ddr['status']} {ddr['id']} (applied in {', '.join(args.applied)})")
            if unknown:
                print(f"brain: warning: not in the graph yet: {', '.join(unknown)} (brain sync after the ADR?)")
        else:
            done = decisions.archive(root, args.ids, session=args.session or "", at=now)
            print(f"archived {len(done)}: {', '.join(done) or 'none'}")
    except (decisions.QueueError, batch.BatchError) as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    _queue_changed(root, args)
    return 0


def cmd_apply(args, root: Path) -> int:
    """``brain decision apply``: the answered DDRs applied, but their Why and Revisit if (brain.answerapply)."""
    here = _project(args, root)
    mine = (here.shares_root_with or here.name) if here.registered else ""   # the root's records: its owner's
    store = _store(args, root)
    try:
        p = answerapply.plan(root, store, here.decisions, answerapply.select(root, args.ids, args.spec or "", mine),
                             title=_text(args.title) or "", day=args.date)
    except (answerapply.ApplyError, decisions.QueueError) as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    if args.json and not args.write:
        print(json.dumps(p.as_dict(), indent=2, ensure_ascii=False, default=str))
        return 0
    if not args.write or p.problems:
        print("\n".join(answerapply.render(p)))
        return 2 if args.write else 0
    try:
        done = answerapply.write(root, store, here.decisions, p, at=args.at or _now(), session=args.session or "",
                                 day=args.date)
    except (answerapply.ApplyError, decisions.QueueError, notes.NotesError, graph.GraphError) as exc:
        print(f"brain: {exc} (what was written before it stays)", file=sys.stderr)
        return 1
    print("\n".join(answerapply.render(p, done)))
    _queue_changed(root, args)
    return 0


def _answers(value: str) -> str:
    """--batch: @FILE or a file path (UTF-8 with or without a BOM, or UTF-16), '-' (stdin), else the JSON itself."""
    if value.startswith("@"):
        if not Path(value[1:]).is_file():
            raise batch.BatchError(f"{value[1:]}: no such file")
        return batch.decode(Path(value[1:]).read_bytes())
    if value != "-" and not value.lstrip("\ufeff").lstrip().startswith(("{", "[")) and Path(value).is_file():
        return batch.decode(Path(value).read_bytes())
    if value == "-":
        return batch.decode(sys.stdin.buffer.read()) if hasattr(sys.stdin, "buffer") else sys.stdin.read()
    return value


def _settle(args, root: Path, ddrs: list[dict]) -> None:
    """The captures of the DDRs just answered by hand (ID CHOICE, --batch) marked in the recorded ledger, so that
    --captured never proposes them again (brain.answers.settle); a ledger that cannot be written warns, the answers
    stay."""
    try:
        rows = answers.settle(_project(args, root).name, ddrs)
    except OSError as exc:
        print(f"brain: warning: the captures of these answers were not marked recorded: {exc}", file=sys.stderr)
        return
    same = [r["ddr"] for r in rows if not r.get("retired")]
    if same:
        print(f"the question tool's capture marked recorded: {', '.join(same)}")
    for r in rows:
        if r.get("retired"):
            print(f"the question tool's capture of {r['ddr']} retired: {r['retired']}")


def _capture_line(c: dict) -> str:
    """A captured answer as --captured lists it, the refused ones marked (never recorded, --again included)."""
    why = answers.refused(c)
    return (f"  {c['ddr']} ({c.get('header')}): {c['answer']}" + (f" — notes: {c['notes']}" if c.get("notes") else "")
            + (f" — refused: {why}" if why else ""))


def _left_lines(out: dict) -> list[str]:
    """What --captured did not write, each kind apart (the retired ones are never recorded, --again included; only
    the ones no longer pending are --again's), then the merge's log."""
    lines = [f"retired, never recorded: {'; '.join(out['refused'])}"] if out["refused"] else []
    if out["skipped"]:
        lines.append(f"not pending, left: {', '.join(out['skipped'])} (--again replaces an answer)")
    if out["missing"]:
        lines.append(f"not on the default branch yet, left captured: {', '.join(out['missing'])} (record them from "
                     "the checkout of the branch that asked them, or once it is merged)")
    return lines + [f"  {line}" for line in out["log"]]


def _recorded_lines(out: dict, project) -> list[str]:
    """Where --captured recorded the batch: the PR from the default branch, the asking branch, or both."""
    lines, here = [], out["in_branch"]
    if out["in_pr"]:
        lines.append(f"recorded {len(out['in_pr'])} answer(s) on {out['branch']}: {out['pr']}")
    if here:
        lines.append(f"recorded {len(here['recorded'])} answer(s) on {here['branch']}, the branch that asked them "
                     f"(its own PR carries them): {', '.join(here['recorded'])}")
    lines += _left_lines(out)
    if here and here["pushed"]:   # its DDRs are on that branch only: they reach main with it
        lines.append(f"once {here['branch']} is merged and {project.root} pulled, the hooks announce its answers")
    if out["in_pr"] and not out["merged"]:
        lines.append(f"not merged yet: {out['pr']} (worktree {out['worktree']})")
    elif out["in_pr"]:   # the hooks read the main checkout's queue: the other sessions see the answers once pulled
        lines.append(f"merged: once {project.root} is pulled, the hooks announce the answers to every session of the "
                     "project")
    return lines


def cmd_answer_captured(args, root: Path) -> int:
    """``brain decision answer --captured``: this session's captured answers, recorded in one PR (brain.answers)."""
    if args.id or args.choice or args.other or args.notes or args.batch:
        raise decisions.QueueError("--captured takes the answers from the capture: no ID, CHOICE, --other, --notes "
                                   "or --batch")
    session = args.session or answers.session_id()
    if answers.agent_session() and not session:
        raise decisions.QueueError("--captured in an agent's session needs its id (CLAUDE_CODE_SESSION_ID)")
    if answers.agent_session() and args.session and args.session != answers.session_id():
        raise decisions.QueueError("an agent's session records only its own captured answers (one writer per batch)")
    project = _project(args, root)
    caps = answers.unrecorded(session, project.name)
    if not caps:
        print(f"no captured answer to record for {project.name}" + (f" (session {session})" if session else ""))
        return 0
    for c in caps:
        print(_capture_line(c))
    if args.dry_run:
        print("\n".join([f"dry run: {len(caps)} answer(s), nothing written; each would go:"]
                        + [f"  {c['ddr']}: {where}" for c, where in answers.plan(project, caps)]))
        return 0
    try:
        out = answers.record_captured(project, caps, owner=args.by, session=session, merge=not args.no_merge,
                                      retries=args.retries, again=args.again)
    except answers.AnswersError as exc:
        print(f"brain: {exc}", file=sys.stderr)
        return 1
    return _report_captured(out, project)


def _report_captured(out: dict, project) -> int:
    """What --captured recorded and left, then what failed once something was recorded (the asking branch's part,
    its push): printed, exit 1."""
    print("\n".join(_recorded_lines(out, project)
                    + ["the sessions that own each decision apply it, then brain decision ack ID --applied <where>"]))
    for err in out["errors"]:
        print(f"brain: {err}", file=sys.stderr)
    return 1 if out["errors"] else 0


def _own_records(projs: list) -> list:
    """The projects that hold their root's records (a DDR folder, and the root is theirs: a project that shares it
    leaves them to its owner)."""
    return [p for p in projs if (p.root / records.RECORDS_DIR / "ddr").is_dir() and not p.shares_root_with]


def cmd_defaulted(args, root: Path) -> int:
    """``brain decision defaulted``: the review list of the decisions taken by default (brain.defaults)."""
    now = args.at or _now()
    scope = _own_records(_scope(args, root))
    if args.seen is not None and answers.agent_session():
        raise decisions.QueueError(f"--seen is {config.name_of()}'s own note that they read the defaults: from their "
                                   "terminal or the cockpit, not an agent's session")
    if args.apply or args.seen is not None:
        _defaulted_writes(args, [p for p in scope if _writable(args, p)], now)
    out = [{"project": p.name, **defaults.review(p.root, now)} for p in scope]
    if args.json:
        print(json.dumps(out if args.all else (out[0] if out else {}), ensure_ascii=False, indent=1))
        return 0
    for d in out:
        print("\n".join(defaults.render(d["project"], d)))
    return 0


def _writable(args, p) -> bool:
    """--apply and --seen write a project's records and queue view: never a main checkout on main or master unless
    --on-main (brain refresh's rule; a later pull there would abort over the records changed in place)."""
    branch = "" if args.on_main else _on_main(p.root)
    if branch:
        print(f"{p.name}: main checkout on {branch}: not written (run it from a worktree, or --on-main)")
    return not branch


def _defaulted_writes(args, scope: list, now: str) -> None:
    """--apply, then --seen, in each project of ``scope``; every --seen id is found and checked in every project
    before any is marked; the queue views are rewritten even when a check refuses (the defaults taken stay)."""
    try:
        for p in scope if args.apply else []:
            for ddr_id in defaults.finalize(p.root, now):
                print(f"{p.name}: {ddr_id} taken by default")
        if args.seen is not None:
            for p, ids in _seen_plan(args, scope):
                done = defaults.seen(p.root, ids, at=now, session=args.session or "", exact=args.all)
                print(f"{p.name}: reviewed {len(done)}: {', '.join(done) or 'none'}")
    finally:
        for p in scope:
            decisions.write_view(p.root, p.name)


def _holds(root: Path, ddr_id: str) -> bool:
    try:
        decisions.find(root, ddr_id, exact=True)
    except decisions.QueueError:
        return False
    return True


def _seen_plan(args, scope: list) -> list[tuple]:
    """(project, the ids --seen names there): with no id, every project (each default not reviewed yet); with --all,
    each id in the one project that holds a DDR of that exact id (a DDR id is its project's own: the part of an id
    one project takes would name another DDR in each). Every id is found and checked before any is marked (what
--apply took before stays taken)."""
    if not args.seen or not args.all:
        plan = [(p, list(args.seen or [])) for p in scope]
    else:
        where: dict[str, tuple] = {}
        for ddr_id in args.seen:
            hits = [p for p in scope if _holds(p.root, ddr_id)]
            if len(hits) != 1:
                raise decisions.QueueError(f"{ddr_id}: " + (
                    f"in several projects ({', '.join(p.name for p in hits)}): --project P --seen ID" if hits else
                    "no project written here holds a DDR of that id (--all takes full ids; a main checkout is not "
                    "written without --on-main)") + ": nothing marked")
            where.setdefault(hits[0].name, (hits[0], []))[1].append(ddr_id)
        plan = list(where.values())
    for p, ids in plan:
        if ids:
            defaults.seen_targets(p.root, ids, exact=args.all)
    return plan


def cmd_batch(args, root: Path) -> int:
    """``brain decision batch``: the zen mode, for this project or every registered one."""
    scope = [p for p in _scope(args, root) if p.root.is_dir()]
    data = [batch.build(p, size=args.size, named=args.all) for p in scope]
    for p, d in zip(scope, data):   # the capture hook ties each answer to its DDR by these (brain.answers)
        try:
            answers.remember(p.name, p.root, d["batches"])
        except OSError as exc:
            print(f"brain: warning: the asked questions were not written to the ledger: {exc}", file=sys.stderr)
    if args.json:
        print(json.dumps(data if args.all else data[0], ensure_ascii=False, indent=1))
        return 0
    shown = [d for d in data if not args.all or d["batches"] or sum(d["rest"].values())]
    for i, d in enumerate(shown):
        print(("\n" if i else "") + "\n".join(batch.zen(d, args.minutes) if args.zen else batch.render(d)))
    if args.all:
        print(f"all: {sum(d['decisions'] for d in data)} decision(s) in {sum(len(d['batches']) for d in data)} "
              f"batch(es) across {sum(1 for d in data if d['batches'])} of {len(data)} project(s)")
    return 0


def cmd_pending(args, root: Path) -> int:
    kinds = tuple(args.kind) if args.kind else decisions.KINDS
    data = [decisions.pending(p, kinds, with_graph=not args.no_graph) for p in _scope(args, root)]
    if args.json:
        print(json.dumps(data if args.all else data[0], ensure_ascii=False, indent=1))
        return 0
    for d in data:
        print("\n".join(decisions.render_pending(d)))
    if len(data) > 1:
        print(f"all: {sum(d['waiting_on_owner'] for d in data)} waiting on {config.name_of()} in "
              f"{sum(1 for d in data if d['waiting_on_owner'])} of {len(data)} project(s), "
              f"{sum(len(d['answered']) for d in data)} answer(s) to integrate")
    return 0


def register(sub, ctx) -> None:
    who = ctx.who
    by_ = ctx.by
    de = sub.add_parser("decision", help=f"{who}'s decision queue (records/ddr): ask, pending, answer, ack").\
        add_subparsers(dest="decision_cmd", required=True)
    da = de.add_parser("ask", help=f"put a decision to {who}: 2 to 4 options, the recommended one first, its reason")
    da.add_argument("--title", required=True, help="short header (100 characters at most)")
    da.add_argument("--question", required=True)
    da.add_argument("--option", action="append", required=True,
                    help="'label: consequences' ('label:: consequences' when the label has ': '), recommended first")
    da.add_argument("--why", required=True, help="the reason of the recommendation")
    da.add_argument("--recommend", help="the recommended label (checked: it must be the first option)")
    da.add_argument("--context", help="two lines of context")
    da.add_argument("--blocks", help="what waits on the answer")
    da.add_argument("--multi", action="store_true", help="several options can be chosen")
    da.add_argument("--blocking", action="store_true")
    da.add_argument("--due", help="YYYY-MM-DD")
    da.add_argument("--item", action="append", help="WorkItem or Milestone the answer goes to (repeatable)")
    da.add_argument("--spec", action="append", help="spec node or section (repeatable)")
    da.add_argument("--adr", action="append", help="related ADR id (repeatable)")
    da.add_argument("--rule", action="append", help="the owner's rule it is about (a rules file and section, "
                                                    "repeatable): its notification is a pointer only")
    da.add_argument("--note", action="append", help="the owner's note it is about (repeatable): its notification "
                                                    "is a pointer only")
    da.add_argument("--slug", help="id slug (default: from the title)")
    da.add_argument("--touches", action="append", metavar="N=ID[,ID]",
                    help="what option N (its number, 1-based, or its label) would touch: node ids, settings "
                         "(cfg:...) included; each option's impact is printed, and brain decision impact DDR shows it "
                         "(repeatable)")
    da.add_argument("--session", help="the asking session's id")
    da.add_argument("--at", help="time asked (default: now)")
    da.add_argument("--dry-run", action="store_true")
    da.add_argument("--no-notify", action="store_true", help="a --blocking question is not sent through the "
                                                             "notification channels (brain notify)")
    da.add_argument("--low-stakes", action="store_true",
                    help="applied at once, provisionally; final by default 24 h later without an answer (brain "
                         "decision defaulted); refused on keys, money, accounts, visibility, publication, rules, "
                         "arming and scheduled tasks")
    dp = de.add_parser("pending", help=f"what waits on {who}: the queue's DDRs, items' props.open, unanswered spec "
                                       f"questions, items blocked on {who}, specs still proposed")
    dp.add_argument("--all", action="store_true", help="every registered project, then the total")
    dp.add_argument("--kind", action="append", choices=list(decisions.KINDS))
    dp.add_argument("--no-graph", action="store_true", help="the DDRs only (no research_graph pending)")
    dp.add_argument("--json", action="store_true")
    dw = de.add_parser("answer", help=f"record {who}'s answer, or a batch of answers (--batch)")
    dw.add_argument("id", nargs="?", help="a DDR id, or a part of it only one DDR has")
    dw.add_argument("choice", nargs="*", help="option label, number (1-based) or start of the label; several when "
                                              "multi_select")
    dw.add_argument("--other", help=f"{who}'s own answer, free text")
    dw.add_argument("--notes")
    dw.add_argument("--by", default=by_)
    dw.add_argument("--via", default="cli", choices=["ask-tool", "cli", "spec", "chat", "tui"])
    dw.add_argument("--again", action="store_true", help="replace an earlier answer")
    dw.add_argument("--batch", metavar="@FILE|-|JSON",
                    help="a session's answers, {id or question: label, labels or {choices, other, notes}}: @FILE, a "
                         "file path, - (stdin) or the JSON itself (brain decision batch prints the questions); "
                         "exact labels or an option's number (2, not \"2\"), free text only as {\"other\": ...}; a "
                         "BOM is fine")
    dw.add_argument("--at")
    # the answers' lane (wi-brain-answers-lane): the capture of the question tool, recorded in one PR
    dw.add_argument("--captured", action="store_true",
                    help="record the answers this session's question tool captured, in a worktree and one PR, "
                         "merged with its retries; its commits hold the DDRs answered alone; refused with an engine "
                         "other than engine.pin")
    dw.add_argument("--session", help="--captured: the asking session (default: this one, CLAUDE_CODE_SESSION_ID; "
                                      "in the owner's terminal, every session's)")
    dw.add_argument("--no-merge", action="store_true", help="--captured: open the PR, do not merge it")
    dw.add_argument("--retries", type=_whole, default=answers.RETRIES,
                    help=f"--captured: merge attempts after the first (default {answers.RETRIES})")
    dw.add_argument("--dry-run", action="store_true", help="print what would be recorded, write nothing (ID CHOICE: "
                                                           "the DDR; --batch: each answer; --captured: where each "
                                                           "goes)")
    # decisions by default (wi-brain-decision-default): the review list
    dd = de.add_parser("defaulted", help=f"the review list: the decisions taken by default, for {who} to take note")
    dd.add_argument("--all", action="store_true", help="every registered project")
    dd.add_argument("--apply", action="store_true", help="record the defaults due now (brain refresh does it too)")
    dd.add_argument("--seen", nargs="*", metavar="ID", help=f"{who} reviewed them (every one listed when no id; "
                                                            "with --all, full ids, each in the project that holds it)")
    dd.add_argument("--on-main", action="store_true", help="--apply and --seen write a main checkout on main or "
                                                           "master too (as brain refresh --on-main)")
    dd.add_argument("--session")
    dd.add_argument("--at")
    dd.add_argument("--json", action="store_true")
    db = de.add_parser("batch", help="zen mode: the pending decisions in batches for the question tool, the blocking "
                                     "ones first, then by what they unblock, grouped by brainstorm, item or spec")
    db.add_argument("--all", action="store_true", help="every registered project")
    db.add_argument("--size", type=int, default=batch.SIZE, help=f"questions per batch, 1 to {batch.SIZE} "
                                                                  f"(default {batch.SIZE})")
    db.add_argument("--zen", action="store_true", help="the morning digest: this session's batches in full, then "
                                                       "the rest in a line each")
    db.add_argument("--minutes", type=_whole, default=batch.MINUTES,
                    help=f"--zen: the session's length (default {batch.MINUTES}; 0: every batch)")
    db.add_argument("--json", action="store_true", help="each batch's questions (the question tool's input as is), "
                                                        "ids and entries")
    dk = de.add_parser("ack", help="the model in charge read and applied the answer: integrated, then archived")
    dk.add_argument("id")
    dk.add_argument("--applied", action="append", required=True,
                    help="where it went: an ADR id, an item id, a spec section (repeatable)")
    dk.add_argument("--keep", action="store_true", help="leave it integrated, not archived yet")
    dk.add_argument("--session", help="the acknowledging session's id")
    dk.add_argument("--at")
    dy = de.add_parser("apply", help="the answered decisions applied at zero token but the prose: the ADR's "
                                     "skeleton, the items' edges and props, the spec's answers table, the acks")
    dy.add_argument("ids", nargs="*", help="the DDRs (default: every answered one of the project)")
    dy.add_argument("--spec", help="only the DDRs that name this spec")
    dy.add_argument("--title", help="the ADR's title (default: <who>'s answers of <day> to <CODE-1> to <CODE-n>)")
    dy.add_argument("--date", help="the ADR's date, YYYY-MM-DD (default: today)")
    dy.add_argument("--session", help="the applying session's id (the acks')")
    dy.add_argument("--at")
    dy.add_argument("--write", action="store_true", help="apply the plan")
    dy.add_argument("--json", action="store_true", help="the plan as JSON (no --write)")
    dr = de.add_parser("archive", help="archive integrated decisions (all of them when no id is given)")
    dr.add_argument("ids", nargs="*")
    dr.add_argument("--session")
    dr.add_argument("--at")
    dv = de.add_parser("view", help="the generated board notes/decision_queue.md (printed, or --write)")
    dv.add_argument("--write", action="store_true")
    dv.add_argument("--force", action="store_true", help="--write even when the running engine is not config.json "
                                                         "engine.pin (refused under views.strict)")
    dv.add_argument("--all", action="store_true", help="every registered project's board, printed")
    dn = de.add_parser("announce", help="SessionStart hook: answers not integrated yet (hook JSON on stdin)")
    dn.add_argument("event", nargs="?", default="SessionStart")
    _register_premises(de)
    _register_impact(de)


def _register_impact(de) -> None:
    """``brain decision impact NODE | --diff`` (brain.decisionimpact)."""
    di = de.add_parser("impact", help="what a change of a node, an ADR, a setting, a DDR's options or a diff does to "
                                      "the decisions in force, grouped by effect")
    di.add_argument("node", nargs="?", help="a node id, an ADR, a setting (its cfg: id or its key: guards.x, "
                                            "permissions:allow) or a DDR (each option's touches)")
    di.add_argument("--as", dest="as_value", metavar="V", help="if its value or status becomes V (JSON or text): a "
                                                               "premise's holds compared")
    di.add_argument("--diff", nargs="?", const="", default=None, metavar="BASE|A..B",
                    help="from a change: merge-base(HEAD, the default branch, or BASE) to the working tree, or A..B")
    di.add_argument("--repo-dir", metavar="D", help="--diff: the repo changed (default: the current folder)")
    di.add_argument("--backend", choices=("gitnexus", "cbm"), help="--diff: the code index asked (as brain impact)")
    di.add_argument("--depth", dest="stake_depth", type=_whole, default=2, metavar="N",
                    help="levels of the walk: 1 the choices on the node, 2 (default) also what rests on those")
    di.add_argument("--json", action="store_true", help="stable keys (v 1): v, entry, changed, at_stake, counts, "
                                                        "notes, options (a DDR)")
    di.set_defaults(depth=None)


def _register_premises(de) -> None:
    """``brain decision premise add|list|rm`` and ``brain decision premises`` (brain.premises)."""
    pm = de.add_parser("premise", help="the premises of a decision-bearing node: what it rests on, what would reopen "
                                       "it, what an ADR affects (edges/decisions.yaml)").\
        add_subparsers(dest="premise_cmd", required=True)
    pa = pm.add_parser("add", help="add one premise to NODE: --rests-on, --revisit-when, --affects or --assume")
    pa.add_argument("node", help="the decision-bearing node: an ADR, DDR, spec, rule, item, milestone, feature...")
    pa.add_argument("--rests-on", metavar="ID", help="what the choice assumes: any node")
    pa.add_argument("--revisit-when", metavar="ID", help="what would reopen it: any node (with --when)")
    pa.add_argument("--affects", metavar="ID", help="what the ADR NODE does to a node (with --effect)")
    pa.add_argument("--assume", metavar="STATEMENT", help="rest it on an Assumption: the premise in a sentence "
                                                          "(@FILE, -); made once as asm-<project>-<slug>, reused after")
    pa.add_argument("--kind", help="item, people, measure, outcome, dependency, technology, decision, config, "
                                   "calendar, doctrine")
    pa.add_argument("--holds", help="--rests-on, --assume: the value or state assumed")
    pa.add_argument("--since", help="--rests-on, --assume: YYYY-MM-DD, since when it is assumed")
    pa.add_argument("--when", help="--revisit-when: done, changed, above:N, below:N, after:DATE, wave-closed, "
                                   "published, judgement")
    pa.add_argument("--then", help="--revisit-when: the option to reconsider")
    pa.add_argument("--effect", help="--affects: invalidates, weakens, enables, confirms")
    pa.add_argument("--via", help="--affects: through what (a node id or a few words)")
    pa.add_argument("--slug", help="--assume: the Assumption's slug (default: from the statement)")
    pa.add_argument("--class", dest="cls", help="--assume: checkable, watchable, judgement (default judgement)")
    pa.add_argument("--check", help="--assume: what tells it holds, v1:node ID in S,S | v1:config KEY == V | "
                                    "v1:measure NAME < N | v1:date < YYYY-MM-DD | v1:visibility REPO == private")
    pa.add_argument("--review-by", help="--assume: YYYY-MM-DD, a judgement's dated review")
    pa.add_argument("--status", help="--assume: unknown (default), holds, weakened, broken")
    pa.add_argument("--date", help="YYYY-MM-DD: the day of the edge's note (default: today)")
    pl = pm.add_parser("list", help="every premise of the store, or those of NODE (either end)")
    pl.add_argument("node", nargs="?")
    pl.add_argument("--json", action="store_true", help="stable keys (v 1): v, node, premises, counts (--propose: "
                                                        "v, node, proposals, counts)")
    pl.add_argument("--propose", action="store_true",
                    help="the premises the prose names by id and the store lacks, proposed, nothing written: a "
                         "revisit_when per node an ADR's Revisit if names, a rests_on per node a reason prop names "
                         "(priority_reason, decided_*, a milestone's trigger); each with its state, its source and "
                         "the brain decision premise add line that records it (none for a met or known one: the "
                         "next sync would file it at once as a revisit DDR)")
    pl.add_argument("--live", action="store_true", help="with --propose only (refused without): the proposals from a "
                                                        "live source (an ADR that still decides a node not closed, a "
                                                        "node not closed)")
    pe = pm.add_parser("eval", help="the checkable Assumptions and the premise triggers evaluated now, at zero token "
                                    "(a plan; --write records the statuses and files the met triggers as revisit DDRs)")
    pe.add_argument("node", nargs="?", help="only the premises of NODE (an Assumption: its check too)")
    pe.add_argument("--write", action="store_true", help="record the status changes and file the met triggers")
    pe.add_argument("--offline", action="store_true", help="no gh call: a visibility check reads unknown")
    pe.add_argument("--today", help="YYYY-MM-DD: the day the checks are read on (default: today)")
    pe.add_argument("--json", action="store_true", help="stable keys (v 1): v, today, store, assumptions, triggers, "
                                                        "judgement, watchable, counts")
    pr = pm.add_parser("rm", help="remove the premise NODE -> ID (an Assumption node is kept)")
    pr.add_argument("node")
    pr.add_argument("target")
    pr.add_argument("--type", choices=["rests_on", "revisit_when", "affects"], help="when the pair has several")
    ps = de.add_parser("premises", help="what NODE rests on, what would reopen it, what it affects, and the reverse")
    ps.add_argument("node")
    ps.add_argument("--json", action="store_true", help="stable keys (v 1): v, node, rests_on, revisit_when, "
                                                        "affects, rested_on_by, revisited_by, affected_by")


def early(args) -> int | None:
    if args.decision_cmd == "announce":  # a hook: standard library only, never fails
        return decisions.hook_main([args.event])
    return None


run = cmd_decision

"""``brain brief <item>``: a sub-session's brief written from the graph at zero token, so that the coordinator edits
only what needs judgement (wi-brain-brief-generate; the scale study's gaps 2, 4 and 20).

The brief holds, in this order:

- the item: its id, title, status, priority, milestones, then every prop as recorded (what was decided, validated,
  extended, found) and its open questions (``props.open``);
- the task class, its model and effort, and the context budget: config.json ``brief.classes`` (default
  :data:`CLASSES`: a trivial task on a small model at low effort, a strategic one on the strongest at high effort,
  each at 400k); ``--budget`` else the class's; a budget above config.json ``brief.ceiling`` (default :data:`CEILING`,
  400k) is warned about: it is the expansion step of an unfinished task, not a start; the checkpoint at the run mode
  in force's hand-over threshold (config.json ``run_modes``, brain.runmodes; default 80 %);
- the model of each agent role (config.json ``brief.agent_models``, :func:`brain.config.agent_models`: the verifiers
  and skeptics on the smaller model, the others on the session's), the ``model`` an Agent call or a workflow agent
  passes;
- the cost estimate of brain cost (wi-brain-brief-estimate) when the token ledger has a basis;
- while config.json ``usage.guard.wave_quota`` is set (wi-brain-wave-quota-gate), how many streams fit now: the
  coordinator's live streams under ``max_streams``, and the streams at this item's estimate that keep the week's
  forecast at its reset under ``ask_over_pct`` (brain.wavegate.room, what the governor checks at the start);
- the coordinator's app session id (``--coordinator``, else :func:`default_coordinator`: the live parent of a lot
  that briefs its own task and started no session itself, as when it refreshes its brief; otherwise
  ``$CLAUDE_CODE_HOST_SESSION_ID``, the session that runs ``brain brief`` and so coordinates the new lot;
  wi-brain-brief-self-coordinator), with the line that tells the sub-session to sign with its own id, read by
  ``brain sessions self`` (wi-brain-brief-own-id), and the shared notes folder (``--notes``, else the desktop app's
  folder for that session when it exists);
- the item's prerequisites, read as brain next reads them (:func:`prerequisites`; brain.ready.link): each in the store
  that holds it, an engine change met only once the pinned release holds it (brain.releasedeps); one still open, or
  merged and not released, is said under « Check »;
- the item's subgraph: every edge in and out with the other node's type, status and title (a spec's anchor), a node
  another store holds read there;
- its files and collisions (brain collisions' line for the item);
- when the item is a brainstorm, its context (brain.speccontext, wi-brain-spec-build-path): the lessons, the backlog's
  neighbours, the features, the vision's parts and the decisions in force on its subject;
- how to start: the repo, a worktree from the default branch (a card cannot carry a source branch, so the brief says
  how to start from one);
- the invariants and failure modes to test (wi-brain-brief-failure-modes, brain.failuremodes): one line per surface
  kind the item touches (its predicted surface, title and props: a store, a procedure step, an external system, a
  multi-step write, a CLI, a heuristic, a guard, a counted set, a moved test, text into another format), the public
  engine when a repo it touches is public (config.json ``public.repos``), then its own ``props.invariants``; brain
  review prep --item writes the same lines for the review's agents;
- the invariants: the standards the project follows (projects.yaml ``standards:``, brain.standards), one line each
  with its domain and how it is enforced; no section for a project that declares none;
- a section the coordinator fills in (scope, order, what to read first);
- after the merge (wi-brain-archive-after-merge, close-item step 5): the session that merges its own PR archives itself
  once its after-merge steps are done, the coordinator archives a child whose report says merged and verified without
  asking again, never another running session or one with uncommitted or unmerged work, and the owner's app setting
  ``auto_archive_inactive_days = 7`` as the token-free net: :data:`AFTER_MERGE`, or config.json ``brief.after_merge``
  (a list of lines; ``[]`` drops the section);
- the definition of done and the never-list, copied from the owner's rules (config.json ``rules``, then the
  project's ``CLAUDE.md`` and ``AGENTS.md``): the section whose heading is ``brief.done`` (default "Definition of
  done"), and the ``brief.never`` section (default "Never") or, without one, the rules' sentences that start with
  "Never" and their "<owner> decides" lines. Nothing of them is written in the engine.

With claims on (config.json ``coordination.claims``, brain.claims.mode; wi-brain-claims-planner, spec-brain-multi-seat
§ 3.2), the brief reads the project's claims (brain.planclaims): an item another worker holds is refused
(:class:`BriefError`, exit 1, the holder and its lease named); claims that cannot be read refuse it too, failing
closed (exit 2, the reason said); a stale claim is a warning with the command that breaks it; the task says the claim,
or the ``brain claim`` line the lot runs first. Off, nothing is read and the brief is as before.
"""

from __future__ import annotations

import os
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from . import config, failuremodes, planclaims, projects, resume, standards, tidy, waves

CLASSES = {"trivial": {"model": "haiku", "effort": "low", "budget": "400k"},
           "standard": {"model": "", "effort": "", "budget": "400k"},
           "strategic": {"model": "opus", "effort": "high", "budget": "400k"}}
BUDGETS = ("400k", "600k", "800k", "1M")
# The context ceiling a brief starts a session under (config.json brief.ceiling): a message costs two to three times
# more above it, so every class starts at 400k and a larger budget is an expansion step of an unfinished task.
CEILING = "400k"
DONE = "Definition of done"
# What a session does once its PR is merged (close-item step 5, wi-brain-archive-after-merge); brief.after_merge
# replaces it.
AFTER_MERGE = (
    "- You merge your own PR: once the main checkout is pulled, the backlog ticked, the journal note written and your "
    "report sent, archive this session (close-item step 5). The owner's standing authorization stands for their yes: "
    "ask no one. The archive is your last act.",
    "- The coordinator merges it: it archives you as soon as your report says merged and verified, without asking "
    "again, then runs `brain tidy --apply` on your repos (your worktrees and merged branches go); write those words "
    "only when both are true. Never remove a worktree by hand: `brain close ID --pr \"repo #N\" --write`, from the "
    "main checkout, removes the PR's once it is merged.",
    "- Never archived: a session with uncommitted changes or unmerged or unverified work (yours included), or another "
    "session that is running (mid-turn). Your own archive is the one mid-turn archive allowed: make it the final tool "
    "call of your turn. Finish, or report what is left.",
    "- The token-free net: the owner's app setting `auto_archive_inactive_days = 7` archives a session left inactive "
    "for 7 days. The owner sets it; no session changes the app's settings.",
    "- Waits and cleanup: wait in the foreground with a bound, or in the background with a deadline and an exit when "
    "the file or process you wait on is gone (`timeout`, `kill -0`, `[ -e log ] || exit 1`; never an unbounded "
    "`until` loop); stop your background tasks (TaskStop) before deleting their logs or venvs, and before the archive: "
    "the app refuses to archive a session with live work (wi-brain-stuck-waiters).",
)
NEVER = "Never"
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
SENTENCE = re.compile(r"(?<=[.;!?])\s+(?=[A-Z])")


class BriefError(ValueError):
    def __init__(self, message: str, code: int = 1):
        super().__init__(message)
        self.code = code   # the exit: 1, or 2 when the claims cannot be read (fail closed)


@dataclass
class Brief:
    item: dict
    project: str
    task_class: str
    model: str
    effort: str
    budget: str
    coordinator: str
    notes: str
    estimate: str
    streams: str = ""
    subgraph: list[str] = field(default_factory=list)
    collisions: list[str] = field(default_factory=list)
    context: list[str] = field(default_factory=list)   # a brainstorm's (brain.speccontext); [] for another item
    start: list[str] = field(default_factory=list)
    failure_modes: list[str] = field(default_factory=list)
    invariants: list[str] = field(default_factory=list)
    after_merge: list[str] = field(default_factory=list)
    agent_models: dict[str, str] = field(default_factory=dict)
    done: list[str] = field(default_factory=list)
    never: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    generated: str = ""
    claim: dict = field(default_factory=dict)   # claims on: {read_at, mark} (brain.planclaims); off: {}
    handover: str = "80 %"   # the run mode in force's hand-over threshold (brain.runmodes)

    def as_dict(self) -> dict:
        return asdict(self)


# --- the owner's rules ---------------------------------------------------------------------------------------

def rules_files(p: projects.Project, cfg: config.Config) -> list[Path]:
    """The owner's rules (config.json ``rules``), then the project's CLAUDE.md and AGENTS.md, those that exist."""
    files = [*config.rules_files(cfg), p.root / "CLAUDE.md", p.root / "AGENTS.md"]
    out, seen = [], set()
    for f in files:
        key = os.path.normcase(str(f.resolve())) if f.exists() else ""
        if key and key not in seen and f.is_file():
            seen.add(key)
            out.append(f)
    return out


def section(text: str, title: str) -> list[str]:
    """The lines under the heading ``title`` (any level, case ignored), down to the next heading of its level or
    above; [] when there is none."""
    lines = text.splitlines()
    out: list[str] = []
    level = 0
    for line in lines:
        m = HEADING.match(line)
        if level:
            if m and len(m.group(1)) <= level:
                break
            out.append(line)
        elif m and m.group(2).strip().lower() == title.strip().lower():
            level = len(m.group(1))
    while out and not out[0].strip():
        out.pop(0)
    while out and not out[-1].strip():
        out.pop()
    return out


def _sentences(text: str) -> list[str]:
    """The text's sentences, a bullet or a paragraph joined first."""
    paras, cur = [], []
    for line in text.splitlines():
        bare = line.strip()
        if not bare or HEADING.match(line) or bare.startswith(("- ", "* ")) or re.match(r"^\d+\.\s", bare):
            if cur:
                paras.append(" ".join(cur))
            cur = [re.sub(r"^([-*]|\d+\.)\s+", "", bare)] if bare and not HEADING.match(line) else []
        else:
            cur.append(bare)
    if cur:
        paras.append(" ".join(cur))
    return [s.strip() for p in paras for s in SENTENCE.split(p) if s.strip()]


def never_list(texts: list[str], owner_names: list[str]) -> list[str]:
    """The rules' sentences that start with Never, and their '<owner> decides' lines, once each, in order."""
    out: list[str] = []
    who = [re.escape(n) for n in owner_names if n]
    decides = re.compile(rf"^(?:{'|'.join(who)})\s+decides\b", re.I) if who else None
    for text in texts:
        for s in _sentences(text):
            if (s.startswith("Never ") or (decides and decides.match(s))) and s not in out:
                out.append(s)
    return out


def owner_rules(p: projects.Project, cfg: config.Config) -> tuple[list[str], list[str], list[str]]:
    """(the definition of done, the never-list, the files read) from the owner's rules."""
    opts = cfg.data.get("brief") if isinstance(cfg.data.get("brief"), dict) else {}
    done_title, never_title = str(opts.get("done") or DONE), str(opts.get("never") or NEVER)
    files = rules_files(p, cfg)
    texts = []
    for f in files:
        try:
            texts.append(f.read_text(encoding="utf-8"))
        except OSError:
            texts.append("")
    done = next((s for s in (section(t, done_title) for t in texts) if s), [])
    never = [x for t in texts for x in section(t, never_title)]
    if not never:
        never = [f"- {s}" for s in never_list(texts, [config.owner(cfg), config.display_name(cfg)])]
    return done, never, [str(f) for f in files]


# --- the graph ---------------------------------------------------------------------------------------------------

def _short(text: str, n: int = 150) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[:n - 1] + "…"


def _node_text(st: resume.Store, nid: str, foreign: dict[str, dict] | None = None) -> str:
    n = st.nodes.get(nid) or (foreign or {}).get(nid)
    if not n:
        return f"{nid} (not in this store)"
    bits = [str(n.get("type") or ""), str(n.get("status") or "")]
    anchor = f"; {n['anchor']}" if n.get("anchor") else ""
    said = f"{', '.join(b for b in bits if b)}{anchor}"
    if nid not in st.nodes:   # another project's text, on one line and without what a terminal would act on
        from . import ready
        return ready.plain(f"{nid} ({said}; in another store): {_short(n.get('title') or '')}")
    return f"{nid} ({said}): {_short(n.get('title') or '')}"


def subgraph(st: resume.Store, nid: str, limit: int = 40, foreign: dict[str, dict] | None = None) -> list[str]:
    """Every edge in and out of ``nid``, the other node described (``foreign``: those other stores hold, when read);
    the generated documented_in edges last."""
    out = [e for e in st.edges if e["from"] == nid]
    into = [e for e in st.edges if e.get("to") == nid]
    rank = (lambda e: (e.get("type") == "documented_in", e.get("type") or "", e.get("to") or ""))  # noqa: E731
    lines = [f"- {e.get('type')} -> {_node_text(st, e['to'], foreign)}" for e in sorted(out, key=rank)]
    lines += [f"- <- {e.get('type')} from {_node_text(st, e['from'], foreign)}"
              for e in sorted(into, key=lambda e: (e.get("type") or "", e["from"]))]
    if len(lines) > limit:
        lines = lines[:limit] + [f"- ... {len(lines) - limit} more edge(s): brain item show {nid}"]
    return lines


def prerequisites(p: projects.Project, st: resume.Store, store: Path, nid: str) -> tuple[dict[str, dict], list[str]]:
    """(the nodes of other stores that the edges of ``store`` name, what the brief says of the prerequisites of
    ``nid``), read as brain next reads them (brain.ready.link; wi-brain-prerequisites-read-alike): each in the store
    that holds it, an engine change met only once the release the brain pins holds it. An item that waits on nothing
    and names no node beyond ``st`` reads neither another store nor git. What cannot be read is said and stops no
    brief."""
    plan = waves.build(st.nodes, st.edges)
    deps = plan.deps.get(nid) or []
    named = {str(e.get(k)) for e in st.edges if nid in (e.get("from"), e.get("to")) for k in ("from", "to")}
    if not deps and named <= {*st.nodes, nid}:
        return {}, []
    from . import lots, ready
    unread = []
    try:
        ready.link(plan, p.root, store)
        unread = plan.gate.lines() if deps else []
    except Exception as exc:  # noqa: BLE001 - the registry's own check says why; the store's own reading stands
        plan = waves.build(st.nodes, st.edges)
        unread = [f"its prerequisites were read in its own store alone ({type(exc).__name__}: {_short(exc, 120)})"]
    late = plan.unreleased(nid)
    still = sorted({d for d in plan.blockers(nid) if d not in late})
    out = [f"it depends on open item(s): {', '.join(still)}"] if still else []
    out += [f"it waits for a release of the engine: {lots._unreleased(late)}"] if late else []
    return plan.foreign, out + unread


def _find(p: projects.Project, nid: str) -> tuple[resume.Store, dict, Path]:
    for store in p.stores or [p.root / "notes" / "graph"]:
        if (store / "schema.yaml").is_file():
            st = resume.Store.load(store)
            if nid in st.nodes:
                return st, st.nodes[nid], store
    raise BriefError(f"{nid}: no such node in {p.name}'s stores")


# --- the session ---------------------------------------------------------------------------------------------

def default_coordinator(nid: str, env=None) -> tuple[str, str]:
    """The coordinator a brief names without ``--coordinator`` (wi-brain-brief-self-coordinator): (its app id, a
    warning or ''). A lot that briefs its own task (``nid`` is the item its task is about, brain.usage.task_item, as
    when it refreshes its brief) and started no session itself reports to its live parent (brain.sessions.parent_of):
    the parent's id. Every other case names the session that runs ``brain brief`` (``$CLAUDE_CODE_HOST_SESSION_ID``),
    as it coordinates the new lot: a coordinator, a relay that started sessions or briefs an item that is not its own
    task (before any start_session too), a hand-over's successor (its task names no item, so its live predecessor,
    which parent_of may give where detaching is not seen, is never named), a brief of another item. Never a silent
    fallback: a session another one started, that started none itself, gets a warning with its own id when it briefs
    its own task and no live parent is known here, or when its task names no item (a lot whose prompt the task
    reader cannot place); the warning says why and asks for ``--coordinator``."""
    env = os.environ if env is None else env
    own = str(env.get("CLAUDE_CODE_HOST_SESSION_ID") or "")
    from . import sessions
    try:
        parent = sessions.parent_of(env)
    except Exception as exc:  # noqa: BLE001 - an unreadable ledger leaves the parent unknown, never stops a brief
        return own, (f"the coordinator is this session's own id: its parent could not be read "
                     f"({type(exc).__name__}: {_short(exc, 80)}); a lot refreshing its brief passes --coordinator")
    own_task = not parent["kids"] and nid == parent["task"]
    if own_task and parent["id"]:
        return parent["id"], ""
    if own_task and parent["child"]:
        return own, (f"the coordinator is this session's own id: it was started by another one and no live parent "
                     f"is known here ({parent['why']}); a lot refreshing its brief passes --coordinator (the local_ "
                     "id its task names)")
    if parent["child"] and not parent["kids"] and not parent["task"]:
        return own, ("the coordinator is this session's own id: it was started by another one and its task's first "
                     "paragraph names no item, so a lot's own task cannot be told (expected for a coordinator's "
                     "hand-over, which coordinates its lots); a lot refreshing its brief passes --coordinator (the "
                     "local_ id its task names)")
    return own, ""


def notes_folder(coordinator: str) -> str:
    """The desktop app's shared notes folder for the coordinator's session, when it exists."""
    base = os.environ.get("LOCALAPPDATA")
    if not base or not coordinator:
        return ""
    for d in sorted(Path(base).glob(f"Claude-Data/*/side-session-notes/{coordinator}")):
        if d.is_dir():
            return str(d)
    return ""


def _estimate(p: projects.Project, nid: str, task_class: str) -> str:
    try:
        from . import cost, usage
        led = cost.load([p], p.root)
        target = cost.target_of(led, nid, task_class)
        est = cost.estimate(led, target, usage.now_utc().date().isoformat())
        return cost.estimate_text(est) if est.get("n") else "no basis yet (no finished item like it in the ledger)"
    except Exception as exc:  # noqa: BLE001 - the estimate is a hint: its absence never stops a brief
        return f"none ({type(exc).__name__}: {_short(exc, 80)})"


def _streams(p: projects.Project, coordinator: str, estimate: str) -> str:
    """The streams that fit now (brain.wavegate.room) for ``coordinator``, each at this item's estimate; '' while
    the wave quota gate is off."""
    try:
        from . import governor, wavegate
        wq = governor.settings(str(p.root))["limits"].get("wave_quota")
        if not wq:
            return ""
        room = wavegate.room(str(p.root), coordinator, [wavegate.estimate_usd(estimate)]
                                  * (int(wq["max_streams"]) or 10))
        return room["line"] if room else ""
    except Exception as exc:  # noqa: BLE001 - a hint: its absence never stops a brief
        return f"not known ({type(exc).__name__}: {_short(exc, 80)})"


def _start(p: projects.Project, node: dict) -> list[str]:
    """Where the session starts: each repo's main checkout and default branch."""
    lines = []
    for name, path, _ in tidy._repos(p):
        default, refs = tidy.default_branch(path)
        if refs:
            lines.append(f"- {name}: cwd {path}, use_worktree true, source_branch {default}; a card cannot carry a "
                         f"source branch: in a worktree on another branch, `git switch -c <yours> origin/{default}`")
    slug = node["id"].removeprefix("wi-")
    lines.append(f"- the branch: claude/{slug} (a short slug is fine); refresh this brief with `brain brief "
                 f"{node['id']}`, the project with `brain resume --project {p.name}`")
    lines.append(f"- read the brain through its commands, not its files (graph YAML, decision log, journal, views): "
                 f"`brain --project {p.name} item show {node['id']}` (props, edges, ADRs, DDRs), `brain items "
                 "--text WORDS` (filters), `brain adr show <adr-id|rule-id>`, `brain spec show <spec-id> --section N` "
                 "(--toc), `brain journal last [N]`")
    lines.append("- before each push: `brain gate`, the one step: it runs the checks once on the tree you push, and "
                 "sends you to merge the default branch only when something asks for it (merely behind is no reason); "
                 "in the engine's repo it makes the contract check its CI makes; read its « to see » too")
    return lines


def touches_public(p: projects.Project, cfg: config.Config, repos: set[str]) -> bool:
    """Whether a repo of ``p`` that ``repos`` names (a CodeRef's token: the repo's folder or its name, case ignored)
    is public (config.json ``public.repos``). No repo named, no answer: False (the review of the repo says it)."""
    from . import public
    want = {r.lower() for r in repos if r}
    if not want or not public.public_repos(cfg):
        return False
    for name, path, _ in tidy._repos(p):
        if {name.lower(), path.name.lower()} & want and public.is_public(public.remote_of(path, cfg)[1], cfg):
            return True
    return False


def failure_modes(p: projects.Project, st: resume.Store, node: dict, cfg: config.Config,
                  extra_files: list[str] | None = None, diff: list[str] | None = None,
                  public: bool = False) -> list[str]:
    """The section « Invariants and failure modes to test » of item ``node`` (brain.failuremodes), from its predicted
    surface (brain.collisions.surface), its texts, and ``extra_files`` and ``diff`` (a diff's files and changed lines,
    for brain review prep --item); ``public`` (the reviewed repo is public) adds the public line whatever the item's
    CodeRefs say; a line saying none matched when the table sees nothing."""
    from . import collisions
    paths, names = collisions.surface(node, st)
    try:
        pub = public or touches_public(p, cfg, {r for r, _ in paths if r})
    except Exception:  # noqa: BLE001 - a remote that cannot be read never stops a brief
        pub = public
    lines = failuremodes.for_item(node, [path for _, path in paths] + names, pub, extra_files, diff)
    return lines or ["- no surface of the table matched (brain.failuremodes): the review reads the state logic; "
                     "record the item's own in props.invariants (brain item set)"]


def after_merge(opts: dict) -> list[str]:
    """The brief's after-the-merge lines: config.json ``brief.after_merge`` when it is a list, else AFTER_MERGE."""
    lines = opts.get("after_merge")
    return [str(x) for x in lines] if isinstance(lines, list) else list(AFTER_MERGE)


def budget_warnings(budget: str, opts: dict) -> list[str]:
    """What a brief's budget is warned about: not one of :data:`BUDGETS`, or above the ceiling (config.json
    ``brief.ceiling``, else :data:`CEILING`): the expansion step of an unfinished task, not a start."""
    if budget not in BUDGETS:
        return [f"budget {budget}: the steps are {', '.join(BUDGETS)}"]
    ceiling = opts.get("ceiling") if opts.get("ceiling") in BUDGETS else CEILING
    if BUDGETS.index(budget) > BUDGETS.index(ceiling):
        return [f"budget {budget} is above the ceiling {ceiling} (brief.ceiling): give it only to an unfinished "
                "task expanded one step"]
    return []


def build(p: projects.Project, nid: str, *, task_class: str = "standard", budget: str = "", coordinator: str = "",
          notes: str = "", collisions_report=None) -> Brief:
    """The brief of item ``nid`` of project ``p``; :class:`BriefError` for an item another worker holds, or claims on
    that cannot be read (code 2)."""
    cfg = config.load(p.root)
    opts = cfg.data.get("brief") if isinstance(cfg.data.get("brief"), dict) else {}
    classes = {**CLASSES, **{k: {**CLASSES.get(k, {}), **v} for k, v in (opts.get("classes") or {}).items()
                             if isinstance(v, dict)}}
    if task_class not in classes:
        raise BriefError(f"class {task_class!r}: one of {', '.join(classes)}")
    st, node, _store = _find(p, nid)
    claim, warnings = claim_of(planclaims.read(p.root, _store, p.name, fresh=True), nid)   # a lot starts on it
    if node.get("type") != "WorkItem":
        warnings.append(f"{nid} is a {node.get('type')}, not a WorkItem")
    if node.get("status") not in ("todo", "doing", "blocked"):
        warnings.append(f"{nid} is {node.get('status')}: not open")
    foreign, waits = prerequisites(p, st, _store, nid)
    warnings += waits
    cls = classes[task_class]
    budget = budget or cls.get("budget") or CEILING
    warnings += budget_warnings(budget, opts)
    if not coordinator:
        coordinator, why = default_coordinator(nid)
        if why:
            warnings.append(why)
    if not coordinator:
        warnings.append("no coordinator id: pass --coordinator (the app's local_ id of the session that reviews)")
    notes = notes or notes_folder(coordinator)
    from . import collisions, speccontext
    rep = collisions_report if collisions_report is not None else collisions.report([p], frontier=True)
    done, never, sources = owner_rules(p, cfg)
    if not done:
        warnings.append(f"no '{opts.get('done') or DONE}' section in the rules read")
    estimate = _estimate(p, nid, task_class)
    return Brief(item=node, project=p.name, task_class=task_class, model=cls.get("model") or "",
                 effort=cls.get("effort") or "", budget=budget, coordinator=coordinator, notes=notes,
                 estimate=estimate, streams=_streams(p, coordinator, estimate),
                 subgraph=subgraph(st, nid, foreign=foreign),
                 collisions=collisions.item_line(rep, nid), start=_start(p, node),
                 context=speccontext.brief_lines(p, node, st, _store),
                 failure_modes=failure_modes(p, st, node, cfg),
                 invariants=standards.invariants(p), after_merge=after_merge(opts),
                 agent_models=config.agent_models(cfg),
                 done=done, never=never,
                 sources=sources, warnings=warnings,
                 generated=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), claim=claim,
                 handover=handover_of(cfg))


def handover_of(cfg: config.Config) -> str:
    """The hand-over threshold of the run mode in force (config.json ``run_modes``, brain.runmodes), as the brief's
    checkpoint line says it: ``80 %`` by default."""
    from . import runmodes
    return f"{runmodes.handover_at(cfg) * 100:g} %"


def claim_of(view: planclaims.View, nid: str) -> tuple[dict, list[str]]:
    """(the brief's ``claim``, its warnings) from the project's claims: ({}, []) when they are off. BriefError when
    another worker holds the item (exit 1) or the claims are on and cannot be read (exit 2: fail closed, as
    brain.claims)."""
    if not view.on:
        return {}, []
    if view.error:
        raise BriefError(f"claims are on and could not be read ({planclaims.clean(view.error, 300, md=False)}): no lot starts "
                         "on an item whose claim it cannot check (fail closed; brain claims says more)", 2)
    mark = view.marks().get(nid)
    if mark and mark["kind"] == "held":
        raise BriefError(f"{nid} is {planclaims.note(mark, nid)}: another worker holds it (brain claims); brain next "
                         "and brain wave plan skip it")
    warn = [planclaims.note(mark, nid)] if mark and mark["kind"] == "stale" else []
    return {"read_at": view.read_at, "mark": mark}, warn


def claim_line(b: Brief) -> list[str]:
    """The task's line on the item's claim: none when claims are off."""
    if not b.claim:
        return []
    nid, mark = b.item["id"], b.claim.get("mark")
    first = ("the lot's first prompt claims it in the background (the prompt hook, brain.claimstart; `brain claims "
             "--fresh` shows it); claim it first where no hook runs, or to name the lot: "
             f"`brain claim {nid} --lot <lot>` (all or none; exit 1 when another worker holds it)")
    if mark and mark["kind"] == "mine":   # the brief's reader is another session: two workers
        lot = f", lot {mark['lot']}" if mark.get("lot") else ""
        said = (f"claimed by the session that wrote this brief ({mark['session'] or '?'}{lot}), which releases it "
                f"(`brain claim {nid} --release`) before the lot")
        return [f"- **Claim:** {said} (claims on, read {b.claim['read_at']}); {first}."]
    said = planclaims.note(mark, nid) if mark else "none on it"
    return [f"- **Claim:** {said} (claims on, read {b.claim['read_at']}); {first}."]


def _prop(key: str, value) -> str:
    if isinstance(value, (list, dict)):
        import json
        value = json.dumps(value, ensure_ascii=False)
    return f"- {key}: {' '.join(str(value).split())}"


def _section(title: str, lines: list[str]) -> list[str]:
    """An optional section: its heading and lines, nothing when it has none."""
    return ["", f"## {title}", ""] + lines if lines else []


def agent_lines(models: dict[str, str]) -> list[str]:
    """The brief's line on the agents' models (brief.agent_models): the ``model`` each role's Agent call passes; none
    for an empty map."""
    roles = ", ".join(f"{r} on {m} (`model: '{m}'`)" for r, m in sorted(models.items()))
    return [] if not models else [(f"- **Agent models:** {roles}; every other role (review lenses, fix) on the session's model. A workflow "
            "agent's role is its label before its colon (`verify:<finding>#0`), else its phase; `brain usage --by "
            "role` counts the agents off this map.")]


def render(b: Brief) -> str:
    n = b.item
    props = dict(n.get("props") or {})
    opened = props.pop("open", None)
    who = lambda x, d: x or d  # noqa: E731
    lines = [f"# Brief — {n['id']}", "",
             f"Generated by `brain brief` from {b.project}'s graph at {b.generated} (zero token). The coordinator "
             "edits only the section « To decide »; everything else is the graph's and the rules'.", "",
             "## The task", "",
             f"- **Item:** `{n['id']}` ({n.get('status')}, {props.get('priority') or 'no priority'}): "
             f"{' '.join(str(n.get('title') or '').split())}",
             f"- **Task class:** {b.task_class}: model {who(b.model, 'the coordinator’s')}, effort "
             f"{who(b.effort, 'the coordinator’s')}. **Context budget:** {b.budget}; at ~{b.handover}, commit, write a "
             "hand-over note in the shared notes folder and report.",
             f"- **Cost estimate:** {b.estimate}",
             *claim_line(b),
             *agent_lines(b.agent_models),
             *([f"- **Streams that fit now:** {b.streams}"] if b.streams else []),
             f"- **Coordinator:** {who(b.coordinator, 'unknown (--coordinator)')}: report to it by SendMessage, "
             "signed with your own `local_` id (`brain sessions self` prints it; or the app's get_session with the id "
             "self), never the coordinator's nor the notes folder's; give your PR numbers and head shas. A message "
             "that needs an answer carries `id: m-<your short name>-<n>` and asks to reply `ack m-...`; your next "
             "message to the sender of one you receive opens with `ack m-...`, before the work it asks for "
             "(brain.acks: the ids with no ack surface in brain queue).",
             f"- **Shared notes folder:** {who(b.notes, 'none found (--notes)')}"]
    if b.warnings:
        lines += ["", "**Check:** " + "; ".join(b.warnings) + "."]
    lines += ["", "## What is recorded on the item", ""]
    lines += [_prop(k, v) for k, v in props.items()] or ["- no props"]
    if opened:
        lines += ["", "**Open questions (props.open):**", _prop("open", opened)]
    lines += ["", "## Its subgraph", ""] + (b.subgraph or ["- no edge"])
    lines += _section("The context of the brainstorm (python -m brain.speccontext "
                      f"{n['id']} --project {b.project})", b.context)
    lines += ["", "## Files and collisions (brain collisions)", ""] + [f"- {x}" for x in b.collisions]
    lines += ["", "## How to start", ""] + b.start
    lines += _section(failuremodes.TITLE, b.failure_modes)
    lines += _section("Invariants: the project's standards (brain standards list --applicable)", b.invariants)
    lines += ["", "## To decide (the coordinator)", "",
              "- Scope and order: <edit>", "- What is decided, and by which ADR: <edit>", "- Read first: <edit>"]
    lines += _section("After the merge (close-item step 5)", b.after_merge)
    lines += ["", "## Definition of done (the owner's rules)", ""] + (b.done or ["- none found in the rules"])
    lines += ["", "## Never (the owner's rules)", ""] + (b.never or ["- none found in the rules"])
    if b.sources:
        lines += ["", "Rules read: " + ", ".join(b.sources)]
    return "\n".join(lines)

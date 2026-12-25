# A partial machine: only some of the registry's projects

A brain's registry (`projects.yaml`) names every project it writes, with its root, often a sibling folder of the
brain (`root: ../lab`), and the repos each project spans (`repos: [., ../engine]`). A second machine (a server, a
laptop, a container) often clones only some of them: a partial machine. The module is `brain.partial`.

`brain status`, `brain health` and `brain resume` already say « not on this machine » of a project whose root is
absent. `brain check`, `brain sync` and `brain refresh` say it too, once, and act on it, so that a partial machine
neither reports the absent projects as errors nor writes views that would drop what the default branch holds.

## What the commands say and do

| Command | On a partial machine |
|---|---|
| `brain check`, `sync`, `refresh` | one line first: `not on this machine: N project(s) of the registry, <name> (<root>), ...` |
| `brain check` (and `refresh`'s check), without `--all` | an edge whose end is an id no store of this machine holds, and that id bears the name of a project not on this machine (below), is set aside (`not on this machine: N edge(s) name M id(s) of the project(s) not on this machine (...), set aside, not counted as errors`); any other unknown id (a typo, an alias of the store's own node) is an error as before, and every other check of the store still runs; the views derived from a graph that does not load here only because of such ids are not judged stale |
| `brain check --all` | strict, as before: an edge to an id in no store is an error (the merger's machine holds every project) |
| `brain sync` (and `refresh`'s sync) | a store whose graph does not load because an edge names an id no store here holds has none of its graph's views rewritten (below) |
| the links graph (`brain sync`) | a repo whose checkout is absent keeps its previous links (below) |
| `brain projects --absent [--json]` | the checkouts this machine lacks: each project's root and each repo, relative to the registry's folder |
| `brain projects clone [--apply] [--json]` | the clone plan against the machine's repos root, then the clones (below); a production checkout `--absent` lists is not planned |

The registry's check (`brain check` in a brain's own root) says the cross-store edges whose end is an absent project's
id in one `not on this machine` line rather than one warning per edge; the others are warned as before.

### Which ids are an absent project's

The registry declares no id prefix per project: by convention a project's ids name it (`wi-lab-...`,
`les-lab-datastudio-...`). An id no store here holds is read as an absent project's when it bears that project's name
as one or more whole segments of the id, separators aside (`brain.partial.bearer`): with data-studio absent,
`wi-lab-datastudio-packaging` and `wi-data-studio-x` are its ids, `wi-datastudios` is not. The projects here are
weighed too: a present project's name that spans more of the id over the absent one's wins, so with lab absent and
lab-tools here, `wi-lab-tools-tpyo` is lab-tools' (a typo, an error), while `wi-labtools-lab-x` still bears lab in a
segment of its own. An id that bears no absent project's name is a typo or a dangling end of the store, an error on
every machine. A typo that happens to bear an absent project's name (and no longer present one over it) is set aside
here and refused by `brain check --all` on the machine that holds every project.

An edge that names an alias of one of the store's own nodes is a store error, never an absent project's id: research_graph's
error for it ends with its hint (`(an alias of 'x': an edge names the id)`), which brain.partial does not read as an
unknown id. Check fails on it on every machine, and sync treats the store as one that does not load for another reason:
synced as before (below).

## A store that does not load: its views are left as they are

An edge of a store may name a node another store of the registry holds (`brain.crossstore`): a programme's lessons
name the items of a project whose backlog moved to its own store. On a machine without that project, the store's graph
does not load. Before, `brain sync` still ran its views and wrote « Not derived: the store's graph does not load »
over the module map, and its board failed.

`brain sync` now loads the store once its own passes ran (the specs turned active, the features' statuses, the
priorities, `research_graph sync --write`, the records', links' and projects' generated nodes, all derived from the
files, and which may be what makes it load again). When it does not load because an edge names an id no store of
this machine holds, none of the views derived from its graph is rewritten: the board and the roadmap, the module,
plan, tech and docs views, `FEATURES.md`, the reference and the README. The views that do not read the graph are
still written, so that the root's check stays green after the sync: the render of the source (the marketplace),
`AGENTS.md`, the scope tree's view and the decision queue (when low-stakes defaults were taken). One line says why:

- only ids of the projects not on this machine (each bears an absent project's name, above): `<store>: its graph does
  not load here: N edge(s) name M id(s) of the project(s) not on this machine (...): its views are left as they are,
  not a failure` (the sync's exit code is 0);
- another unknown id (a typo, an id in no store while every project is here), or such an edge alongside another
  error: `<store>: its graph does not load (...; brain check says why): its views are left as they are`, exit 1.

A store that does not load for another reason only (an edge to an alias of its own node, an unknown edge type, a YAML
error, a missing file) is synced as before, and its check says why.

An id that only a worktree's own stores hold is not a partial machine's case. In a linked worktree of a registered
checkout (the one writer of the views runs in one, at origin's tip), the stores of the projects registered at that
checkout are read in the worktree, at its commit (`brain.projects.seen_from`), not from the main checkout, which lags
behind it until it is pulled: an edge to a spec the tip added resolves there, and only the absent projects' ids are
left to the rules above (an engine that read the main checkout's copies there called such an edge an « unknown
target », the store's sync failed, and `brain views --write --commit` committed nothing).

## A repo whose checkout is not here: its previous links kept

The links graph (`brain.links`, `notes/graph/{nodes,edges}/_generated_links.yaml`) holds the Doc, Test and Workflow
nodes of each repo a CodeRef of the store names, and their edges. Before, a repo whose checkout was absent was left out
of the derivation, and `brain sync` dropped all its links from the generated files (a second machine without the
engine's sibling clone dropped thousands of lines with a green check).

Now the nodes of that repo (ids `doc:<repo>:...`, `test:<repo>:...`, `workflow:<repo>:...`) and the edges that touch
them are kept from the generated files as they stand, an edge only while its other end is still a node of the store
or of the links. The line says `not on this machine: <repo>, its previous links kept (N node(s), M edge(s))`, and
`brain check` derives the same, so the files are not stale on that machine.

A repo that is here but whose default branch is behind origin's (fetched, not pulled) is still read at its local
branch, since `brain check` reads its nodes' anchors in that checkout; the line says so, for the clone to be pulled
before the views it writes are committed: `<repo>: its main here is N commit(s) behind origin/main: its links are
derived from it and may drop what main holds since (git pull in <folder>, then brain sync)`. No fetch is made:
origin's tip is the one of the last fetch. A linked worktree is read at its HEAD and never said behind.

## The sibling clones a second machine needs

```bash
brain projects --absent
```

```text
clone    ../lab (project lab's root: not on this machine)
clone    ../engine (repo engine of project brain: not on this machine)
clones   2 checkout(s) of the registry not on this machine: ...
```

The installer's plan (`install.ps1 -Personal <brain>`) lists the same lines (its `clones` step). Clone what a session
on this machine needs with `brain projects clone` (below); the rest stays absent and is said so.

## The repos root and `brain projects clone`

A machine keeps the registry's checkouts in one folder, its **repos root**, declared in the brain's `config.json`
under the machine's name (`brain doctor` prints it: `$BRAIN_MACHINE`, else the host name):

```json
"hosts": {"box1": {"repos_root": "~/code"}, "box2": {"repos_root": "D:/code"}}
```

It is absolute or `~` (`brain check` refuses another value). Undeclared, it is the folder the registry's checkout is
in: the layout every registry already assumes (`root: ../lab` beside the brain), and the plan prints the line that
declares it. The registry's relative paths resolve against it: the registry's own checkout is expected at
`<repos root>/<its folder name>`, each project's `root` and each of its `repos:` read from there, as every other
command reads them.

```bash
brain projects clone              # the plan: nothing is cloned
brain projects clone --apply      # clones what the plan lists
brain projects clone --project lab --json
```

```text
root     /home/me/code (hosts.box1.repos_root)
registry /home/me/code/brain, origin https://github.com/me/brain.git
here     brain (project home's root: the registry's own checkout)
clone    lab <- https://github.com/me/lab.git (project lab's root)
clone    engine <- https://github.com/me/engine.git (project lab's repo)
skipped  ../../far (project far's root: outside the repos root)
plan     2 to clone: brain projects clone --apply clones them (git clone, each on its remote's default branch)
```

- **What is planned**: each project the registry loads (never one the brain only reads, a tombstone, a mount or the
  notes home), or `--project`'s alone; when the machine's entry names its projects (`hosts.<machine>.projects`), those
  and the registry's own alone, said in a `projects` line. For each: its root, then its `repos:`. A production checkout (`production:`) is where a
  service runs, a placement rather than a clone: it is not planned.
- **here**: a folder is at the path. It is left alone, whatever it holds (a checkout on another branch, a shallow
  clone, a plain folder): the command never pulls, switches or replaces.
- **clone**: its remote is the registry's `origin` with its last segment replaced by the folder's name
  (`.../me/brain.git` gives `.../me/lab.git`), the convention of repos that sit side by side under one owner. It is
  printed without its user or password.
- **skipped**: a path that leaves the repos root (`../../far`), an absolute one (another machine's drive), or no
  `origin` on the registry's checkout to name a sibling from.
- **`--apply`** clones each target the plan lists, the shallowest first (a repo nested in another one comes with it
  and is then `here`): `git clone -- <remote> <tmp>`, a normal clone on the remote's default branch, never shallow and
  never at a tag (the engine's clone included), into a temporary folder beside the target (`.brain-clone-<name>-<pid>`)
  renamed to the target once complete: a run cut halfway leaves no folder at the target for the next plan to take for
  a checkout. A failure is said, its temporary folder removed, and the next target goes on. No terminal prompt; each
  clone is bounded (15 minutes).
- **Exit codes**: 0 for a plan and for an apply whose clones all succeeded; 1 when a clone failed; 2 when the repos
  root is not absolute or `~`, there is no registry, or (with `--apply`) the registry's checkout is not in the repos
  root: the other commands read the registry's paths from its own folder and would not find the clones there. The plan
  says it in a `refused` line.
- **Credentials**: the command types none and stores none; the clone uses git's own (an SSH key, a credential
  helper, a token the owner set). A machine that should reach only some repos holds a credential limited to them.

The machine's other declarations (the projects it holds, its harnesses, its schedules) sit in the same `hosts` entry,
its recipe: `brain launch` settles the machine from it, these clones included ([launch.md](launch.md), « Stage 2 »).

## What this does not decide

Who writes the default branch's views (`brain views --write`, [views.md](views.md)) is unchanged: a partial machine's
branch need not commit its views. A records PR from a partial machine commits what the commands wrote to the items,
the edges and the journal, not the generated views.

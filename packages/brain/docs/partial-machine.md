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
on this machine needs, beside the brain as the registry names it; the rest stays absent and is said so.

## What this does not decide

Who writes the default branch's views (`brain views --write`, [views.md](views.md)) is unchanged: a partial machine's
branch need not commit its views. A records PR from a partial machine commits what the commands wrote to the items,
the edges and the journal, not the generated views.

# Stacks: the keys of a service a project starts

A stack is a service declared in the registry (`projects.yaml`) and started on demand by `brain up`, never by a prompt
(`brain.stacks`). This page says what each key does. The commands: `brain up | down | health [STACK...]`.

```yaml
acme:
  root: ../demo
  stacks:                       # inline, or the name of a YAML file relative to the project's root
    kettle:
      depends_on: [docker]
      start: [docker, compose, up, -d]
      stop: [docker, compose, stop]
      health: {urls: [http://localhost:4747/api/health]}
```

A name is lowercase letters, digits, `.`, `_` and `-`, unique across every project of the registry (`code-index` is
reserved). `start` and one health check are required. **An unknown key of a stack, of its `health` or of its
`placement`, or an `index` that is not a mapping, refuses the whole registry of stacks**: `brain up`, `down` and
`health` exit 2 until it is fixed. A mistake in the tier keys does not: `brain check --all` says it. A mistake under
`index` (an unknown key, no `api` or no `container`, a second stack that declares one) stops only what reads the code
index: `brain index`, `brain health code-index`, `brain health --all` and `brain --project NAME health` exit 2, and
`brain check --all` refuses it.

## Running it

| Key | Default | What it does |
|---|---|---|
| `start` | required | the command that starts it: a list of arguments, or a string split as a POSIX shell would (write a Windows path as a list). No shell runs it |
| `health` | required | `urls` (one or a list) and `cmd`, at least one of them. Healthy means every URL answers below 400 (3 s each) and `cmd` exits 0 (15 s). A session's start gives them less: 0.5 s and 1 s, 1.5 s for all the watched stacks |
| `timeout` | `120` | the seconds `brain up` gives the start and the wait for health together; also the limit of `stop` |
| `stop` | none | the command `brain down` runs; without it, `brain down` leaves the stack alone |
| `logs` | none | a command run only when the stack is not healthy in time: its last line that looks like an error is added to the failure |
| `cwd` | the project's root | the folder every command runs in, relative to the root |
| `depends_on` | none | stacks of any project, started first; one that fails skips this one. `brain down` goes in the reverse order |
| `detach` | `false` | `true`: the start command keeps running (a desktop app). It is launched and not waited for; `health` still decides |
| `secrets` | none | `{VARIABLE: secret-name}`: each secret is opened into the start's environment only. One that is sealed nowhere or does not open is named, and the stack starts without it ([vault.md](vault.md), « The apps' secrets ») |

A stack whose start is `docker compose ... up` runs it even when healthy, so a changed compose file is applied, and
`brain health` says `STALE` when its containers differ from that file. Any other healthy stack is left alone, unless
it is named with `--force`.

## Watching it and opening it

| Key | Default | What it does |
|---|---|---|
| `watch` | `false` | `true`: `brain health` without a name checks it, a session's start says when it is down, and `brain alerts` raises an alert when it is `DOWN` or `STALE` |
| `open` | none | the page a person opens (`http://127.0.0.1`, `http://localhost` or `https://`, no user or password). `brain modules --entries` gives it for a module whose `entry` names this stack ([modules.md](modules.md)). Never probed. A bad one does not stop the stack: `brain check --all` refuses it |

## Where it runs

| Key | Default | What it does |
|---|---|---|
| `placement` | `local` | where it runs, or `{run: local, data: volume \| home}`. Only `local` runs today; `ssh://`, `k8s://`, `node:` and `nas:` are refused as planned |
| `placement.data` | `volume` | for a bundle's component: a Docker named volume, or `home`, a folder beside the rendered bundle. Without `bundle` it changes nothing |
| `bundle` | none | the stack is a service of a Compose bundle the engine ships: its `start`, `stop` and `logs` are the bundle's, so `cwd`, `start`, `stop`, `logs` and `detach` are refused. Until `brain bundle apply`, `brain up` skips it |

## Its tier

These keys place the stack in the profiles (`brain.tiers`, `brain profile`); they never change how it starts. Without
them it runs in every profile, and `brain check --all` refuses it. `provides`, `requires` and `recommend_when` are
**lists**: `requires: docker` without brackets is read as no requirement, and only `brain check --all` says so.

| Key | What it does |
|---|---|
| `class` | `core`, `extra` or `service` (a resident process). A `core` stack cannot be turned off, has no fallback, and its `profile` is `lite` |
| `profile` | the profile that brings it in: `lite`, `default`, `recommended` or `custom` (only when the owner turns it on). One outside this machine's profile that is not up is `OFF`, never a failure |
| `provides` | what it gives, in a few words: shown, not computed with |
| `requires` | what the machine must have: a fact of `brain doctor` (`docker`, `node`, `gpu`) or `env:NAME`. One missing keeps it out of Recommended; `brain profile` then shows its fallback when the stack is on, `unavailable` when it is off |
| `resources` | its estimated cost: `ram_mb`, `disk_mb`, `disk_gb`, `vram_gb` |
| `fallback` | what replaces it, in words; required unless `core` |
| `recommend_when` | for `profile: recommended` only, required there: clauses that must all hold (`docker`, `not wsl`, `memory_gb >= 7`); `[]` means always |

## `index`: the stack that indexes the code

At most one stack declares it: the one `brain index` uses ([code-index.md](code-index.md)).

| Key | Default | What it does |
|---|---|---|
| `index.api` | required | the address of its API |
| `index.container` | required | its container: the code is copied into it, and the resources view ties it to this stack |
| `index.store` | `/data/gitnexus/repos` | the folder of the copies in the container |
| `index.timeout` | `2400` | the seconds one analysis may take |
| `index.embeddings` | `true` | whether the analysis computes the embeddings too |

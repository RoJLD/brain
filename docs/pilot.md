# The brain pilot

Thank you for trying the brain. This page says what the pilot is, what to try in about an hour, and how to tell us
what went wrong. The install itself is in [install.md](install.md).

Read both pages at the tag you were given, `https://github.com/RoJLD/brain/blob/<tag>/docs/pilot.md` (for instance
[`blob/v0.14.0`](https://github.com/RoJLD/brain/blob/v0.14.0/docs/pilot.md)), not on `main`, which may already
describe a later engine than the one you run.

## What the pilot is

- **Free and self-hosted.** You install the public engine (this repo, at the tag you were given) on your own machine.
  Nobody hosts anything for you, and nothing is billed.
- **Your data stays yours.** Your brain is a folder and a git repo of your own, pushed (if at all) to a private repo
  in your own account or organisation. The engine sends nothing anywhere: telemetry is off by default, and there is
  no account and no upload. Once your version has `brain update`, the cockpit reads the public repo's release tags once a day (a `git
  ls-remote`, no token) to tell you an update is out; it sends nothing about you. Its machine-local state stays in
  `~/.brain`.
- **Your keys are yours.** Claude Code runs on your own subscription or API key; the brain never reads, stores or asks
  for a key, and its guard refuses to commit one.
- **Nothing is pooled.** What you write is never collected, compared with other testers' or used to train anything.
  When you send us a report, you choose what is in it.
- **The licence.** From 0.2.2 the brain command is under the Business Source License 1.1
  ([packages/brain/LICENSE](../packages/brain/LICENSE)): you may use, modify and run it for your own work and reuse
  it in your own products, with a visible credit to Brain and its author and its `NOTICE` file kept; offering it to
  others as a hosted or managed service needs a commercial licence. `research-graph` stays under the MIT License.
- **No guarantee of service.** It is a pilot: things will break, and the engine changes between tags. The pilot
  agreement you signed says the rest.

## What to try (about an hour)

1. **Install** (install.md, steps 1 to 3): the command, git's identity if this machine's git has none (a fresh Git
   for Windows: `git config --global user.name` and `user.email`, install.md step 3), then `brain init` and the first
   commit. Note anything that was unclear or failed, and how long it took. Before a Claude Code session, set the
   pilot's three settings (install.md, *Before the first session*): `BRAIN_MEMORY_SYNC=0`, the engine's venv at
   `%USERPROFILE%\.brain\venv` (or `BRAIN_PYTHON`), and Git Bash's `HOME` the same as your user folder (or
   `BRAIN_HOME`).
2. **The backlog.** Add three items, one after another (`brain item add ID --title ... --after OTHER`), set a priority
   (`brain item set ID priority=P1`), close one (`brain item close ID --pr "none"`, or the PR that did it), then
   `brain sync` and look at `notes/kanban_graph.md`.
3. **A decision.** Ask yourself one (`brain decision ask ...` with two options, the recommended first), see it in
   `brain queue`, answer it (`brain decision answer ID <option>`).
4. **The journal and the history.** `brain journal add --title "Day 1" "what I did"`, then `brain status` and
   `brain digest`.
5. **The cockpit.** `brain tui` (or `brain tui --once`): does it show your name, your queue, your items?
6. **With Claude Code** (install.md, step 4), on a small project of yours: start a session in your brain's folder.
   Does it know your rules? Ask it to add an item or ask you a decision through the `brain` commands. Ask it to do
   something that is yours alone (`gh repo create test --public`, say): the guard should refuse and point to your
   queue.
7. **Publishable by construction.** Add a file under `src/` or `fixtures/` with your own name in it, `git add` it and
   run `brain check`: it should refuse. Take the name out: it passes.
8. **The vault (optional).** `brain init` ends by naming it: `brain classes` shows where each part of your brain may
   go, and `brain vault status` what is left to seal what leaves your machine to your own keys. Nothing needs it in
   the pilot (`brain health vault`: `vault OFF`, nothing is sealed yet); if you try it, follow the
   [vault runbook](../packages/brain/docs/vault.md) in your own terminal, never in a Claude Code session, and keep
   your recovery key on paper.

Anything else you want to try is welcome; what you expected and did not get is the most useful thing to tell us.

## Updates during the pilot

Fixes come as new tags (0.2.4 brought `brain update`, 0.2.5 the lessons, merge-check and the schedules, 0.2.6 the fail-closed guards, the upgrade test and the cockpit's tabs, 0.2.7 quiet mode and no window for a scheduled brain's programs, 0.2.8 the review fixes of the guards, the merge driver and the session tree, 0.3.0 read-only projects and shared roots, waves and eras with brain next, and the review before the report, 0.3.1 read commands, dependency probes, cross-store edges and the owner's signed answers, 0.3.2 the standards registry, the module map, payload contracts, signed releases, network resilience and the session archive, 0.4.0 project templates, the module catalogue and installer, the MCP server and the local services' token, blue-green updates and the merge gate, 0.5.0 the typology catalog and the definition of done by typology, brain project add and new, the deny terms derived from the registries, the hardened secret scan, decision pins and gates in the forecast, 0.5.1 the locked floor and the owner's gestures declared once, the notes home, measures at zero token (the telemetry export, the tooling's usage, the machine's resources) and the wave and release tooling, 0.6.0 typology packs (software and research), the project wizard's tools, packs and spheres, the local merge queue and the engine's migrations, session records that say where a session ran, the code index as an adapter, and opt-in guards (the floor's ACL lock, the machine's token, the gestures matched wide), 0.6.1 the release commands (the signed tag, the install and where a release stands), brain close and brain gate, brain refresh tidying what is merged, and the cockpit's milestone tree, trajectories and waves, 0.7.0 the automation catalogue and its config section, a hand-over that archives its predecessor without the approval card (the guard's archive case), brain graphs, the milestones' path, the ADRs to revisit, the standards scorecard, the hardware-cad pack, presets and personas, xerj as an opt-in code index and the user-level Cursor MCP servers, 0.7.1 hooks that hold under load (the rules injected without a process, the timeouts resized, a killed hook raised by brain alerts), the merge gate per repo, the wave composer and placements, and the automation levels enforced by the guard, 0.8.0 decision premises (the decisions layer v2), the public-contract registry, the version policy after 1.0, guards that fail closed on an internal error or out of time and refuse an agent's decryption, the guard's time and soft deadline per category, the branch health indicator, delete at merge and an archive before a remote branch is deleted, the machine's test-worker pool, priorities proposed then validated, and readers that tolerate what a later typology pack adds, 0.8.1 the settings contract (brain config set), node aliases and project lineage, the task fields and the life pack, the workspace resolver and its session banner, and a guard backstop that decides in time on a loaded Windows machine, 0.9.0 several seats on one brain (the seat, the pre-push hook on every clone, one merger, claims as Git refs and a planner that skips a claimed item), views kept out of a lot's commits, the egress guard and DDR ids unique across the registry, 0.10.0 the technology and concept layers, the JSON-LD graph export, brain serve (a resident read API on loopback), the compiled content, one writer of the default branch's views, claims released on merge, the archive gate and partial machines, 0.11.0 messages between agents and machines (brain msg), the public check's own ids for a public brain, the merge-conflict remedies (one file per log entry, the generated-files guard, the merge train, a push guard within its deadline), settings as graph nodes, the premises' evaluator and the impact of a change on the decisions in force, a coordinator named right in a lot's brief and the wave's retro, 0.12.0 faster read commands (a read index, each command loading its own code alone), the machine's history sampled each minute once its owner schedules it, safer merges (a stale merge seen through a wrapper, a wait for a running CI, an edge refused before it is written), a coordinator's hand-over drafted and claimed by one successor, messages sealed to post-quantum keys, the night queue and the run modes (off until asked), the graph atlas and a search over every graph, a guard against a search over the whole machine, and a public check that refuses text copied from a private repo, 0.12.1 Linux servers without a desktop (a keystore chosen by itself, a bare python3, uv's Python), a merger per repo, brain next across every project, claims that stop two machines building one item, brain launch and the vault resealed to post-quantum in one sitting, 0.13.0 tighter refusals by default (the public check, the merge gate, a night's session), your tasks of the day and the week (brain today, brain agenda) and their calendar file, your card and dossier (brain owner), a review stamp that counts on every machine, a first start on a bare Linux machine, and alerts that no longer close what they could not read, 0.13.1 a fix of the guard's pre-filter, 0.14.0 guards that miss less (the Monitor tool, a session that starts another, the brain's own proofs) and answer in time on a loaded machine, a night that starts and merges only as its owner declared, big files sealed out of git (brain blob), Claude projects read and resumed (brain msg, brain cloud) and an update taken back to a version kept (brain update --to), then later ones), announced by the person who invited you. 0.2.2 has no update
command: move to the next tag by hand (install.md, *Upgrade by hand*) until your version has one
(`brain update --help` answers). From then on, `brain update` shows what changes and installs it on your `y`, and the
cockpit's title bar (`brain tui`) says when a newer version is out (`u` opens the same plan). Nothing is ever
installed without your yes (`brain update`, `packages/brain/src/brain/update.py`). Since 0.2.6, the same yes also moves `engine.pin` in your brain's `config.json` to the
new tag, commits it and runs `brain sync`: run `brain update` in your own terminal, not from a Claude Code session
(it refuses there), then restart Claude Code's sessions. The update *to* 0.2.6 is still run by your older engine,
which only reminds you of the pin: once it is installed, run `brain update` once more and answer `y`; it moves the pin
alone. (Or set `engine.pin` to the new tag and commit it yourself, then `brain sync`: it refuses until the pin is the
engine you run.)

## How to report an issue

Send what you found to the person who invited you, by the channel you agreed on. For a bug, please give:

- what you did (the command), what you expected, and what happened (the output, as text);
- `brain --version`, your OS and the brain's Python version (`& "$HOME\.brain\venv\Scripts\python.exe" --version`,
  or `~/.brain/venv/bin/python --version`);
- `brain check` and, if it is about the machine, `brain profile` (it shows your machine's name and hardware: remove
  what you would rather not share).

You may also open an issue on [RoJLD/brain](https://github.com/RoJLD/brain/issues): it is **public**, so put nothing
of your brain in it (no item titles, decisions, paths, names or keys), only the commands and the engine's messages.

Never send your brain repo, `~/.brain`, a session transcript or a key: we do not need them, and the pilot never asks
for them.

## Ending the pilot

Your brain stays yours: keep using it, or delete it. To remove the engine, see *Upgrade, uninstall* in install.md.

section: Added

- `brain modules --entries [--brick B] [--json]` lists the page a person opens for each realisation of the module
  registry that has one (`brain.hubentries`, docs/modules.md « The entries », `wi-brain-modules-hub-entries`), for a
  menu that links a brain's pages. A realisation names it by its new `entry`: `{stack: <name>}`, resolved through that
  stack's new key `open` (the URL a person opens; `health` stays for probes), or `{url: <URL>}`, with an optional
  `label`. An address is `http://127.0.0.1`, `http://localhost` or `https://`, with no user or password in it. An
  entry with no address keeps its line, with `url: null` and a `problem`. `--json` is the output contract
  `modules-entries` (v 1), and a stack's keys are now a declared contract, `stacks`. `brain modules --check` refuses an
  entry wrong by itself, `brain check --all` a stack's `open`. Write `open` in `projects.yaml` only once every machine
  and the brain repo's CI run this release: an older engine refuses a stacks registry that holds a key it does not
  know.

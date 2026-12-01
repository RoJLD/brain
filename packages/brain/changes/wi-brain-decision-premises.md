section: Added

- Decision premises (`wi-brain-decision-premises`, docs/premises.md): `brain decision premise add NODE`
  (`--rests-on ID [--kind K] [--holds V] [--since D]`, `--revisit-when ID --when W [--then T]`, `--affects ID
  --effect E [--via V]` from an ADR, `--assume STATEMENT [--slug S] [--class C] [--check v1:...] [--review-by D]`:
  an Assumption node `asm-<project>-<slug>`, made once and shared), `brain decision premise list [NODE] [--json]`,
  `brain decision premise rm NODE ID [--type T]`, `brain decision premises NODE [--json]` (what a node rests on,
  what would reopen it, what it affects, and the reverse; `--json` keys `v` 1) and `brain adr new --rests-on
  ID[=HOLDS] --revisit-when ID=WHEN`, checked before the log is written. Any node that carries a choice may carry
  them; the edges go to `edges/decisions.yaml`, the Assumptions to `nodes/assumptions.yaml`. A write is strict, a
  read tolerant. `brain check` warns of the one-way-door ADRs that rest on no premise, and `brain adr target` names
  each one (`decision.premise-missing`). `brain init` writes the decisions layer v2; a store made before reads as
  one with no premise, and a write says the way (`research_graph layers upgrade decisions`).
- `brain item link` and `brain item unlink`: a premise edge neither takes a node pair's one edge nor is removed by
  `unlink`; removing a layer file's last edge no longer fails (« the edit would change more than the target
  node »).

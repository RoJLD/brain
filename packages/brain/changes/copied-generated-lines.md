section: Fixes

- `brain check --public --history` no longer reports the engine's own generated lines as text copied from a private
  repo: the banner of a README (`brain docs render`), the legend and the domain table's head of a `FEATURES.md`
  (`brain features render`). The first push of a generated file to a public repo was refused when a private repo of the
  registry had one too. Only a line that is exactly one of them is left out, and only from the `copied` check.

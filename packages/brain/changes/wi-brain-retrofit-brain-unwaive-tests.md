section: Fixes

- A test that runs a file by its path is linked without a waiver (`wi-brain-retrofit-brain-unwaive-tests`): a file a
  CodeRef names that is no unit of the audit (a script under `docs/`, a saved workflow's JavaScript) takes the tests
  named after it or that run it, so the node `implemented_by` that CodeRef is `tested_by` them and `test.links` no
  longer flags them. A module loaded from its path (`spec_from_file_location`) counts as run, as `runpy` did, and a
  `.js`, `.mjs` or `.cjs` path counts as a script's. A JavaScript or TypeScript file of a test folder that is not
  named as a test and declares no `it(` or `test(` case is a helper (a harness), no longer a test module that
  `test.links` asks a node to be `tested_by`.

section: Changes

- The version policy after 1.0 (ROAD-5, docs/release.md « After 1.0 »): from a tag 1.0.0 on, an additive change is a
  minor and a change that breaks a brain a major. `release_check.py` refuses a patch whose registered schemas changed
  at all (an optional key, a node type, a new format) and a patch or a minor with a schema that narrows (told by
  brain.schemadiff, `brain schema diff`'s comparison; a template `brain init` writes once by its lines; what cannot
  be compared errs towards a major) or an Upgrade step beyond the standard ones. Before 1.0 nothing changes; CI's
  `release-check` job installs PyYAML (`wi-brain-release-policy-after-1-0`).

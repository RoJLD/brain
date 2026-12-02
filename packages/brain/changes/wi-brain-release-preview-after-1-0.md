section: Changes

- The release preview (`release_check.py --preview`, CI's `release-preview` job) and the release forecast of
  `brain next` and `brain wave check` judge by docs/release.md « After 1.0 » from a tag 1.0.0 on: a registered schema
  that only adds makes the next release a minor, one that narrows or an Upgrade step beyond the standard ones a major
  (the JSON's `kind` `major`, its key `major`, each schema reason's `narrows`). Before 1.0 their output is unchanged
  (`wi-brain-release-preview-after-1-0`).

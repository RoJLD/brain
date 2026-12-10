section: Added

- The generated guard (`wi-brain-generated-files-guard`, brain.generatedguard, check `generated:views`): under
  config.json `guards.generated` true (off by default), a session's git commit (or `SUB --continue`) in a checkout of
  a registry project's root is refused when it adds or changes a file the views' one writer writes: a view as `brain
  views` reads one, or a file the new key `views.paths` declares (globs from the root, such as `AGENTS.md` and
  `.agents/`). A carried store file, a fixture, a deletion, a file recorded as the default branch (or a merge or pick
  in progress) holds it and the writer's `chore/views-` branch pass; `BRAIN_GUARD_ALLOW=generated` lifts it, the
  owner's alone. `brain views`, `--unstage`, `--reset` and the gate take the declared paths as views too, and no
  longer take a file under a test fixtures folder for one (docs/guards.md, « The generated guard »; docs/views.md).

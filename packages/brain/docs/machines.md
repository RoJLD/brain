# The machines a read project declares

A project the brain only reads (`access: read` in the registry) may keep a file that describes its machines: a
cluster's nodes, a rack's servers. `brain machines` gives them as one versioned document, `machines/v1`, so that a map,
a cockpit or a placement reads the list where it is kept instead of typing it again (`brain.machines`,
`wi-brain-inventory-providers`; the schema is `brain/schemas/machines.schema.json`, the contract `machines` of
`brain contracts`).

```bash
brain machines pin orchard --from ~/clones/lab --ref v2.3   # read the file at a commit, keep the closed list of it
brain machines                                              # each provider, then its machines, one line each
brain machines --json                                       # the machines/v1 document
```

Everything in it is **declared** by the project. No machine is reached, nothing is measured, and no state is told: a
machine that is on, asleep or gone reads the same. This machine's own facts stay `brain doctor`'s, whose `inventory`
line says each provider, and whose `--json` names the machines they give, this one counted once (its
`hosts.<name>.aliases` are its other names in a project's file).

## The configuration

The engine names no project and guesses no field. `config.json` `inventory.providers` says it, by provider id:

```json
"inventory": {"providers": {"orchard": {
  "project": "lab",
  "file": "site/machines.yaml",
  "nodes": "machines",
  "versions": [3],
  "fields": {
    "aliases": "other_names",
    "family": "kind",
    "roles": ["job", "extra_jobs"],
    "model": "box.make",
    "cpu": {"model": "box.cpu", "cores": ["box.threads", "box.vcpu"]},
    "memory": {"total": "box.ram", "unit": "GiB"},
    "gpus": {"each": "box.card", "vendor": "maker", "name": "name", "vram": "vram", "unit": "GiB"},
    "disks": {"total": "box.disks[].size", "unit": "GB"},
    "platform": {"os": "system.name", "distro": "system.flavour", "version": "system.version"},
    "lifecycle": "stage",
    "zone": "area",
    "target": {"name": "plan.name", "when": "plan.when", "roles": "plan.jobs"}
  },
  "remote": {"wake": "power.afar", "shutdown": [["power.afar", "power.stop"]]}
}}}
```

- **`project`, `file`**: an `access: read` project of the registry, by its name, and the YAML file's path in its
  repository.
- **`nodes`** (default `nodes`): the dotted path of the machines, a mapping by name or a list; in a list, **`key`**
  (default `name`) is the field that holds a machine's name.
- **`versions`**: the file's versions this provider reads (at **`version_path`**, default `version`), compared with
  the text the file writes: `"3.10"` is not `3.1`. A pin of another is refused, so a file that changes its meaning is
  never read by the old mapping.
- **`fields`**: the closed list's names on the left, dotted paths in the machine on the right. Given several paths,
  `aliases`, `roles` (`target`'s too) and `disks` join them all; any other field takes the first that declares
  something: a value left empty declares nothing, and one the mapping cannot read gives way to a later path's.
  `disks[]` walks a list (one disk written alone counts too); a disk whose size goes by one of two names
  (`disks[].size`, `disks[].capacity`) is one disk, and what its other name holds is counted in `dropped` unless it is
  the same size. A number that a path gives several times, the sizes of four modules or the threads of two processors,
  is counted too and not given: the engine adds nothing up.
  `gpus.each` is the card or the list of them, its other paths start from a card, and a card written as a text is its
  name; `none`, `no`, `false` or `n/a` say that there is none, as the card itself or as its name. What the file holds
  and the mapping cannot read is counted in `dropped`, never one less in silence: a disk or a card from which nothing
  is read, a part written as a text where the mapping goes further (`system: ubuntu 24.04` for `system.flavour`). A size
  gives the `unit` of the file's numbers. A field left out reads as nothing declared.
- **`remote`**: what proves that a verb can be asked from afar: a path that must hold, or a list of alternatives, each a
  path or a list of paths that must all hold. `true`, a number other than 0, a mapping with a value that is neither
  empty nor false and that does not say `enabled: false`, or one of the words `true`, `yes`, `on`, `1` and `enabled`
  hold; any other word (`disabled`, `unknown`) proves nothing. Only whether they hold is read, never what they say.
  The verbs are `wake` and `shutdown`; cutting the power is not one.

`brain config --check` and the pin refuse a size without its unit, an id that is no file name and a path named after
what must not be read (below). A change of the mapping takes effect at the next pin, which says the fields that no
machine of the file declares (a path mistyped, or a field the project renamed) and how many keys the file writes twice
in one mapping, where YAML keeps the last.

`inventory.providers` is a key this engine adds to `config.json`: an older engine notes it and goes on, and refuses it in
strict mode (a CI that checks the file). Write it once every engine that checks that file knows it.

## The pin

`brain machines pin` uses the one door to a read project's files ([graphs.md](graphs.md), « A read project's
registries »; `brain.atlaspin`): `git show <commit>:<path>` in a local clone, never a checkout, never a write there, a
file past 4 MiB or an alias bomb refused. It writes one machine-local copy, `$BRAIN_HOME/inventory/<provider>.json`,
atomically. A refused pin exits 1 and keeps the copy already there. The copy holds the closed list only: **the file
itself is never copied**, nor its path, nor where it was read from.

What it declares is as old as `pinned.committed`, when the project wrote that commit; `pinned.at` says when it was read.
An old commit pinned today is old: a reader shows the age, and decides when it is too old.

## The closed list

| Key | What | Nothing declared |
|---|---|---|
| `name` | its name in the project | the machine is left out |
| `provider` | the provider that gives it | - |
| `aliases` | the other names of the same machine, what a reader joins on | `[]` |
| `family` | the project's own word | `null` |
| `roles` | what it is for, the main role first | `[]` |
| `model` | the make and model of its chassis | `null` |
| `inventory.cpu` | `model`, `cores` (logical processors) | `null` each |
| `inventory.memory` | `total_bytes` | `null` |
| `inventory.gpus` | `vendor`, `name`, `vram_bytes` each | `[]` |
| `inventory.platform` | `os`, `distro`, `version`, `arch` | `null` each |
| `disks` | `total_bytes` each | `[]` |
| `lifecycle` | the project's own word (`staging`, say) | `null` |
| `zone` | its zone of trust, the project's own word | `null` |
| `target` | what is planned for it: `name`, `when`, `roles`, `platform` | `null` |
| `remote` | `wake`, `shutdown`: what the project says can be asked of it | `[]` |

`inventory` and the keys under it are the status document's (`brain doctor --json`, [formats.md](formats.md), « Out:
the status document »), so a reader of one reads the other. `null` and `[]` say that the project declares nothing. They
never say that there is nothing, and a reader does not draw them as such.

**Never in it: an address, a MAC, a serial number, a port, a token, an account or a path.** Three rules hold that, each
without the others:

1. **The list is built, not filtered.** `brain.machines.closed` makes each machine from the names above and reads
   nothing else, at the pin and again when the copy is read: a key the project adds, or one written into a copy by
   hand, cannot come out. The schema is closed too, so adding a key changes the contract and needs a decision here.
2. **A text that looks like one is dropped, whatever its field** (`brain.machinetext`): an IPv4, IPv6 or MAC address
   whatever cuts it or is glued to it (`enx02005e100001`, `192[.]0[.]2[.]17`), a name with its domain, a path or a URL, a
   long number, a token by the turns its letters and digits take, a value introduced by a common label in English or
   French (`port 22`, `user ada`, `numéro de série QX7`), any character that is no Latin letter, digit or plain
   punctuation, and any text past 80 characters. A slash passes only where it is no path: `GNU/Linux` and `AMD/ATI`
   anywhere; in `model`, `cpu.model` and `gpus`, `A / B`, two model numbers or counts (`6800/6900`, `8C/16T`) and the
   names a card or a processor goes by (`Xeon E3-1200 v2/3rd Gen Core processor`). A revision (`6.8.0-45`,
   `24.7.10_2`), a build after its version (`14.4.1 (23E224)`) and a kernel (`5.14.0-427.el9.x86_64`) pass in a version
   and in a system's name.
3. **A mapping to a path named after one is refused** (`hardware.serial`, `net.macAddress`, `box.service_tag`), the
   machines' own list and `key` included (`nodes: by_serial`): a serial number shorter than 16 characters reads like any
   other word, and its text alone does not give it away.

The rule errs on the side of dropping: a model written `A.Standard.B2` or `m5.large` reads like a host name, the version
`24.10.0.2` like an address, the role `login node` like an account (`login-node` passes): all are dropped. What is
dropped is counted by field under the provider's `dropped`, never shown, so **a reader never draws a fact as absent
when `dropped` counts its field**. An entry of the file without a usable name counts under `name`, `aliases` and `roles`
keep their first 64 items, and no refusal quotes the file.

What it does not catch, so that nobody counts on it: a serial number shorter than 16 characters in a field that is
mapped, such as a model; one token in ten when it is all small letters and digits that seldom take turns; an account
or a short token joined to its label by a dash or an underscore (`login-ada` reads like the role `login-node`); a
port, an account or a password said without its label, or under a rare one; a serial number that is a word and one
digit after its label (`serial-console-1` is a machine); the first three numbers of a public
address (`203.0.113` reads like a version). The mapping names the fields that are read: choosing them is the review.

**A number and a key are read as the file writes them**: the version `24.10` stays `24.10`, and a machine may be called
`no`. A merge (`<<`) reads the same whatever the YAML library installed: the mapping's own keys win, then the first of a
list, and the later of two `<<`.

**One name, one machine.** In a provider, a name given twice keeps its first machine (twice in one YAML mapping, YAML
itself keeps the last, and the pin says how many); an alias that is another machine's name, or that two machines claim,
is left out, so a join never makes two machines one. Names are compared without their case. The document does not join
two providers, nor this machine with its name elsewhere: the reader does, by `aliases` and by what it knows itself.

## The document

```json
{"v": 1, "format": "machines/v1",
 "providers": [{"id": "orchard", "project": "lab", "state": "pinned", "reason": "",
                "pinned": {"ref": "4b825dc6...", "committed": "2026-12-16T18:00:00Z", "at": "2026-12-17T09:00:00Z"},
                "machines": 2, "dropped": {"model": 1}}],
 "nodes": [{"name": "pear", "provider": "orchard", "aliases": ["old-pear"], "family": "compute", "...": "..."}]}
```

A provider's `state` is `pinned` (its machines follow), `unpinned` (never pinned on this machine) or `unreadable` (its
configuration or its copy is refused), with the `reason`. The last two give no machine, which is never the same as a
project that has none (`pinned`, 0 machines): a reader says which. The command exits 0 in every one of these cases. It
exits 1 and prints no document when `config.json` itself cannot be read, since what it declares is then unknown.

A reader ignores a key it does not know and refuses a higher `v`. An additive key keeps `v` 1; a rename, a removal, a
retype, a new state or a new verb is `v` 2. `tests/fixtures/formats/machines/v1/` holds two documents to test against.

The names of the machines are the project's and are internal: a reader that publishes keeps counts, never names.

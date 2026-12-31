"""A personal brain's configuration, ``config.json``: the contract between the brain engine and the private repo of a
person or a team (wi-brain-personal-brain).

``brain config [--json]`` shows it resolved, ``brain config --keys`` lists what it may hold (the descriptions of
``schemas/config.schema.json``, the one source) and ``brain config --check`` checks it; ``brain check --all`` checks
it too. The schema is validated by brain.schema's validator, then what a schema cannot say: every path it declares
exists, and its owner is the owner its graph stores declare in ``schema.yaml``.

The file sits at the personal brain's root, next to the registry, and is found the same way (brain.projects):
``$BRAIN_CONFIG`` names it, else ``config.json`` in the places of :func:`brain.paths.bases`: ``$CLAUDE_BRAIN_DIR``,
``$BRAIN_PERSONAL``, the repo acted on, the machine's pointer ``<BRAIN_HOME>/personal.json`` (the installer writes
it), then a checkout that still holds this package. A brain without one runs on :data:`DEFAULTS`, its
owner read from its main graph store. Loading never fails: an unreadable file is reported by :func:`check` and the
defaults apply, so a bad file never stops another command. The one exception is where a leak is possible:
:func:`unexpected` says why the public and secrets guards cannot trust the configuration, and they then refuse every
git commit and git push (COMPAT-4).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from . import graph, paths, projects, schema

FILE = "config.json"
DEFAULTS = {"registry": "projects.yaml", "rules": [], "memory": "memory", "records": "records", "source": "source"}
PATH_KEYS = ("registry", "memory", "records", "source")   # declared paths that must exist (and each of rules)
DENY = ("people", "users", "hosts", "repos", "paths")
# public's keys the public checks read, and their type (config.schema.json): another type is unexpected (COMPAT-4)
PUBLIC_KEYS = {"repos": list, "deny": dict, "allow": dict, "patterns": dict, "refuse": dict, "deny_from_tree": bool, "message_guard": bool,
               "derive": list, "public_names": dict, "published_from": list}
NO_OWNER = "the owner"
# The names of the Claude rendering (adapters.claude) when config.json gives none: the engine's own, no person's.
CLAUDE = {"marketplace": "brain", "plugin": "brain-core", "source": ""}


@dataclass
class Config:
    file: Path | None            # None: no config.json, the defaults
    root: Path                   # the personal brain's root: the file's folder, else the repo acted on
    data: dict = field(default_factory=dict)
    error: str = ""              # why the file could not be read (check() reports it)
    repeated: list[str] = field(default_factory=list)   # the keys written twice in one object (check() reports them)

    def get(self, key: str):
        return self.data.get(key, DEFAULTS.get(key))

    def path(self, key: str) -> Path:
        return self.root / self.get(key)


def config_file(root: Path | None = None) -> Path | None:
    env = os.environ.get("BRAIN_CONFIG")
    if env:
        return Path(env).expanduser()
    for base in paths.bases(root):
        if (base / FILE).is_file():
            return base / FILE
    return None


def load(root: Path | None = None) -> Config:
    f = config_file(root)
    if not f or not f.is_file():
        return Config(None, Path(root or os.getcwd()).resolve(), error=f"{f} not found" if f else "")
    return _read(f)


def own(root: Path) -> Config | None:
    """The config.json of the checkout at ``root`` itself, None when it holds none. :func:`load` looks in
    ``$BRAIN_PERSONAL`` before the repo acted on: from another checkout of the brain (a linked worktree) it returns
    the main checkout's, which the render took for another brain's, dropping every hook this one turns on
    (wi-brain-captured-no-merge-scope)."""
    cfg = load(root)
    if cfg.file is not None and cfg.root.resolve() == Path(root).resolve():
        return cfg
    f = Path(root) / FILE
    return _read(f) if f.is_file() else None


def here(root: Path | None = None) -> Config:
    """:func:`load`'s config, but in another checkout of that same brain (a linked worktree) the one it holds itself
    (:func:`own`). For what is read or written in that checkout; never for a guard, whose floor is the personal
    brain's. Another repo's config.json is never taken for a brain's."""
    cfg = load(root)
    if root is None or cfg.file is None or cfg.root.resolve() == Path(root).resolve():
        return cfg
    main = paths.main_checkout(root)
    if main is None or main != paths.main_checkout(cfg.root):
        return cfg
    return own(root) or cfg


def anchored(cfg: Config | None = None) -> Config | None:
    """The config.json found as if ``$BRAIN_CONFIG`` were unset (:func:`brain.paths.bases`), when ``$BRAIN_CONFIG``
    names another file: the guard holds the floor of both (brain.floor.effective), so that a process started with
    BRAIN_CONFIG pointing at a file a session wrote (a worktree's config.json) never runs with a lower floor
    (wi-brain-floor-watched-vars). None when BRAIN_CONFIG is unset, names that same file, or no other is found
    (:func:`base_file` tells the last two apart)."""
    if not os.environ.get("BRAIN_CONFIG"):
        return None
    f = base_file()
    if f is None:
        return None
    cfg = cfg if cfg is not None else load()
    try:
        if cfg.file is not None and cfg.file.resolve() == f.resolve():
            return None
    except OSError:
        pass
    return _read(f)


def base_file() -> Path | None:
    """The config.json found as if ``$BRAIN_CONFIG`` were unset: the first place of :func:`brain.paths.bases` that
    holds one, None when none does."""
    return next((b / FILE for b in paths.bases() if (b / FILE).is_file()), None)


def _read(f: Path) -> Config:
    repeated: list[str] = []

    def pairs(found: list[tuple[str, object]]) -> dict:
        out = dict(found)
        if len(out) < len(found):
            keys = [k for k, _ in found]
            repeated.extend(k for k in out if keys.count(k) > 1)
        return out
    try:   # a BOM, as Windows PowerShell 5.1 writes, is read
        data = json.loads(f.read_text(encoding="utf-8-sig"), object_pairs_hook=pairs)
    except (OSError, ValueError) as exc:
        return Config(f, f.parent.resolve(), error=f"{f.name}: not readable JSON ({exc})")
    if not isinstance(data, dict):
        return Config(f, f.parent.resolve(), error=f"{f.name}: an object, got {type(data).__name__}")
    return _upcast(Config(f, f.parent.resolve(), data, repeated=repeated))


def _upcast(cfg: Config) -> Config:
    """A config.json at a ``v`` below the engine's, seen as this engine reads it (brain.migrations): its pending
    steps run on the data in memory, never on the file (``brain migrate --apply`` writes it); one the steps do not
    reach is an error, which the guards read as a configuration they cannot trust (fail closed)."""
    v = cfg.data.get("v")
    if not isinstance(v, int) or isinstance(v, bool) or v < 1:   # not a version: brain config --check says so
        return cfg
    from . import migrations
    fmt = migrations.BY_ID["config"]
    if v >= fmt.known():
        return cfg
    data, reached, behind = migrations.upcast(fmt, {k: x for k, x in cfg.data.items() if k != "v"}, v)
    if behind:
        cfg.error = f"{FILE} {behind}"
        return cfg
    if reached != v:
        cfg.data = {**data, "v": reached}
    return cfg


def unexpected(cfg: Config | None = None) -> str:
    """Why the public and secrets guards cannot trust the configuration, with its fix; "" when they can (COMPAT-4,
    wi-brain-guards-fail-closed). Unexpected is: ``$BRAIN_CONFIG`` naming no file; config.json unreadable or not an
    object; ``public`` not an object, or one of :data:`PUBLIC_KEYS` of another type; a ``v`` that is not a whole
    number or is above the one this engine knows; or no config.json found although
    ``$BRAIN_PERSONAL`` or the pointer <BRAIN_HOME>/personal.json names a personal brain (every brain init writes one).
    An unknown key is never unexpected: a newer brain's is kept (tolerant reader)."""
    cfg = cfg or load()
    if cfg.error and os.environ.get("BRAIN_CONFIG") and cfg.file is None:
        return f"BRAIN_CONFIG names {cfg.error}: point it at the personal brain's config.json, or unset it"
    if cfg.error and cfg.file is not None:
        return f"{cfg.error}: fix {cfg.file} (brain config --check shows what is wrong)"
    if cfg.file is None:
        named = paths.personal_root()
        if named is None:
            return ""
        by = "BRAIN_PERSONAL" if os.environ.get("BRAIN_PERSONAL") else str(paths.personal_file())
        where = "does not exist" if not named.is_dir() else f"holds no {FILE}"
        return (f"{by} names the personal brain {named}, which {where}: point it at the personal brain's main checkout "
                "(rerun the installer: install.ps1 -Apply), or set BRAIN_PERSONAL")
    pub = cfg.data.get("public")
    if "public" in cfg.data and not isinstance(pub, dict):
        return (f"{FILE}: public is a {type(pub).__name__}, not an object: fix {cfg.file} "
                "(brain config --keys lists public's keys)")
    for key, kind in PUBLIC_KEYS.items():   # a known key of another type reads as nothing: no repo is public
        if pub and key in pub and not isinstance(pub[key], kind):
            want = {list: "a list", bool: "true or false"}.get(kind, "an object")
            return f"{FILE}: public.{key} is a {type(pub[key]).__name__}, not {want}: fix {cfg.file} (brain config --check)"
    if deny_from_tree(cfg):   # the generated deny list must be whole, or the guards refuse (fail closed)
        from . import scopes
        why = scopes.deny_unexpected(cfg)
        if why:
            return why
    from . import denylist
    try:   # a derivation that fails would leave the registries' names out of the deny list: refuse (fail closed)
        denylist.terms(cfg)
    except Exception as exc:  # noqa: BLE001 - any failure to derive is a reason to refuse, said as one
        return (f"the deny terms could not be derived from the registries ({type(exc).__name__}: {exc}): fix it "
                "(brain check --all), or narrow config.json public.derive")
    v = cfg.data.get("v")
    if v is not None and (isinstance(v, bool) or not isinstance(v, int)):
        return f"{FILE}: v is {v!r}, not a whole number: fix {cfg.file} (brain config --check)"
    try:
        return schema.newer(FILE, v, schema.known_v("config"))
    except (OSError, ValueError, KeyError) as exc:   # the engine's own schema is broken: brain update reinstalls it
        return f"the engine's config.schema.json cannot be read ({exc}): brain update"


def store_owners(cfg: Config) -> dict[str, str]:
    """{store: owner} for the graph stores of the projects whose root is the brain's root (its own stores)."""
    out = {}
    for store in projects.for_root(cfg.root).stores:
        f = store / "schema.yaml"
        if f.is_file():
            data = graph.load_yaml_file(f) or {}
            if isinstance(data, dict) and data.get("owner"):
                out[store.relative_to(cfg.root).as_posix() if store.is_relative_to(cfg.root) else str(store)] = \
                    str(data["owner"])
    return out


def owner(cfg: Config) -> str:
    """Who decides for the brain: identity.owner, else the owner its first store declares, else 'the owner'."""
    ident = cfg.data.get("identity")
    if isinstance(ident, dict) and isinstance(ident.get("owner"), str) and ident["owner"]:
        return ident["owner"]
    return next(iter(store_owners(cfg).values()), NO_OWNER)


def owner_of(root: Path | None = None) -> str:
    """The owner of the brain the command runs from (:func:`owner` of its config.json): the name its views, help
    texts and defaults give to whoever decides ("waiting on <owner>", ``--by``, the rules' "<owner> decides")."""
    return owner(load(root))


def display_name(cfg: Config) -> str:
    """The name the views show for the owner (wi-brain-owner-label, UX-16): identity.display_name, else
    :func:`owner`. ``owner`` stays the id ``--by`` writes and the stores declare: a record never changes for display."""
    ident = cfg.data.get("identity")
    if isinstance(ident, dict) and isinstance(ident.get("display_name"), str) and ident["display_name"].strip():
        return ident["display_name"].strip()
    return owner(cfg)


def name_of(root: Path | None = None) -> str:
    """:func:`display_name` of the brain the command runs from: the name in titles, help texts and confirmations
    (:data:`NO_OWNER` when neither identity nor a store names anyone)."""
    return display_name(load(root))


def rules_files(cfg: Config) -> list[Path]:
    """The owner's rules for every project (config.json ``rules``), as paths."""
    rules = cfg.get("rules")
    return [cfg.root / r for r in rules if isinstance(r, str) and r] if isinstance(rules, list) else []


# The model of each agent role (brief.agent_models, wi-brain-review-model-routing): the verifiers and skeptics on the
# smaller model; the review lenses and the fix agent on the session's until a comparison on the same diffs moves them.
AGENT_MODELS = {"verify": "sonnet"}


def agent_models(cfg: Config | None) -> dict[str, str]:
    """{role: model alias}: config.json ``brief.agent_models`` over :data:`AGENT_MODELS`; a null value drops the role
    (it inherits the session's model)."""
    brief = cfg.data.get("brief") if cfg is not None and isinstance(cfg.data.get("brief"), dict) else {}
    given = brief.get("agent_models") if isinstance(brief.get("agent_models"), dict) else {}
    merged = {**AGENT_MODELS, **given}
    return {str(k): str(v) for k, v in merged.items() if isinstance(v, str) and v}


def claude(cfg: Config) -> dict[str, str]:
    """adapters.claude, each name defaulting to :data:`CLAUDE`: the marketplace, the core plugin (its guards and hooks
    sign with its name) and the marketplace's source repo on GitHub."""
    adapters = cfg.data.get("adapters") if isinstance(cfg.data.get("adapters"), dict) else {}
    given = adapters.get("claude") if isinstance(adapters.get("claude"), dict) else {}
    return {k: str(given.get(k) or v) for k, v in CLAUDE.items()}


def message_guard(cfg: Config) -> bool:
    """public.message_guard: the owner's opt-in to the guard on the texts written to a public repo (public:message)."""
    pub = cfg.data.get("public")
    return isinstance(pub, dict) and pub.get("message_guard") is True


def deny_from_tree(cfg: Config) -> bool:
    """public.deny_from_tree: the owner's opt-in to a public.deny.repos generated from the scope tree."""
    pub = cfg.data.get("public")
    return isinstance(pub, dict) and pub.get("deny_from_tree") is True


def deny_terms(cfg: Config) -> list[tuple[str, str]]:
    """(category, term) for each term of public.deny, in DENY's order; with public.deny_from_tree, the repos gain
    the private projects of the scope tree and their repos (brain.scopes.private_terms), after the hand list; then
    each category gains the terms derived from the brain's registries (brain.denylist, public.derive), none twice."""
    deny = (cfg.data.get("public") or {}).get("deny") if isinstance(cfg.data.get("public"), dict) else None
    deny = deny if isinstance(deny, dict) else {}
    terms = [(cat, t) for cat in DENY for t in deny.get(cat) or [] if isinstance(t, str) and t]
    terms = _with_tree_terms(cfg, terms) if deny_from_tree(cfg) else terms
    return _with_derived(cfg, terms)


def _with_derived(cfg: Config, terms: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """``terms`` with brain.denylist's after each category's own, none twice whatever its case or category. A
    derivation that fails adds nothing here: :func:`unexpected` names it, and the guards refuse (fail closed)."""
    from . import denylist
    try:
        derived = denylist.terms(cfg)
    except Exception:   # noqa: BLE001 - unexpected() says why
        return terms
    seen = {t.lower() for _, t in terms}
    out = []
    for cat in DENY:
        out += [(c, t) for c, t in terms if c == cat]
        for c, t in derived:
            if c == cat and t.lower() not in seen:
                seen.add(t.lower())
                out.append((c, t))
    return out


def _with_tree_terms(cfg: Config, terms: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """``terms`` with the scope tree's private projects and repos after the hand list's repos, none twice."""
    from . import scopes
    hand = {t.lower() for cat, t in terms if cat == "repos"}
    at = max((i + 1 for i, (cat, _) in enumerate(terms) if DENY.index(cat) <= DENY.index("repos")), default=0)
    return terms[:at] + [("repos", t) for t in scopes.private_terms(cfg) if t.lower() not in hand] + terms[at:]


def _derive_sources(cfg: Config) -> tuple[str, ...]:
    from . import denylist
    return denylist.sources(cfg)


def _public_names(cfg: Config) -> dict[str, str]:
    from . import denylist
    return denylist.public_names(cfg)


def allowed(cfg: Config) -> dict[str, str]:
    """public.allow: {glob: reason}, the files where a denied term is expected."""
    pub = cfg.data.get("public")
    allow = pub.get("allow") if isinstance(pub, dict) else None
    return {str(k): str(v) for k, v in allow.items()} if isinstance(allow, dict) else {}


def check(root: Path | None = None) -> list[str]:
    """What is wrong in config.json: unreadable, the schema (brain.schema's validator), a declared path that does not
    exist, an owner other than its stores', the probes, the typologies and the automation levels (brain.automation.check:
    a floor gesture above manual). [] when there is no file (the defaults apply)."""
    return check_config(load(root))


def check_config(cfg: Config, notes: list[str] | None = None) -> list[str]:
    """:func:`check` of a configuration already loaded, or built in memory (brain.configset checks config.json as a
    change would leave it, before writing it); ``notes`` collects the read mode's notes instead of printing them."""
    if cfg.error:
        return [cfg.error] if cfg.file else []
    if cfg.file is None:
        return []
    # read mode outside CI: a newer brain's key is noted and kept; a newer v is refused in both modes
    found, unknown = schema.validate("config", cfg.data, schema.mode())
    errors = [e.replace("config", FILE, 1) for e in found]
    for u in unknown:
        schema.tolerate(u.replace("config", FILE, 1), strict=False, notes=notes)
    errors += repeated_errors(cfg, notes)
    errors += _path_errors(cfg)
    ident = cfg.data.get("identity")
    if isinstance(ident, dict) and isinstance(ident.get("owner"), str):
        for store, who in store_owners(cfg).items():
            if who != ident["owner"]:
                errors.append(f"{FILE}: identity.owner {ident['owner']!r}, but {store}/schema.yaml says owner: {who}")
    # what the schema cannot say of a probe: each kind's keys, durations, the program
    from . import automation, depprobes, launch, machines, runmodes, typologies
    errors += depprobes.check(cfg)
    errors += launch.check(cfg)   # the machines' recipes: the projects and the install commands they name
    errors += machines.check(cfg)   # an inventory provider's id, its units, a path named after an address or a key
    errors += typologies.check(cfg)   # a brain's labels and own ids of the typology catalog
    errors += automation.check(cfg)   # the automation levels: the floor, an id or level this engine does not know
    errors += runmodes.check(cfg)   # a run mode's session cap above the usage guard's
    return errors


def repeated_errors(cfg: Config, notes: list[str] | None = None) -> list[str]:
    """The keys config.json writes twice in one object: an error in strict mode, a note in read mode."""
    return [e for k in cfg.repeated for e in schema.tolerate(f"{FILE}: the key {k!r} is {schema.REPEATED}",
                                                             notes=notes, hint="a note here;")]


def _path_errors(cfg: Config) -> list[str]:
    """The paths config.json declares that do not exist: :data:`PATH_KEYS`, each of rules, engine.installer."""
    errors = []
    for key in PATH_KEYS:
        if key in cfg.data and isinstance(cfg.data[key], str) and not cfg.path(key).exists():
            errors.append(f"{FILE}: {key} {cfg.data[key]!r} does not exist")
    rules = cfg.data.get("rules")
    for rule in rules if isinstance(rules, list) else []:
        if isinstance(rule, str) and not (cfg.root / rule).is_file():
            errors.append(f"{FILE}: rules {rule!r} does not exist")
    engine = cfg.data.get("engine")
    installer = engine.get("installer") if isinstance(engine, dict) else None
    if isinstance(installer, str) and installer and not (cfg.root / installer).is_file():
        errors.append(f"{FILE}: engine.installer {installer!r} does not exist")
    return errors


def describe(cfg: Config) -> dict:
    """The configuration resolved, with stable keys: what brain config prints."""
    ident = cfg.data.get("identity") if isinstance(cfg.data.get("identity"), dict) else {}
    terms = deny_terms(cfg)
    pub = cfg.data.get("public") if isinstance(cfg.data.get("public"), dict) else {}
    return {"file": str(cfg.file) if cfg.file else None, "root": str(cfg.root), "v": cfg.data.get("v"),
            "owner": owner(cfg), "display_name": display_name(cfg), "kind": ident.get("kind", "person"),
            "tenant": ident.get("tenant"),
            "registry": cfg.get("registry"), "rules": list(cfg.get("rules") or []), "memory": cfg.get("memory"),
            "records": cfg.get("records"), "source": cfg.get("source"), "engine": cfg.data.get("engine"),
            "claude": claude(cfg), "public_repos": list(pub.get("repos") or []),
            "personal": str(paths.personal_root()) if paths.personal_root() else None,
            "deny": {cat: sum(1 for c, _ in terms if c == cat) for cat in DENY}, "deny_from_tree": deny_from_tree(cfg),
            "derive": list(_derive_sources(cfg)), "public_names": sorted(_public_names(cfg)),
            "allow": sorted(allowed(cfg)), "secrets": sorted(cfg.data.get("secrets") or {})}


def entries() -> list[tuple[str, dict]]:
    """(key, its schema, a $ref resolved) for every key of the schema, nested ones dotted, in the schema's order: the
    registry behind brain config --keys and brain config list (brain.configset)."""
    root = schema.load("config")
    out: list[tuple[str, dict]] = []

    def walk(props: dict, prefix: str) -> None:
        for name, sub in props.items():
            if "$ref" in sub:
                sub = {**schema._resolve(sub["$ref"], root), **{k: v for k, v in sub.items() if k != "$ref"}}
            out.append((prefix + name, sub))
            if isinstance(sub.get("properties"), dict):
                walk(sub["properties"], f"{prefix}{name}.")

    walk(root["properties"], "")
    return out


def keys() -> list[tuple[str, str]]:
    """(key, what it holds) for every key of the schema, nested ones dotted: what brain config --keys prints."""
    return [(k, sub.get("description", "")) for k, sub in entries()]

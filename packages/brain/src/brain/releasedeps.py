"""A dependency on an engine change counts as met only once it is released and pinned
(wi-brain-dependency-ready-alert), at zero token, from git alone.

An item of the engine closes at its merge, but a brain runs the release its config.json pins (``engine.pin``): an item
that uses the change waits for the tag and the pin. :func:`read` reads the gate once per command, and
:meth:`Gate.holds` answers for one dependency of one item:

- **which merges**: the pull requests a done item's ``props.pr`` names in the engine's repo (``brain #470``,
  ``owner/brain #80``, ``brain #1, #2``, a pull request's address), by config.json ``engine.repo`` (``owner/name`` or
  ``name``) or the clone's folder name;
- **not released**: merged on the clone's default branch after the pinned tag (``git log --first-parent
  <pin>..<branch>``), or, when the clone knows it nowhere (not fetched since), numbered above every pull request the
  tag holds or closed after the tag's day. No network;
- **an engine item that waits on another engine item is free at the merge**: it builds on the default branch, not on
  the release. An engine item says so by its ``props.repo`` (every repo it names is the engine), else by its
  ``props.where`` (text that starts with the engine's name or with ``engine``); an item that says neither waits;
- **off** without a pin or an ``engine.repo``; with both and no clone on this machine, or a git that fails, nothing is
  held and :meth:`Gate.lines` says why (the plan is shown degraded, as brain.planclaims does).

:meth:`Gate.met_on` is the day a dependency was met: its done day, or the day the brain pinned the first release that
holds it, when that is later and the item waited for it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

PINS = 3   # the last pins whose releases are read for the day a change arrived (an older one is the done day's)
PR = re.compile(r"(?:(?P<word>[\w.-]+(?:/[\w.-]+)?)\s*)?#(?P<n>\d+)|(?P<url>[\w.-]+/[\w.-]+)/pull/(?P<m>\d+)")
JOINS = ("and", "et")   # « brain #1 and #2 »: a word between two numbers, no repo
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
PIN_LINE = re.compile(r'^\+\s*"pin"\s*:\s*"([^"]+)"')


def _props(node: dict) -> dict:
    p = (node or {}).get("props")
    return p if isinstance(p, dict) else {}


def day_of(node: dict) -> str:
    """The day a node was done or reached (``YYYY-MM-DD``, the first its ``props.done`` or ``props.reached`` holds),
    '' when it says none."""
    p = _props(node)
    m = DAY.search(str(p.get("done") or p.get("reached") or ""))
    return m.group(0) if m else ""


def refs(text: object) -> list[tuple[str, int]]:
    """The (repo, number) of each pull request a ``props.pr`` names, lower case; a bare number takes the repo named
    before it ('' when none is: the planning repo's own)."""
    out, repo = [], ""
    for m in PR.finditer(str(text or "")):
        if m.group("url"):
            repo = m.group("url").lower()
            out.append((repo, int(m.group("m"))))
            continue
        word = (m.group("word") or "").lower()
        repo = word if word and word not in JOINS else repo
        out.append((repo, int(m.group("n"))))
    return out


@dataclass
class Gate:
    """What the pinned release holds, as read: see the module."""
    state: str = "off"            # off, read or unreadable
    pin: str = ""
    name: str = ""                # the engine's short name, as holds() says it
    names: frozenset = frozenset()
    pending: frozenset = frozenset()   # the pull requests merged after the pinned tag
    top: int = 0                  # the highest number the tag's history holds
    error: str = ""               # why nothing could be read, or why it is off with a pin
    arrived: dict[int, str] = field(default_factory=dict)   # pull request -> the day its release was pinned
    known: frozenset = frozenset()     # the pull requests the tag's first-parent history names
    cut: str = ""                 # the tag's day
    clone: str = ""               # the engine's clone it was read from

    @property
    def on(self) -> bool:
        return self.state == "read"

    def prs(self, node: dict) -> list[int]:
        """The engine's pull requests a done work item names."""
        if (node or {}).get("type") != "WorkItem" or node.get("status") != "done":
            return []
        return [n for repo, n in refs(_props(node).get("pr")) if repo in self.names]

    def of_engine(self, node: dict) -> bool:
        """Whether an item is worked in the engine's repo alone (its ``props.repo``, else its ``props.where``)."""
        p = _props(node)
        repos = [r.strip().lower() for r in str(p.get("repo") or "").split(",") if r.strip()]
        if repos:
            return all(r in self.names for r in repos)
        where = re.split(r"[\s(,;:]", str(p.get("where") or "").strip().lower(), maxsplit=1)[0]
        return where in self.names or where == "engine"

    def released(self, number: int, day: str = "") -> bool:
        """Whether the pinned tag holds a pull request whose item closed on ``day``. One the clone names nowhere (a merge
        into another branch, or a clone not fetched) counts as held by the tag when the item closed by the tag's day."""
        if number in self.pending or number > self.top:
            return False
        return number in self.known or not (self.cut and day > self.cut)

    def holds(self, dep: dict, dependent: dict) -> str:
        """The pull request of ``dep`` the pinned release does not hold yet (``brain #470``, the last of them), ''
        when ``dependent`` waits for none."""
        if not self.on or self.of_engine(dependent):
            return ""
        late = [n for n in self.prs(dep) if not self.released(n, day_of(dep))]
        return f"{self.name} #{max(late)}" if late else ""

    def met_on(self, dep: dict, dependent: dict) -> str:
        """The day ``dep`` was met for ``dependent`` ('' when it has no day): the later of its done day and the day
        the release that holds it was pinned."""
        day = day_of(dep)
        if not day or not self.on or self.of_engine(dependent):
            return day
        return max([day, *(self.arrived.get(n, "") for n in self.prs(dep))])

    def as_dict(self) -> dict:
        """--json's ``gate``: state, pin, repo, the merges not released, why nothing was read."""
        return {"state": self.state, "pin": self.pin, "repo": self.name, "pending": sorted(self.pending),
                "error": self.error}

    def lines(self) -> list[str]:
        if not self.error:
            return []
        return [f"The engine's releases are not checked ({self.error}): a dependency on an engine change counts as "
                "met at its merge here, released or not"]


def _rev(value: str) -> str:
    """``value``, a pin of config.json or a span that starts with one, as git may be given it: CloseError for one that
    looks like an option. Every value of the config that reaches git's command line here goes through it."""
    from . import closemerged
    if value.startswith("-"):
        raise closemerged.CloseError(f"the pin {value[:60]!r} is not a tag")
    return value


def _numbers(clone: Path, span: str) -> set[int]:
    """The pull requests merged on the first-parent line of ``span``."""
    from . import closemerged
    out = set()
    for line in closemerged._git(clone, "log", "--first-parent", "--format=%s", _rev(span), "--").splitlines():
        m = closemerged.MERGE.match(line.strip())
        n = m.group(1) if m else None
        if n is None:
            m = closemerged.SQUASH.match(line.strip())
            n = m.group("n") if m else None
        if n:
            out.add(int(n))
    return out


def _pins(config_file: Path) -> list[tuple[str, str]]:
    """(day, tag) of each pin the brain's config took, the latest first, from its git history."""
    from . import closemerged
    log = closemerged._git(config_file.parent, "log", "--first-parent", "--diff-merges=first-parent", "-p", "-U0",
                           "-G", '"pin"', "--format=@%cs", "--", config_file.name)
    out, day = [], ""
    for line in log.splitlines():
        if re.fullmatch(r"@\d{4}-\d{2}-\d{2}", line):
            day = line[1:]
        else:
            m = PIN_LINE.match(line)
            if m and day:
                out.append((day, m.group(1)))
    return out


def _arrived(clone: Path, config_file: Path | None, pin: str) -> dict[int, str]:
    """Each pull request the last :data:`PINS` pins brought -> the day of its pin; the pinned tag's own day stands for
    a pin git does not show (a config not committed, a planning folder git does not hold). An unreadable history
    gives no day: the done day is used."""
    from . import closemerged
    try:
        pins = _pins(config_file) if config_file else []
    except closemerged.CloseError:
        pins = []
    if not pins or pins[0][1] != pin:
        try:
            pins.insert(0, (closemerged._git(clone, "log", "-1", "--format=%cs", _rev(pin), "--").strip(), pin))
        except closemerged.CloseError:
            return {}
    out: dict[int, str] = {}
    for (day, tag), before in reversed(list(zip(pins[:PINS], [p[1] for p in pins[1:PINS + 1]]))):
        try:
            for n in _numbers(clone, f"{before}..{tag}"):
                out.setdefault(n, day)   # the first pin that brought it
        except closemerged.CloseError:
            continue
    return out


def read(root: Path | None = None, cfg=None) -> Gate:
    """The gate of the brain at ``root`` (``cfg``: its config, when read). Never raises: what cannot be read holds
    nothing and is said."""
    from . import closemerged, config, engineclone
    cfg = cfg if cfg is not None else config.load(root)
    eng = cfg.data.get("engine") if isinstance(cfg.data, dict) else None
    eng = eng if isinstance(eng, dict) else {}
    pin, repo = (str(eng.get(k) or "").strip() for k in ("pin", "repo"))
    if not pin or not repo:
        return Gate()
    gate = Gate(pin=pin, name=repo.split("/")[-1])
    try:
        clone, _ = engineclone.find(root, cfg)
    except (Exception, SystemExit) as exc:   # noqa: BLE001 - a registry that cannot be read: its own check says why
        gate.state, gate.error = "unreadable", f"{type(exc).__name__}: {' '.join(str(exc).split())[:160]}"
        return gate
    if clone is None:
        gate.error = f"no clone of {repo} on this machine"
        return gate
    gate.names, gate.clone = frozenset({repo.lower(), gate.name.lower(), clone.name.lower()}), str(clone)
    try:
        held = _numbers(clone, pin)
        gate.pending = frozenset(_numbers(clone, f"{pin}..{closemerged._default_end(clone)}"))
        gate.cut = closemerged._git(clone, "log", "-1", "--format=%cs", _rev(pin), "--").strip()
    except closemerged.CloseError as exc:
        gate.state, gate.error = "unreadable", " ".join(str(exc).split())[:200]
        return gate
    gate.state, gate.top, gate.known = "read", max(held, default=0), frozenset(held)
    gate.arrived = _arrived(clone, cfg.file, pin)
    return gate

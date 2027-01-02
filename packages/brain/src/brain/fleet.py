"""Each machine's engine version, published on its own branch and read on every other (wi-brain-fleet-view, its first
part; on wi-brain-fleet-report-branch's reports).

:func:`publish` writes, on this machine's branch of the seat stream, a ``lifecycle.report/v1`` status of the engine that
holds four facts and no other: the machine's name, the version installed, the version wanted (``engine.pin``) and the
time. No path, no step, no fault, no state of a guard or of the floor: what would say that a machine is exposed is
read on that machine. ``brain msg fetch`` calls it, the one the session start already spawns: no task and no setting is
added. Nothing is published until the owner declares the stream (config.json ``coordination.stream``), and never to a
remote whose URL ends with the ``owner/name`` of a repository ``public.repos`` lists: the stream refuses it, and asks no
host whether another one is public.

:func:`rows` is what ``brain status --machines`` shows: the heartbeats (brain.compiled), the published versions, and the
machines ``config.json`` ``hosts`` declares that never wrote. A machine whose engine is older than this module publishes
nothing: its row says there is no news yet, and a silent one keeps its last version with that date. Nothing here says
a machine is off.
"""

from __future__ import annotations

from datetime import datetime, timezone

from . import compiled, lifecycle, machine, stream, update

BRICK = "brain"


def status_report(name: str, pin: str | None, now: datetime | None = None) -> dict:
    """The engine's status on the machine ``name``: installed, wanted (None when the pin is no release tag), when."""
    from . import __version__
    want = update.version_of(pin) if isinstance(pin, str) and pin else None
    at = lifecycle.stamp(now)
    return lifecycle.report(BRICK, "status", started=at, finished=at, steps=[], machine=name, from_=__version__,
                            to=__version__, desired=".".join(map(str, want)) if want else None)


def publish(st: stream.Store, cfg_data: dict, now: datetime | None = None) -> str:
    """This machine's version written on its branch (when it changed, else once a day) and pushed; why it was not,
    '' when it was or had nothing to say. Held until the owner declares the stream (``coordination.stream``: the
    remote taken without one is the clone's own ``origin``, public perhaps), while the stream does not sync and while
    the machine's identity is in doubt (a copied home would write another machine's branch). Never raises for a stream
    or a remote that fails."""
    if not stream.settings(cfg_data):
        return "config.json declares no stream (coordination.stream)"
    if not st.sync:
        return "the stream does not sync"
    from . import filelock
    try:
        doubt = machine.in_doubt(cfg_data)
        if doubt:
            return doubt
        eng = cfg_data.get("engine")
        pin = eng.get("pin") if isinstance(eng, dict) else None
        wrote = stream.put_report(st, status_report(st.machine, pin, now), now=now)
        # a line an earlier push could not carry waits on the branch: it goes with this one
        if not wrote and stream.tip(st) == stream.tip(st, st.mirror(st.machine)):
            return ""
        return stream.push(st).error
    except (stream.StreamError, filelock.Held, OSError) as exc:
        return str(exc)


def published(cfg, root) -> tuple[stream.Reports | None, list[str]]:
    """(the versions the machines published, as the last fetch left them, None when the stream cannot be opened; what was
    refused or could not be read)."""
    try:
        st = stream.open_store(cfg.file.parent if cfg.file is not None else root, cfg.data, create=False)
        if not (st.repo / "HEAD").is_file():
            return None, []
        got = stream.reports(st)
    except (stream.StreamError, OSError) as exc:
        return None, [f"the machines' versions could not be read: {exc}"]
    return got, [*got.refused, *got.unread]


def _age(at: object, now: datetime) -> float | None:
    """The days since ``at``, never under 0: a clock a little ahead of this one reads 0, one further ahead than
    ``stream.REPORT_AHEAD_HOURS`` says no age (None), as what is no time does."""
    try:
        then = datetime.strptime(str(at), lifecycle.NOW).replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    past = (now - then).total_seconds()
    return None if past < -3600 * stream.REPORT_AHEAD_HOURS else max(0.0, round(past / 86400, 1))


def rows(beats: list[dict], reports: stream.Reports | None, cfg_data: dict, now: datetime | None = None) -> list[dict]:
    """One row per machine. Its heartbeat's (``beats``, brain.compiled.machines), with ``desired`` added and its age
    never under 0 (:func:`_age`). The published version, unless the heartbeat is newer, takes that row's ``engine``,
    ``at``, ``age_days`` and ``silent``; the heartbeat's other facts stay, as old as it is. A declared machine that
    never wrote has a row without a version."""
    now = now or datetime.now(timezone.utc)
    out = {r["machine"]: {**r, "desired": None, "age_days": _age(r.get("at"), now)} for r in beats}
    for name, bricks in (reports.last if reports else {}).items():
        rep = bricks.get(BRICK)
        if rep is None:
            continue
        row = out.setdefault(name, {"machine": name, "at": "", "source": "stream"})
        row["desired"] = compiled.safe(rep["desired"]) if rep["desired"] else None
        if rep["finished"] < str(row.get("at") or ""):
            continue
        age = _age(rep["finished"], now)
        row.update(engine=compiled.safe(rep["to"]) if rep["to"] else None, at=compiled.when(rep["finished"]),
                   age_days=age, silent=age is None or age > compiled.SILENT_DAYS)
    for name in machine.hosts(cfg_data):
        name = machine.normalize(str(name))
        if name and name not in out:
            out[name] = {"machine": name, "engine": None, "desired": None, "at": None, "age_days": None,
                         "silent": True, "source": "hosts"}
    return [out[k] for k in sorted(out)]

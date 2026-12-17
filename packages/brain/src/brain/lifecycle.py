"""The lifecycle contract of a brick, its verbs, exit codes and report (wi-brain-lifecycle-report-format;
docs/lifecycle.md).

A **brick** is anything installed on a machine that has a version: the engine, an application of the hub, a set of
plugins. It offers up to six verbs (:data:`VERBS`), each run ends with one of three exit codes (:data:`DONE`,
:data:`FAILED`, :data:`REFUSED`) and, when asked for JSON, prints one ``lifecycle.report/v1`` document
(``schemas/lifecycle-report.schema.json``, the contract ``lifecycle-report``).

:func:`report` builds one: the writer gives its steps, the verdict is computed from them, so ``ok``, ``partial`` and the
steps never disagree. :func:`read` is the reader's side: a field it does not know is kept and ignored, a higher ``v``
is refused by the format's name. The engine's first report is ``brain release verify --json`` (brain.releasestatus).

**A step that did not run** has ``ok: null`` and says why; it is neither a pass nor a failure. A run that passed while
leaving one out is ``ok: true, partial: true``: a gate that wants the whole proof reads ``partial``, never ``ok`` alone.
"""

from __future__ import annotations

from datetime import datetime, timezone

from . import schema

KIND = "lifecycle-report"            # its schema and its contract
NAME = "lifecycle.report"
V = 1
FORMAT = f"{NAME}/v{V}"
VERBS = {"status": False, "install": True, "update": True, "verify": False, "rollback": True,
         "uninstall": True}          # verb: whether it changes the machine (then its mode is plan or apply)
PLAN, APPLY = "plan", "apply"
DONE, FAILED, REFUSED = 0, 1, 2      # the exit codes
NOW = "%Y-%m-%dT%H:%M:%SZ"


class ReportError(ValueError):
    """A document that is no report this engine reads: a newer format, or one that breaks the schema."""


def stamp(at: datetime | None = None) -> str:
    """``at`` (now by default) as the report writes a time: UTC, to the second."""
    return (at or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime(NOW)


def step(name: str, ok: bool | None, *, rc: int | None = None, why: str = "", log: str | None = None) -> dict:
    """One step; ``ok`` None: it did not run, and ``why`` says why."""
    return {"name": name, "ok": ok, "rc": rc, "why": why, "log": log or None}


def report(brick: str, verb: str, *, started: str, finished: str, steps: list[dict], mode: str | None = None,
           machine: str | None = None, ring: str | None = None, from_: str | None = None, to: str | None = None,
           desired: str | None = None, refused: str | None = None, rolled_back: bool = False) -> dict:
    """A report, its verdict read from its steps: ``ok`` when none failed and nothing refused the run; ``partial`` when
    it is ok, ran (no plan) and a step did not. :class:`ReportError` for one its own schema refuses (a verb with the
    wrong mode, a step left out without its reason)."""
    ok = refused is None and not any(s["ok"] is False for s in steps)
    rep = {"v": V, "brick": brick, "verb": verb, "mode": mode, "machine": machine or None, "ring": ring,
           "from": from_, "to": to, "desired": desired, "ok": ok,
           "partial": ok and mode != PLAN and any(s["ok"] is None for s in steps), "refused": refused,
           "steps": steps, "rolled_back": rolled_back, "started": started, "finished": finished}
    return read(rep)


def read(data, where: str = NAME) -> dict:
    """``data`` as a report, unchanged (a field this engine does not know is kept, its reader ignores it);
    :class:`ReportError` when its ``v`` is higher than this engine's, which names the format, or when it breaks the
    schema."""
    if not isinstance(data, dict):
        raise ReportError(f"{where}: a {FORMAT} document is an object, got {type(data).__name__}")
    v = data.get("v")
    if isinstance(v, int) and not isinstance(v, bool) and v > V:
        raise ReportError(f"{where}: {NAME}/v{v} is newer than this engine, which reads {FORMAT}: brain update")
    errors, _ = schema.validate(KIND, data, schema.READ)
    if errors:
        raise ReportError(f"{where}: not a {FORMAT} document: {'; '.join(errors)}")
    return data


def exit_code(rep: dict) -> int:
    """The exit code a run of that report ends with."""
    if rep["refused"] is not None:
        return REFUSED
    return DONE if rep["ok"] else FAILED

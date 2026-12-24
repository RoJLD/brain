"""The night's marker (wi-brain-night-session-marker): each session a night runs (brain.nightqueue) carries
``BRAIN_AGENT_SESSION=night`` in its environment, and what the engine itself merges or records as the owner's answer
refuses under it. The rules that deny a night's session its ways to merge (brain.nightqueue.NO_MERGE) read a command's
text, and a variable, an alias or a script gets past them; :func:`refusal` is asked where the thing is done, so the text
of the call does not count.

Who asks: ``brain ship PR`` (the queue, the ship request), ``brain ship --run`` and its trains, ``brain views --pr``
unless ``--no-merge``, ``brain decision answer`` (ID, ``--batch``, ``--captured``), ``brain queue done`` and an answer
written by ``brain record ddr`` or brought in by its ``--import``. ``brain night run --apply`` refuses any session's marker by itself. A command of the
engine that merges, or that records an owner's answer, asks here too.

A session that cleared its marker is still known while the night runs, where the parents of a process can be read (Linux,
Windows): it descends from the process that holds the night's lock. The run's own gate is that process: it is never
marked, nor below itself. What the engine does not run (``git push``, ``gh``, ``curl``) never comes here.

What is meant to outlive a lot, a stack it brought up (brain.stacks, brain.xerj), is started without the marker
(brain.proctree.outlives), so that no service is taken for a night's session. Standard library only.
"""

from __future__ import annotations

import os

VAR, VALUE = "BRAIN_AGENT_SESSION", "night"


def environment(env=None) -> dict:
    """``env`` (this process's by default) for a night's session."""
    return {**(os.environ if env is None else env), VAR: VALUE}


def refusal(what: str, env=None) -> str:
    """Why ``what`` does not run here ('' when it may): this process is a night's session's."""
    why = f"{VAR}={VALUE} is set" if (os.environ if env is None else env).get(VAR) == VALUE else \
        "it runs under the night's run" if _below_the_run() else ""
    return (f"{what}: refused in a night's session ({why}): the night's own gate merges, and the owner answers in the "
            "morning. In a terminal that is no night's session, open a new one") if why else ""


def _below_the_run() -> bool:
    from . import filelock, nightqueue, proctree
    lock = filelock.Lock(nightqueue.RUN_LOCK, 0)
    holder = lock.holder()
    if not holder or holder.get("host") != filelock.host() or lock.stale(holder):
        return False
    return holder.get("pid") in proctree.ancestors(os.getpid())

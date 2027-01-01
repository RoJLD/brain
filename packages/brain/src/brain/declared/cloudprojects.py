"""Contracts (brain.declared): what the Claude projects and the brain write to each other on the courier's branch."""

from ..contracts import Contract


def _courier_v() -> int:
    from .. import courier
    return courier.V


def _courier_surface() -> dict:
    """What a writer of a brain.courier/v1 file (a Claude project's script) keeps writing (brain.courier): the keys of
    its first line, their kinds, its recipients' kinds."""
    from .. import courier
    return {"keys": list(courier.FIELDS), "kinds": list(courier.KINDS), "to_kinds": list(courier.TO_KINDS), "from": list(courier.FROM),
            "head": courier.HEAD.pattern}


def _cloud_v() -> int:
    from .. import cloud
    return cloud.V


def _cloud_layout_surface() -> dict:
    """What the owner of a branch of Claude projects keeps writing in its format.json (brain.cloud-projects/v1)."""
    from .. import cloud
    return {"keys": list(cloud.LAYOUT_KEYS), "fields": list(cloud.FIELDS), "sentences": list(cloud.SENTENCES)}


def _cloud_closing_surface() -> dict:
    """What a Claude project keeps writing in its closing.json (brain.closing/v1): its keys, its states."""
    from .. import cloud
    return {"keys": list(cloud.CLOSING_KEYS), "states": list(cloud.STATES)}


CONTRACTS = (
    Contract("courier", "format", "a message of the courier, <folder>/messages/<id>.md on the branch config.json "
             "coordination.courier names (brain.courier/v1)", _courier_v, _courier_surface),
    Contract("cloud-projects", "format", "how the Claude projects' notes are written, <projects>/format.json on the "
             "courier's branch (brain.cloud-projects/v1)", _cloud_v, _cloud_layout_surface),
    Contract("cloud-closing", "format", "a Claude project's closing record, <projects>/<project>/closing.json on the "
             "courier's branch (brain.closing/v1)", _cloud_v, _cloud_closing_surface),
)

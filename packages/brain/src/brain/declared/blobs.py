"""Contracts (brain.declared): a big file kept out of git."""

from ..contracts import Contract


def _blob_v() -> int:
    from .. import blob
    return blob.POINTER_V


def _blob_surface() -> dict:
    from .. import blob
    return {"keys": list(blob.POINTER_KEYS), "suffix": blob.SUFFIX, "backend": blob.BACKEND, "mark": blob.MARK}


CONTRACTS = (
    Contract("blob-pointer", "format", "a big file's pointer, a tracked *.blob.yaml, and the mark of its remote "
             "(brain.blob)", _blob_v, _blob_surface),
)

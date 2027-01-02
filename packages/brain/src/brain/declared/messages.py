"""Contracts (brain.declared): what a machine's branch carries to the others."""

from ..contracts import Contract, schema_contract


def _allow_v() -> int:
    from .. import accountlift
    return accountlift.V


def _allow_surface() -> dict:
    """What another machine's reader of a brain.allow/v1 line keeps reading (brain.accountlift): its keys, the checks
    it may name, the keys of each allow of a check, its signature's namespace."""
    from .. import accountlift, governor
    return {"keys": list(accountlift.FIELDS), "kind": accountlift.KIND, "checks": list(governor.ACCOUNT),
            "lift_keys": list(accountlift.LIFT_FIELDS), "namespace": accountlift.NAMESPACE}


def _review_v() -> int:
    from .. import reviewproof
    return reviewproof.V


def _review_surface() -> dict:
    """What another machine's merge gate keeps reading of a brain.review/v1 line (brain.reviewproof): its keys, its
    kind, its signature's namespace."""
    from .. import reviewproof
    return {"keys": list(reviewproof.FIELDS), "kind": reviewproof.KIND, "namespace": reviewproof.NAMESPACE}


CONTRACTS = (
    schema_contract("msg", "format", "a message line, streams/msg/<writer>.jsonl on a machine's branch "
                    "machines/<machine> (brain.msg/v1)"),
    Contract("allow-line", "format", "a line of the account's lift of the usage guard, streams/allow/owner.jsonl "
             "on a machine's branch machines/<machine> (brain.allow/v1)", _allow_v, _allow_surface),
    Contract("review-line", "format", "a pull request's review signed by its machine, streams/review/stamp.jsonl on a "
             "machine's branch machines/<machine> (brain.review/v1)", _review_v, _review_surface),
)

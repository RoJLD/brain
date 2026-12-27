"""The public contracts' declarations (brain.contracts; docs/formats.md, « The contract registry »): each module of
this package declares the contracts of one part of the engine, in ``CONTRACTS``, a tuple of ``brain.contracts.Contract``.

A new contract is a new module here, or a line of its part's module, and no shared file changes: brain.contracts finds
the modules by listing this package, as brain.commands does the commands (wi-brain-engine-hot-files). What only one
contract needs (the function that gives its surface or its version) lives beside its declaration. Two modules that
declare the same id are refused.
"""

import pkgutil as _pkgutil


def _names() -> list[str]:
    """The modules of this package, by name."""
    return sorted(m.name for m in _pkgutil.iter_modules(__path__))

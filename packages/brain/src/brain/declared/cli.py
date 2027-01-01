"""Contracts (brain.declared): the commands and their flags."""

from ..contracts import Contract, cli_surface, research_graph_surface, unversioned

CONTRACTS = (
    Contract("cli", "interface", "brain's commands, their positionals and flags", unversioned, cli_surface,
             split=True),
    Contract("research-graph-cli", "interface", "research_graph's commands, their positionals and flags", unversioned,
             research_graph_surface, split=True),
)

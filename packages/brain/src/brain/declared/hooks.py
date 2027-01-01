"""Contracts (brain.declared): the files bash reads."""

from ..contracts import Contract, const_line, const_v

CONTRACTS = (
    Contract("hook-budget-mark", "interface", "<BRAIN_HOME>/budget/<session>.mark", const_v("budget", "MARK_FORMAT"),
             lambda: const_line("budget", "MARK_FORMAT")),
    Contract("hook-announce-mark", "interface", "<BRAIN_HOME>/announce/<session>.mark",
             const_v("midsession", "MARK_FORMAT"), lambda: const_line("midsession", "MARK_FORMAT")),
    Contract("hook-node-clis", "interface", "<BRAIN_HOME>/cache/node-clis.txt",
             const_v("guards", "NODE_CLI_FORMAT"), lambda: const_line("guards", "NODE_CLI_FORMAT")),
    Contract("hook-contract", "interface", "plugins/<plugin>/hooks/contract.txt",
             const_v("render", "HOOK_CONTRACT_FORMAT"), lambda: const_line("render", "HOOK_CONTRACT_FORMAT")),
)

brain machines [--json]                        # the machines the read projects declare, from copies pinned at a
                                               # commit: names, hardware, system, plans, by a closed list of fields
                                               # (never an address nor a serial number; docs/machines.md)
brain machines pin PROVIDER --from CLONE --ref REF
                                               # read a provider's file (config.json inventory.providers) from a local
                                               # clone with git show only, keep the closed list of its machines

#!/usr/bin/env bash
# PreToolUse (WebFetch, WebSearch, an MCP tool of no local server): the egress guard (brain/egress.py,
# wi-brain-egress-guard, threat T20), run as guard.sh's kind tool: a call that carries the brain's private content to a
# destination the owner has not listed gets the owner's card, a refusal or a note (config.json guards.egress.mode).
# Shell calls are guard.sh's own (its egress check). Opt-in: brain render --target claude (brain sync) registers it in
# hooks.json only when config.json guards.egress.on is true (brain.render.OPTIONAL_HOOKS); off, no outbound call pays
# its cost. A locked floor's managed hooks leave it out (brain.floorlock: its PreToolUse hooks are floorhook.HOOKS). It
# always exits 0: an error lets the call through, logged (the guard is advisory: docs/guards.md, « Egress »).
{ . "${BASH_SOURCE[0]%[!A-Za-z0-9._-]*}/common.sh" || { selftime_bash() { :; }; }; } 2>/dev/null  # brain_t0: guard.sh times the run
exec bash -p "${BASH_SOURCE[0]%[!A-Za-z0-9._-]*}/guard.sh" tool

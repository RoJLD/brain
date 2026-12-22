section: Changes

- A lot's first prompt no longer waits on its item's claim (with claims on): the prompt hook starts the claim
  detached, as the Stop hook's renewal is, and says that it is being taken and how `brain claims --fresh` reads
  meanwhile; the first prompt or tool call after the claim is done says the outcome once (claimed, held by another
  worker, or not taken). The tool hook (`budget.sh`) says it too, so a lot started by another session or a brief,
  whose task is its only prompt, hears it within one tool call of the job's end; a subagent's call leaves it to the
  main thread's (this also delivers `wi-brain-claim-outcome-posttooluse`). The claim the prompt waited on had 6.5 s
  for its pushes and fetches: enough on an idle machine, never on a loaded one, where a push alone took 5 to 7 s and
  the hook's 10 s could run out. The detached claim's network calls now have 120 s in all. README, « The claim taken
  by the work's start » (`wi-brain-claimstart-detached`).

section: Fixes

- On Windows, the tasks the engine starts detached (the memory sync, the compiled rules, the claims, the messages' fetch)
  no longer open a terminal window each. The compiled rules' task also outlives a session whose job object ends its
  processes on close, where that job lets a process break away, as the memory sync did.

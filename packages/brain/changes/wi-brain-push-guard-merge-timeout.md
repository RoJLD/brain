section: Fixes

- The push guard `merges:stale` no longer runs a branch that carries merges of main past the push's 25 s deadline.
  On 2026-12-09 such a branch was refused 8 times in a row on a loaded Windows machine. Three costs are bounded:
  - The walk of the branch's merges stops at the newest one that brought the base in, with each merge's parents read
    in the same call. Its git calls no longer grow with the merges: 40 merges cost 107 calls, now 26.
  - A store's node file is read item by item, so only the nodes main changed are parsed. A file of another shape is
    still parsed whole, for instance an id that is not a plain word. Measured on a 2.5 MB `work.yaml`, a push's check
    went from 2.0 s to 0.4 s.
  - The fetch of the base gets what the deadline leaves past 8 s, 20 s at most. Under 1 s it is not run. Its time is
    the exec event's step `merges:fetch`.

  A base the guard could not refresh no longer passes as if fresh, whether no time was left or the fetch failed or
  timed out. The guard refuses with « git fetch origin main, then push again within 60 s ». When it cannot fetch
  itself, it reads this checkout's FETCH_HEAD if that is under 60 s old (`mergecheck.py`, `guards.py`; tests in
  `test_merge_stale_guard.py`).

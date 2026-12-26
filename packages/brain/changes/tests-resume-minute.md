section: Fixes

- The engine's tests: `test_queue_work.py` compares the resume packs of two runs at one fixed time, where a minute that
  passed between them failed it.

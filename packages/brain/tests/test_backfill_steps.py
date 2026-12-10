"""brain record backfill in steps (brain.backfill, wi-brain-engine-debt batch 10): the paths test_backfill does not
take, checked through backfill.run, so these tests pass on the code before the split as after it."""

import yaml
from brain import backfill, records
from test_backfill import NOW, _root, machine  # noqa: F401  (machine: the fixture)


def test_without_subagents_their_actions_and_tokens_are_left_out(store, machine):
    root = _root(store)
    report = backfill.run(root, now=NOW, subagents=False)
    assert report["2026-10"]["ar-pr"] == 1   # the subagent's pull request #8 is not read
    assert not [a for _, a in records.load(root)["ar"] if a.get("pr", {}).get("number") == 8]
    sr = yaml.safe_load((root / "records" / "sr" / "2026-10" / "sr-2026-10-30-aaaabbbb.yaml").read_text("utf-8"))
    assert not (sr.get("subagents") or {}).get("count")


def test_a_quiet_window_of_zero_writes_the_live_session_too(store, machine):
    report = backfill.run(_root(store), now=NOW, quiet_hours=0)
    assert report["2026-11"]["sr"] == 1 and "sr-live" not in report["2026-11"]


def test_an_update_in_a_dry_run_counts_and_writes_nothing(store, machine):
    root = _root(store)
    backfill.run(root, now=NOW, ledger=False)
    f = root / "records" / "sr" / "2026-10" / "sr-2026-10-30-aaaabbbb.yaml"
    sr = yaml.safe_load(f.read_text("utf-8"))
    records.write(root, "sr", {**sr, "end": "2026-10-30T10:10:00.000Z"}, replace=True)
    before = {p: p.read_bytes() for p in (root / "records").rglob("*") if p.is_file()}
    report = backfill.run(root, now=NOW, ledger=False, update=True, dry_run=True)
    assert report["2026-10"]["sr-updated"] == 1
    assert {p: p.read_bytes() for p in (root / "records").rglob("*") if p.is_file()} == before


def test_an_action_seen_twice_in_one_run_is_written_once(store, machine):
    """The ledger's push and the transcript's push of one tool call (same fingerprint, different ids) in the same
    run: the first written, the second known."""
    root = _root(store)
    report = backfill.run(root, now=NOW)
    pushes = [a for _, a in records.load(root)["ar"] if a["kind"] == "push"]
    assert len(pushes) == 1 and report["2026-10"]["ar-known"] == 1

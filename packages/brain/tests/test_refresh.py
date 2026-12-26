"""wi-brain-refresh-one-checkout: what brain refresh says when it only checked."""

import argparse

import pytest

from brain.commands import refresh


@pytest.mark.parametrize("rc, branch, said", [(1, "main", True), (0, "main", False), (1, "", False)])
def test_a_failure_in_a_main_checkout_says_what_to_run(tmp_path, monkeypatch, capsys, rc, branch, said):
    monkeypatch.setattr(refresh, "_scope", lambda *a, **k: [])
    monkeypatch.setattr(refresh, "_each_store", lambda *a, **k: rc)
    monkeypatch.setattr(refresh, "_merge_marks", lambda *a, **k: None)
    monkeypatch.setattr(refresh, "_on_main", lambda root: branch)
    args = argparse.Namespace(force=True, offline=True, no_clone=True, no_tidy=True, on_main=False)
    assert refresh.cmd_refresh(args, tmp_path) == rc
    assert ("run brain sync, then brain check" in capsys.readouterr().out) is said

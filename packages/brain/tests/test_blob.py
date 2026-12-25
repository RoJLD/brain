"""brain blob (wi-brain-blob-store): a big file sealed out of git, its pointer in it, its copies checked by sha256."""

import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from brain import blob, classes, cli, config, keystore, vault

FAKE = Path(__file__).parent / "fixtures" / "fake_age.py"
NOW = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
FILM = b"\0\1film" * 5000


@pytest.fixture
def brain(tmp_path, monkeypatch, brain_home):
    """A personal brain (a git repo) with two recipients, a store ``videos`` on the remote ``nas``, a film."""
    root = tmp_path / "brain"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    monkeypatch.setenv("BRAIN_CONFIG", str(root / config.FILE))
    monkeypatch.setenv("BRAIN_KEYSTORE", "memory")
    monkeypatch.setenv("BRAIN_MACHINE", "box1")
    keystore.Memory.data.clear()
    for var in vault.AGENT_ENV:
        monkeypatch.delenv(var, raising=False)
    found = {"age": vault.Age([sys.executable, str(FAKE)], [sys.executable, str(FAKE), "keygen"]), "gpg": vault.Gpg([])}
    monkeypatch.setattr(vault, "adapters", lambda: found)
    keys = [found["age"].keygen(f"test {i}") for i in range(3)]
    keystore.Memory.data["device"] = keys[0][0]
    nas = tmp_path / "nas"
    nas.mkdir()

    class Brain:
        pass

    b = Brain()
    b.root, b.nas, b.film, b.home = root, nas, tmp_path / "film.mp4", brain_home / "blob"
    b.film.write_bytes(FILM)

    def write(cls="private", device=0, storage=None, remotes=None):
        data = {"v": 1, "identity": {"owner": "Ada"},
                "storage": {"remotes": remotes or {"nas": {"path": "/nowhere", "hosts": {"box1": str(nas)}}}},
                "classes": {"stores": {
                    "videos": {"class": cls, "paths": ["~/clips"],
                               "storage": storage or {"v": 1, "backend": "sealed", "remote": "nas"}},
                    "data": {"class": "resident", "paths": ["$BRAIN_HOME/data"]},
                    "repo": {"class": "private", "paths": ["**"]}}},
                "vault": {"recipients": {"box1": {"kind": "device", "age": keys[device][1]},
                                         "recovery": {"kind": "recovery", "age": keys[1][1]}}}}
        (root / config.FILE).write_text(json.dumps(data), encoding="utf-8")
        return config.load(root)

    b.write, b.cfg = write, write()
    b.put = lambda path=None, **kw: blob.put(b.cfg, "videos", path or b.film, now=NOW, **kw)

    def track():
        subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
        return blob.check(b.cfg)
    b.track = track
    return b


def obj(folder: Path) -> Path:
    return next(p for p in folder.rglob("*.age"))


def test_a_film_goes_to_the_remote_sealed_and_comes_back_the_same(brain, tmp_path):
    res = brain.put()
    sha = vault._sha256(brain.film)
    assert (res["sha256"], res["waits"], res["already"]) == (sha, "", False)
    assert res["scan"] == {"verdict": "unscanned", "why": "a binary file"}
    there = brain.nas / "videos" / sha[:2] / f"{sha}.age"
    assert there.is_file() and b"film" not in there.read_bytes() and brain.film.read_bytes() == FILM
    man = (there.parent / (there.name + ".json")).read_text(encoding="utf-8")
    assert "film.mp4" not in man                                     # the remote never learns the file's name
    p = blob.read_pointer(brain.root / "blobs" / "videos" / "film.mp4.blob.yaml")
    assert (p.sha256, p.size, p.cls, p.remote, p.name) == (sha, len(FILM), "private", "nas", "film.mp4")
    assert brain.track() == ([], [])
    out = tmp_path / "back"
    out.mkdir()
    shutil.rmtree(brain.home)                                        # another machine: only the pointer and the remote
    blob.get(brain.cfg, Path(res["pointer"]), out)
    assert (out / "film.mp4").read_bytes() == FILM and [p.name for p in out.iterdir()] == ["film.mp4"]
    with pytest.raises(blob.BlobError, match="exists"):
        blob.get(brain.cfg, Path(res["pointer"]), out)


def test_an_agent_session_never_brings_a_file_back(brain, tmp_path, monkeypatch):
    res = brain.put()
    monkeypatch.setenv("CLAUDECODE", "1")
    with pytest.raises(vault.VaultError, match="human act"):
        blob.get(brain.cfg, Path(res["pointer"]), tmp_path / "x")
    assert cli.main(["--root", str(brain.root), "blob", "get", res["pointer"]]) == 2


def test_the_same_file_is_sealed_once_and_another_one_never_takes_its_pointer(brain):
    brain.put()
    before = obj(brain.nas).read_bytes(), obj(brain.nas).stat().st_mtime_ns
    assert brain.put()["already"] is True
    assert (obj(brain.nas).read_bytes(), obj(brain.nas).stat().st_mtime_ns) == before
    brain.film.write_bytes(FILM + b"v2")
    with pytest.raises(blob.BlobError, match="--replace"):
        brain.put()
    brain.put(replace=True)
    assert len(list(brain.nas.rglob("*.age"))) == 2                  # the older version is kept


def test_a_remote_away_leaves_the_object_waiting_then_it_is_sent(brain):
    away = brain.nas.rename(brain.nas.with_name("unplugged"))
    assert "not reachable" in brain.put()["waits"]
    errors, warnings = brain.track()
    assert not errors and any("only sealed copy is on this machine" in w for w in warnings)
    assert any("last sent to from here: never" in w for w in warnings)
    assert blob.status(brain.cfg)["waiting"] == 1
    away.rename(brain.nas)
    assert [r["error"] for r in blob.send(brain.cfg)] == [""] and blob.send(brain.cfg) == []
    assert blob.check(brain.cfg) == ([], []) and blob.verify(brain.cfg) == ([], [])


def test_an_unmounted_share_never_reads_as_a_loss_nor_takes_a_copy(brain):
    brain.put()
    away = brain.nas.rename(brain.nas.with_name("unplugged"))
    brain.nas.mkdir()                                                # the empty mount point
    errors, warnings = brain.track()
    assert not errors and "not mounted" in warnings[0]
    other = brain.film.with_name("b.mp4")
    other.write_bytes(FILM + b"b")
    assert "is it mounted" in brain.put(other)["waits"] and not any(brain.nas.iterdir())
    bad, unread = blob.verify(brain.cfg)
    assert not bad and unread
    assert away.is_dir()


def test_a_remote_that_holds_something_else_is_refused(brain):
    (brain.nas / "photos").mkdir()
    assert "a folder of its own" in brain.put()["waits"]


def test_a_lost_or_damaged_object_is_found(brain):
    brain.put()
    f = obj(brain.nas)
    good = f.read_bytes()
    f.write_bytes(good[:-1] + b"X")                                  # bit rot: the size says nothing
    assert brain.track() == ([], [])
    assert "not the ones that were sealed" in blob.verify(brain.cfg)[0][0][1]
    assert blob.free(brain.cfg, apply=True)["kept"] and obj(brain.home).is_file()
    f.unlink()
    assert "does not hold its object" in blob.check(brain.cfg)[0][0]


def test_a_copy_cut_short_is_no_object(brain, monkeypatch):
    def cut(src, dst):
        Path(dst).write_bytes(Path(src).read_bytes()[:10])
    with monkeypatch.context() as mp:
        mp.setattr(blob.shutil, "copyfile", cut)
        assert "does not match" in brain.put()["waits"]
    assert not list(brain.nas.rglob("*.age")) and not list(brain.nas.rglob("*.part"))
    assert blob.send(brain.cfg)[0]["error"] == ""


def test_free_drops_the_sealed_copy_here_only(brain, tmp_path):
    res = brain.put()
    plan = blob.free(brain.cfg)
    assert plan["bytes"] and obj(brain.home).is_file()
    blob.free(brain.cfg, apply=True)
    assert not list(brain.home.rglob("*.age")) and brain.film.is_file() and obj(brain.nas).is_file()
    assert brain.track() == ([], []) and blob.verify(brain.cfg) == ([], [])
    assert brain.put()["already"] and blob.send(brain.cfg) == []     # known on the remote: not sealed again
    blob.get(brain.cfg, Path(res["pointer"]), tmp_path / "again.mp4")
    assert (tmp_path / "again.mp4").read_bytes() == FILM


def test_a_changed_key_seals_the_file_again(brain):
    brain.put()
    old = obj(brain.nas).read_bytes()
    brain.cfg = brain.write(device=2)
    res = brain.put()
    assert not res["already"] and not res["waits"] and obj(brain.nas).read_bytes() != old


def test_a_secret_and_a_file_that_never_leaves_are_refused(brain, brain_home):
    note = brain.film.with_name("note.txt")
    note.write_text("x\nghp_" + "a1B2" * 9 + "\n", encoding="utf-8")
    with pytest.raises(blob.BlobError, match="line 2") as exc:
        brain.put(note)
    assert "a1B2" not in str(exc.value) and not list(brain.nas.rglob("*.age"))
    held = brain_home / "data" / "x.bin"
    held.parent.mkdir(parents=True)
    held.write_bytes(FILM)
    with pytest.raises(blob.BlobError, match="never leaves"):
        brain.put(held)


def test_a_file_written_meanwhile_is_refused(brain, monkeypatch):
    real = vault.Age.seal

    def seal(self, src, dst, keys):
        real(self, src, dst, keys)
        with open(src, "ab") as fh:
            fh.write(b"more")
    monkeypatch.setattr(vault.Age, "seal", seal)
    with pytest.raises(blob.BlobError, match="changed while"):
        brain.put()
    assert not list(brain.home.rglob("*.age*")) and not (brain.root / "blobs").exists()


@pytest.mark.parametrize("kw, why", [
    ({"cls": "resident"}, "never leaves"),
    ({"storage": {"v": 1, "backend": "sealed", "remote": "x"}}, "not named"),
    ({"storage": {"v": 1, "backend": "dvc", "remote": "nas"}}, "not one of"),
    ({"storage": {"v": 2, "backend": "sealed", "remote": "nas"}}, "reads 1")])
def test_a_wrong_declaration_is_said_and_stores_nothing(brain, kw, why):
    brain.cfg = brain.write(**kw)
    assert any(why in e for e in classes.stores(brain.cfg)[1])
    with pytest.raises(blob.BlobError, match="no sealed storage"):
        brain.put()


def test_a_pointer_that_is_not_one_is_an_error_and_never_a_path(brain):
    res = brain.put()
    ptr = Path(res["pointer"])
    text = ptr.read_text(encoding="utf-8")
    for new in (text.replace("film.mp4", "../film.mp4"), text.replace("v: 1", "v: 2"), "- a list\n",
                text.replace("store: videos", "store: ..")):
        ptr.write_text(new, encoding="utf-8")
        assert len(brain.track()[0]) == 1
    ptr.write_text(text + "later: x\n", encoding="utf-8")            # a newer engine's key
    assert brain.track() == ([], [])


def test_a_newer_brains_index_is_never_written(brain):
    brain.put()
    f = blob.index_file()
    f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "v": 9}), encoding="utf-8")
    seen = f.read_bytes()
    with pytest.raises(blob.BlobError):
        brain.put()
    assert f.read_bytes() == seen and blob.status(brain.cfg)["objects"]


def test_the_command_line(brain, capsys):
    base = ["--root", str(brain.root), "blob"]
    assert cli.main([*base, "put", "videos", str(brain.film), str(brain.film.with_name("none.mp4"))]) == 2
    out = capsys.readouterr()
    assert "film.mp4: " in out.out and "not scanned" in out.out and "no such file" in out.err
    assert cli.main([*base, "status"]) == 0 and "on nas" in capsys.readouterr().out
    assert cli.main([*base, "verify"]) == 0 and cli.main([*base, "send"]) == 0
    assert cli.main([*base, "free", "--apply"]) == 0 and "freed: film.mp4" in capsys.readouterr().out


def test_a_big_file_gets_more_time(brain, tmp_path):
    big = tmp_path / "big"
    with big.open("wb") as fh:
        fh.truncate(10 << 30)                                        # sparse
    assert vault._patience(brain.film) == 300 and vault._patience(big) > 2000

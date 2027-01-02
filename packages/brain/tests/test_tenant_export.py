"""The tenant export (docs/tenant-export.md; wi-brain-tenant-export): its closed list of keys, its codes, an unknown key
refused to a writer and noted for a reader, a higher v refused by name."""

import copy
import json
import re
from pathlib import Path

import pytest

from brain import contracts, schema

KIND = "tenant-export"
FIXTURES = Path(__file__).parent / "fixtures" / "formats" / KIND / "v1"
DOC = Path(__file__).resolve().parents[1] / "docs" / "tenant-export.md"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _open(s, where=KIND) -> list[str]:
    """The objects of a schema that let an unnamed key through."""
    out = []
    if isinstance(s, dict):
        if s.get("type") == "object" and s.get("additionalProperties") is not False:
            out.append(where)
        for k, v in s.items():
            out += _open(v, f"{where}.{k}")
    return out


# The keys of v 1: always there. A key added later under v 1 is optional, and is not added here.
REQUIRED = {
    "": {"v", "tenant", "at", "state", "metering", "alerts"},
    "state": {"engine", "tier", "health", "last_session", "backup", "support_access"},
    "metering": {"period", "sessions", "seats", "storage_mb", "gpu_hours", "tokens", "cost_api_usd"},
    "metering.tokens": {"input", "output", "cache_read", "cache_write"},
    "alerts": {"level", "code", "since"},
}
# The closed lists of v 1: a value added to one is v 2, since a v 1 reader refuses it (docs/formats.md).
CLOSED = {
    "state.tier": ["lite", "default", None],
    "state.health": ["ok", "degraded", None],
    "alerts.level": ["info", "warn", "error", "critical"],
    "alerts.code": ["engine-skew", "backup-stale", "instance-down", "quota-80", "quota-100", "vault-missing",
                    "guard-tamper"],
}


def test_the_list_is_closed_and_the_keys_of_v1_are_always_there():
    top = schema.load(KIND)
    assert _open(top) == []
    for where, keys in REQUIRED.items():
        s = top
        for part in filter(None, where.split(".")):
            s = s["properties"][part]
        assert set(s.get("items", s)["required"]) == keys, where
    entry = contracts.by_id()[KIND]
    assert entry.version() == schema.known_v(KIND) == 1 and entry.schema == f"schemas/{KIND}.schema.json"


def test_the_closed_lists_of_v1_do_not_move():
    for where, values in CLOSED.items():
        part, key = where.split(".")
        s = schema.load(KIND)["properties"][part]
        assert s.get("items", s)["properties"][key]["enum"] == values, where


def test_a_writers_document_passes_and_a_newer_one_is_read_with_its_keys_noted():
    assert schema.validate(KIND, _load("older.json"), schema.STRICT) == ([], [])
    newer = _load("newer.json")
    errors, unknown = schema.validate(KIND, newer, schema.READ)
    assert errors == [] and len(unknown) == 3
    assert schema.unknown_fields(KIND, newer) == {f"{KIND}.region", f"{KIND}.state.uptime_pct",
                                                  f"{KIND}.metering.tokens.reasoning"}
    assert len(schema.validate(KIND, newer, schema.STRICT)[0]) == 3


@pytest.mark.parametrize("change", [
    lambda d: d["alerts"][0].update(code="the backup of project lab failed"),
    lambda d: d["alerts"][0].update(message="the backup of project lab failed"),
    lambda d: d["metering"].update(seats=["ada"]),
    lambda d: d["metering"].update(period="2026-13"),
    lambda d: d["alerts"][0].update(code="project-lab"),
    lambda d: d["alerts"][0].update(code="export-late"),      # the reader's state, never a writer's
    lambda d: d["state"].update(engine="the one of lab"),
    lambda d: d["state"].update(engine="0.0.0-lab-backup-failed-for-ada"),
    lambda d: d["state"].update(tier="project-lab-of-ada"),
    lambda d: d.update(tenant="Team Z"),
    lambda d: d.update(tenant="3com"),      # no registry id
    lambda d: d.update(tenant="z" * 41),
    lambda d: d["state"].pop("backup"),
])
def test_no_text_of_the_tenant_goes_through(change):
    doc = copy.deepcopy(_load("older.json"))
    change(doc)
    assert schema.validate(KIND, doc, schema.STRICT)[0]


@pytest.mark.parametrize("at", ["2026-11-30T22:00:00", "2026-12-01T00:30:00+02:00", "2026-11-30"])
def test_at_is_utc(at):
    assert schema.validate(KIND, {**_load("older.json"), "at": at}, schema.STRICT)[0]


@pytest.mark.parametrize("engine", ["v0.2.0", "0.14.0", "1.0.0rc1", "1.0.0-rc.1", "0.15.0.dev3+g1a2b3c4", "1.0.0.post1"])
def test_an_engine_version_passes(engine):
    doc = _load("older.json")
    doc["state"]["engine"] = engine
    assert schema.validate(KIND, doc, schema.STRICT) == ([], [])


def test_a_value_outside_a_closed_list_is_refused_to_a_reader_too():
    """As docs/formats.md says: a new value of an enum is a new v."""
    for change in (lambda d: d["alerts"][0].update(code="disk-full"), lambda d: d["state"].update(health="down")):
        doc = _load("older.json")
        change(doc)
        assert schema.validate(KIND, doc, schema.READ)[0]


def test_a_higher_v_is_refused_by_name():
    (error,) = schema.validate(KIND, {**_load("older.json"), "v": 2}, schema.READ)[0]
    assert error.startswith(f"{KIND}: v2 is written by brain > ")


def test_the_page_holds_the_example_and_every_code():
    text = DOC.read_text(encoding="utf-8")
    example = json.loads(re.search(r"```json\n(.+?)```", text, re.S).group(1))
    assert example == _load("older.json")
    codes = schema.load(KIND)["properties"]["alerts"]["items"]["properties"]["code"]["enum"]
    assert re.findall(r"^\| `([a-z0-9-]+)` \|", text, re.M) == codes

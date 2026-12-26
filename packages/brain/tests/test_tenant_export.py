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
    """The objects of a schema that let an unnamed key through, or leave a key they name optional."""
    out = []
    if isinstance(s, dict):
        if s.get("type") == "object" and (s.get("additionalProperties") is not False
                                          or set(s["required"]) != set(s["properties"])):
            out.append(where)
        for k, v in s.items():
            out += _open(v, f"{where}.{k}")
    return out


def test_the_list_is_closed_and_every_key_is_always_there():
    assert _open(schema.load(KIND)) == []
    entry = contracts.by_id()[KIND]
    assert entry.version() == schema.known_v(KIND) == 1 and entry.schema == f"schemas/{KIND}.schema.json"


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
    lambda d: d["state"].update(engine="the one of lab"),
    lambda d: d.update(tenant="Team Z"),
    lambda d: d["state"].pop("backup"),
])
def test_no_text_of_the_tenant_goes_through(change):
    doc = copy.deepcopy(_load("older.json"))
    change(doc)
    assert schema.validate(KIND, doc, schema.STRICT)[0]


def test_a_higher_v_is_refused_by_name():
    (error,) = schema.validate(KIND, {**_load("older.json"), "v": 2}, schema.READ)[0]
    assert error.startswith(f"{KIND}: v2 is written by brain > ")


def test_the_page_holds_the_example_and_every_code():
    text = DOC.read_text(encoding="utf-8")
    example = json.loads(re.search(r"```json\n(.+?)```", text, re.S).group(1))
    assert example == _load("older.json")
    codes = schema.load(KIND)["properties"]["alerts"]["items"]["properties"]["code"]["enum"]
    assert re.findall(r"^\| `([a-z0-9-]+)` \|", text, re.M) == codes

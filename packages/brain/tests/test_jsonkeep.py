"""wi-brain-release-pin-json-reflow: a JSON file changed in place keeps the layout of what did not change
(brain.jsonkeep, behind brain.update.rewrite_json): a one-line array or object stays on its line."""

import json

import pytest

from brain import jsonkeep, update

TEXT = """\
{
  "engine": {"repo": "owner/engine", "pin": "v0.5.0"},
  "repos": {
    "owner/planning": {
      "review_exempt": ["docs/**", "notes/**", "*.md"],
      "empty": [],
      "ratio": 1.50,
      "name": "caf\\u00e9"
    }
  },
  "list": [
    "one",
    "two"
  ]
}
"""
PINNED = """\
{
  "engine": {"repo": "owner/engine", "pin": "v0.5.1"},
  "list": ["one", "two"],
  "added": {
    "k": "v"
  }
}
"""


def _changed(text, change):
    data = json.loads(text)
    change(data)
    out = jsonkeep.rewrite(text, data)
    assert json.loads(out) == data
    return out


def test_only_the_changed_value_moves():
    out = _changed(TEXT, lambda d: d["engine"].update(pin="v0.5.1"))
    was, now = TEXT.splitlines(), out.splitlines()
    assert [n for w, n in zip(was, now, strict=True) if w != n] == [
        '  "engine": {"repo": "owner/engine", "pin": "v0.5.1"},']   # 1.50 and the escape as they were too


def test_a_member_added_takes_the_layout_of_its_container():
    def change(d):
        d["repos"]["owner/planning"]["review_exempt"].append("x")
        d["repos"]["owner/other"] = {"a": [1]}
        d["list"].append("three")
        d["engine"]["min"] = "v0.4.0"
    out = _changed(TEXT, change)
    assert '"review_exempt": ["docs/**", "notes/**", "*.md", "x"],' in out
    assert '"engine": {"repo": "owner/engine", "pin": "v0.5.0", "min": "v0.4.0"},' in out
    assert '    "two",\n    "three"\n  ]' in out
    assert '    },\n    "owner/other": {\n      "a": [\n        1\n      ]\n    }\n  },' in out


@pytest.mark.parametrize("change", [
    lambda d: d.pop("engine"), lambda d: d.pop("list"), lambda d: d["list"].clear(), lambda d: d["list"].pop(0),
    lambda d: d["repos"]["owner/planning"]["empty"].append({"a": 1}), lambda d: d.update(list=True),
    lambda d: d.update({"engine": d.pop("engine")}), lambda d: d.clear(),
    lambda d: d["repos"]["owner/planning"].update(ratio=True)])
def test_any_change_reads_back_as_the_data(change):
    out = _changed(TEXT, change)
    data = json.loads(TEXT)
    change(data)
    assert json.dumps(json.loads(out)) == json.dumps(data)   # the order of the keys too, and true is not 1


@pytest.mark.parametrize("text", ['{"a":[1,2],"b":{}}', "{}", '{"a": 1, "a": 2, "c": "x\\"]}"}', "[ 1, 2 ]"])
def test_a_file_on_one_line_stays_on_one_line(text):
    data = json.loads(text)
    assert jsonkeep.rewrite(text, data) == text
    if isinstance(data, dict):
        data["z"] = [1, {"k": 2}]
    else:
        data.append(3)
    out = jsonkeep.rewrite(text, data)
    assert "\n" not in out and json.loads(out) == data


@pytest.mark.parametrize("text, change", [
    ('{"x": 1, "d": "a", "d": "b"}', lambda d: d.update(n=1)), ('{"a": 1, "a": 2, "b": 3}', lambda d: d.pop("a")),
    ('{\n  "a": 1,\n  "a": 2\n}', lambda d: d.update(n=1)), ('{"x": 1}', lambda d: d.update({2: 0}))])
def test_a_key_given_twice_or_not_a_string_reads_back_as_the_data(text, change):
    data = json.loads(text)
    change(data)
    assert json.loads(jsonkeep.rewrite(text, data)) == json.loads(json.dumps(data))


def test_an_item_taken_out_or_put_in_moves_no_other():
    assert _changed('["x", 1.50, "caf\\u00e9"]', lambda d: d.pop(0)) == '[1.50, "caf\\u00e9"]'
    text = '[\n  {"a": 1},\n  {\n    "b": 2\n  },\n  {"c": 3}\n]'
    assert _changed(text, lambda d: d.pop(0)) == '[\n  {\n    "b": 2\n  },\n  {"c": 3}\n]'
    assert _changed(text, lambda d: d.insert(1, 5)) == '[\n  {"a": 1},\n  5,\n  {\n    "b": 2\n  },\n  {"c": 3}\n]'


def test_a_missing_final_newline_and_mixed_line_endings_stay():
    assert _changed('{\r\n  "a": 1,\n  "b": 2\r\n}', lambda d: d.update(a=3)) == '{\r\n  "a": 3,\n  "b": 2\r\n}'


def test_rewrite_json_keeps_a_one_line_array_the_bom_and_the_line_endings(tmp_path):
    f = tmp_path / "config.json"
    before = '{\n  "engine": {"repo": "owner/engine", "pin": "v0.5.0"},\n  "list": ["one", "two"]\n}\n'
    f.write_bytes(b"\xef\xbb\xbf" + "\r\n".join(before.split("\n")).encode("utf-8"))

    def change(data):
        data["engine"]["pin"] = "v0.5.1"
        data["added"] = {"k": "v"}
    update.rewrite_json(f, change)
    assert f.read_bytes() == b"\xef\xbb\xbf" + "\r\n".join(PINNED.split("\n")).encode("utf-8")

"""wi-brain-hook-latency: the hooks start no process they do not need. The launchers find Python and read their JSON
without a fork, a guard does not import urllib.request, the registry is read through libyaml; git that only reads is
left to bash (tests/test_guards.py: the pre-filter against the guards' tables)."""

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import brain
import pytest
import yaml
from brain import graph, paths, projects
from test_accountlift import NOW, fleet, two  # noqa: F401 - fixtures (the account's lift, in a fresh process)
from test_capture import PLUGIN, _bash
from test_governor import ada  # noqa: F401 - a fixture (the wave quota gate's latency)

HOOKS = PLUGIN / "hooks"


def _sh(script: str, **env) -> subprocess.CompletedProcess:
    bash = _bash()
    if not bash:
        pytest.skip("no bash")
    return subprocess.run([bash, "-c", f'source "{(HOOKS / "common.sh").as_posix()}"; {script}'], capture_output=True,
                          text=True, timeout=60, env=dict(os.environ, **env))


def test_brain_python_finds_a_path_or_a_name_without_a_fork(tmp_path):
    out = _sh('brain_python "" "$NOPE" "$PY" && echo "$brain_py"', NOPE=str(tmp_path / "none.exe"), PY=sys.executable)
    assert out.stdout.strip() == sys.executable
    name = Path(sys.executable).stem   # python: looked up in PATH by hash
    out = _sh(f'brain_python "$NOPE" {name} && echo "$brain_py"', NOPE=str(tmp_path / "none.exe"),
              PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", ""))
    assert out.returncode == 0 and Path(out.stdout.strip()).stem.lower() == name.lower()
    assert _sh('brain_python "$NOPE" no-such-python-x; echo "rc=$?"', NOPE=str(tmp_path / "x")).stdout.strip() == \
        "rc=1"


def test_brain_python_skips_the_store_stubs(tmp_path):
    stub = tmp_path / "WindowsApps" / "python3.exe"
    stub.parent.mkdir()
    stub.write_bytes(b"MZ")
    stub.chmod(0o755)
    out = _sh('brain_python "$STUB" "$PY" && echo "$brain_py"', STUB=str(stub), PY=sys.executable)
    assert out.stdout.strip() == sys.executable


def test_the_launchers_do_not_fork_before_python():
    """No $(cat), no $(command -v), no printf | python, no $(cd ...) for the plugin root when Claude Code gives it."""
    for sh in HOOKS.glob("*.sh"):
        if sh.name == "common.sh":   # inject-rules too since wi-brain-hook-timeout-trace (tests/test_inject_rules.py)
            continue
        code = "\n".join(line for line in sh.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#"))
        code = re.sub(r"#.*", "", code)
        for fork in ("$(cat)", "command -v", "| BRAIN_HOOK_T0", '| "$', "$(cd "):
            assert fork not in code, (sh.name, fork)
        if "brain_py" in code:   # guard.sh runs it in run_guard's process substitution (wi-brain-guard-soft-deadline)
            assert re.search(r'^brain_python [^\n]*&& BRAIN_HOOK_T0=\$brain_t0 "\$brain_py" -X utf8 -I ', code, re.M) or (
                re.search(r'^brain_python [^\n]*&& may_run && run_guard ', code, re.M)
                and 'BRAIN_HOOK_T0=$brain_t0 exec "$brain_py" -X utf8 -I ' in code), sh.name


def test_no_hook_imports_urllib_request():
    """paths.installed_checkout (asked by every config read) reads a file: URL with urllib.parse: urllib.request cost
    a hook ~50 ms."""
    code = ("import sys, brain.guards, brain.paths as p; p.bases(); p.installed_checkout(); "
            "print('urllib.request' in sys.modules)")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60,
                         env=dict(os.environ, PYTHONPATH=str(Path(brain.__file__).parents[1])))
    assert out.stdout.strip() == "False", out.stderr


@pytest.mark.parametrize("path", ["brain-clone", "a dir/with %25 percent", "é-accents"])
def test_a_file_url_reads_back_as_its_path(tmp_path, path):
    p = tmp_path / path
    assert paths.file_url_path(p.as_uri()) == p


def test_a_unc_file_url(tmp_path):
    assert paths.file_url_path("file://server/share/brain") == Path("//server/share/brain")


def test_the_registry_is_read_through_libyaml(tmp_path, monkeypatch):
    reg = tmp_path / "projects.yaml"
    reg.write_text("demo: {root: ., production: [.], title: 'é « x »', when: 2026-11-03}\nother: {root: ../o}\n",
                   encoding="utf-8")
    monkeypatch.setenv("BRAIN_PROJECTS", str(reg))
    assert projects.raw() == yaml.safe_load(reg.read_text(encoding="utf-8"))
    seen = []
    real = yaml.load

    def spy(text, Loader):
        seen.append(Loader)
        return real(text, Loader=Loader)

    monkeypatch.setattr(yaml, "load", spy)
    projects.raw()
    assert seen == [getattr(yaml, "CSafeLoader", yaml.SafeLoader)]
    assert graph.load_yaml("a: [1, 2]") == {"a": [1, 2]}


# wi-brain-read-hint-matcher: Claude Code starts the read hint only when the call's path or command names a brain's
# file (the hooks' if conditions), so a call that names none starts no bash at all. Before: every Read, Grep, Bash and
# PowerShell call started bash (on the owner's machine, 4,854 of 4,981 runs in a week stopped at its fast path, each
# a bash start of ~85 ms); after: only Grep (its path is a folder or a glob, which a permission rule cannot match) and
# the calls whose path or command names one.

def _rule(pattern: str, shell: bool) -> re.Pattern:
    """A permission rule's specifier as Claude Code matches it: a file path (gitignore style, ``//`` absolute, ``**/``
    any folders, ``*`` within one) or a shell command (``*`` anything)."""
    if shell:
        return re.compile("^" + ".*".join(map(re.escape, pattern.split("*"))) + "$", re.S)
    body = re.escape(pattern.removeprefix("/")).replace(r"\*\*/", "(?:.*/)?").replace(r"\*", "[^/]*")
    return re.compile("^" + body + "$")


def _readhint_hooks() -> dict[str, list[dict]]:
    engine = json.loads((HOOKS / "hooks.json").read_text(encoding="utf-8"))
    out: dict[str, list[dict]] = {}
    for g in engine["hooks"]["PreToolUse"]:
        out.setdefault(g["matcher"], []).extend(h for h in g["hooks"] if "readhint.sh" in h["command"])
    return {m: hs for m, hs in out.items() if hs}


def _matches(hooks: list[dict], tool: str, value: str) -> int:
    """How many of the hooks a call starts (Claude Code runs every matching one)."""
    n = 0
    for h in hooks:
        m = re.fullmatch(rf"{tool}\((.*)\)", h.get("if") or f"{tool}(*)")
        assert m, h["if"]
        n += bool(_rule(m.group(1), tool != "Read").match(value))
    return n


def _starts(hooks: list[dict], tool: str, value: str) -> bool:
    return _matches(hooks, tool, value) > 0


READS = ["/e/b/notes/graph/nodes/work.yaml", "/e/b/notes/graph/edges/work.yml", "/e/b/notes/decisions.md",
         "/e/b/notes/scientific_decisions.md", "/e/b/notes/journal.md", "/e/b/notes/kanban_graph.md",
         "/e/b/notes/roadmap_graph.md", "/e/b/notes/plan_graph.md", "/e/b/notes/decision_queue.md", "/e/b/FEATURES.md"]
SHELLS = ["grep -n wi-x notes/graph/nodes/work.yaml", "cat notes/decisions.md", "Get-Content notes\\journal.md",
          "head -40 notes/kanban_graph.md", "sls x FEATURES.md", "type notes\\decision_queue.md",
          "rg wi-x notes/graph/edges/work.yaml", "grep -rn wi-x notes/graph", "ls notes/graph/"]


def test_the_read_hint_starts_only_on_a_likely_hit():
    from brain import readhint
    hooks = _readhint_hooks()
    assert set(hooks) == {"Read", "Grep", "Bash", "PowerShell"}
    assert all("if" in h for t in ("Read", "Bash", "PowerShell") for h in hooks[t])
    assert [h.get("if") for h in hooks["Grep"]] == [None]   # a folder or a glob: the bash fast path filters it
    assert {readhint.kind_of(p) for p in READS} == {k for _, k in readhint.KINDS}   # every kind of brain file
    for p in READS:   # every file the hint names starts it, once: the rules do not overlap
        assert _matches(hooks["Read"], "Read", p) == 1, p
    for c in SHELLS:
        assert _matches(hooks["Bash"], "Bash", c) == 1 and _matches(hooks["PowerShell"], "PowerShell", c) == 1, c
    for p in ("/e/b/src/app.py", "/e/b/notes/README.md", "/e/b/notes/graph/schema.yaml", "/e/b/nodes.yaml"):
        assert not _starts(hooks["Read"], "Read", p), p   # a call that names none starts no process
    for c in ("git status", "python -m pytest -q", "gh pr view 12"):
        assert not _starts(hooks["Bash"], "Bash", c), c


def test_what_the_if_conditions_let_through_the_bash_fast_path_still_filters():
    """The if conditions only narrow: each sample they let through still reaches readhint.sh's own filter, so a hit
    the bash fast path saw before, it sees now (the Python hint decides as before)."""
    text = (HOOKS / "readhint.sh").read_text(encoding="utf-8")
    fast = re.search(r"brain_files='([^']+)'", text).group(1)
    for value in READS + SHELLS:
        assert re.search(fast, json.dumps(value)), value



def test_a_stream_start_with_the_wave_quota_gate_on_stays_fast(ada, tmp_path, brain_home):  # noqa: F811
    """wi-brain-wave-quota-gate (review of #222, finding 6): a start_session with usage.guard.wave_quota on reads the
    app's sessions, one pass over the transcript folders and the children's tails: with the caches warm it decides
    in well under the 2 s bound (measured ~40-70 ms on a machine of 204 app sessions), and it imports neither the
    cockpit (~1 s) nor PyYAML."""
    from datetime import timedelta

    from test_governor import NOW, forecast, reading
    from test_wave_quota_gate import START, app_file, child, master, start

    ada({"wave_quota": {"ask_over_pct": 90, "max_streams": 10}, "sessions": 50})   # each start counts
    reading(brain_home, 40)
    forecast(brain_home, 40, pct_h=0.1)
    master(ada)
    for n in (1, 2):
        child(ada, tmp_path, n)
    for n in range(40):   # the machine's other sessions
        app_file(ada, f"local_dddddddd-0000-4000-8000-{n:012d}", f"o-{n}", f"Other {n}", created=NOW - timedelta(days=2))
    assert start(ada) is None   # builds the settings' and the app index's caches
    best = min(_timed(lambda: start(ada)) for _ in range(5))
    assert best < 0.150, f"{best * 1000:.1f} ms"
    code = ("import json, sys; from brain import governor; governor.decide({'session_id': 's-ada', 'cwd': sys.argv[1], "
            f"'tool_name': '{START}', 'tool_input': {{'title': 'x', 'initiation': 'user_asked'}}}}); "
            "print(json.dumps(sorted(m for m in ('brain.cockpit', 'yaml') if m in sys.modules)))")
    out = subprocess.run([sys.executable, "-c", code, str(ada.lab)], capture_output=True, text=True, timeout=60,
                         env=dict(os.environ))
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip().splitlines()[-1]) == []


def test_a_carried_lift_costs_a_fresh_process_a_fraction_of_a_second(two):  # noqa: F811
    """wi-brain-usage-allow-across-machines: allow_scope account loads the stream's modules, in a process of its own
    at each call (measured ~0.2 s on Linux; ~2 ms with the machine scope), only while a quota check holds."""
    two.allow("alpha", 2, "critical")
    two.fetch("beta")
    assert two.hook("beta") is None   # builds the caches
    code = ("import json, sys, time; from datetime import datetime; from brain import governor; "
            "t = time.perf_counter(); out = governor.decide({'session_id': 's', 'cwd': sys.argv[1], 'tool_name': 'Agent', 'tool_input': {}}, "
            "datetime.fromisoformat(sys.argv[2])); "
            "print(json.dumps([out, time.perf_counter() - t, 'brain.accountlift' in sys.modules]))")

    def decided(pct):
        two.quota("beta", pct)
        with two.on("beta"):
            out = subprocess.run([sys.executable, "-c", code, str(two.root), NOW.isoformat()], capture_output=True,
                                 text=True, timeout=60, env=dict(os.environ))
        assert out.returncode == 0, out.stderr
        return json.loads(out.stdout.strip().splitlines()[-1])
    runs = [decided(97) for _ in range(3)]
    assert all(out is None and looked for out, _, looked in runs)
    assert min(took for _, took, _ in runs) < 1.5, runs
    assert decided(50)[2] is False


def _timed(fn):
    t = time.perf_counter()
    fn()
    return time.perf_counter() - t

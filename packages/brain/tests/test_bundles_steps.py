"""brain bundle plan's steps, through bundles.plan on the shipped bundle with Docker faked (test_bundles' Docker and
registry): the cases test_bundles does not reach. Behaviour tests: they hold on the plan before its split into steps
and after."""

import dataclasses

from test_bundles import Docker, _registry

from brain import bundles, stacks


def _rows(p):
    return {r["component"]: r for r in p.rows}


def test_a_component_outside_the_profile_is_named_with_the_command_that_keeps_it(tmp_path, monkeypatch, brain_home):
    reg = _registry(tmp_path, monkeypatch)
    Docker(monkeypatch)
    monkeypatch.setattr(stacks, "profile_off", lambda reg, root=None: {"qdrant": "off", "loki": "off"})
    p = bundles.plan(reg, "sovereign")
    assert p.notes[-1] == ("outside this machine's profile (brain health says OFF when stopped, no alert): loki, "
                           "qdrant; brain profile set --with loki --with qdrant --apply keeps them in it")


def test_without_docker_compose_the_plan_says_the_file_is_not_checked(tmp_path, monkeypatch, brain_home):
    reg = _registry(tmp_path, monkeypatch)
    Docker(monkeypatch)
    monkeypatch.setattr(stacks, "_resolve", lambda argv: None if argv[:2] == ["docker", "compose"] else list(argv))
    p = bundles.plan(reg, "sovereign")
    assert p.problems == [] and "docker compose config OK" not in p.checks
    assert "docker not found: the compose file is not checked" in p.notes


def test_a_failing_compose_config_is_a_problem(tmp_path, monkeypatch, brain_home):
    reg = _registry(tmp_path, monkeypatch)
    Docker(monkeypatch, config=(1, "services.loki: bad"))
    p = bundles.plan(reg, "sovereign")
    assert p.problems == ["docker compose config exited 1: services.loki: bad"]


def test_each_state_gets_its_action_and_a_port_held_by_another_program_a_note(tmp_path, monkeypatch, brain_home):
    reg = _registry(tmp_path, monkeypatch)
    Docker(monkeypatch)
    states = {"loki": ("OK", ""), "qdrant": ("OK", ""), "prometheus": ("STALE", "differs"),
              "otel-collector": ("DOWN", "refused")}
    real = stacks.state
    monkeypatch.setattr(stacks, "state", lambda s, off="": states.get(s.name) or real(s, off))
    monkeypatch.setattr(bundles, "_listening", lambda port: port == 13133)
    p = bundles.plan(reg, "sovereign")
    rows = _rows(p)
    assert rows["qdrant"]["action"] == "up; docker compose up -d recreates it only if its configuration changed"
    assert rows["loki"]["action"] == ("recreated: its brain.config-hash label is new (once, after the engine adds "
                                      "it)")   # no earlier rendering holds the label
    assert rows["prometheus"]["action"] == "recreated (its containers differ from the compose file)"
    assert rows["otel-collector"]["action"] == "started"
    assert ("otel-collector is not up but 127.0.0.1:13133 answers: another program holds it, or the container is "
            "still starting") in p.notes


def test_an_up_component_whose_mounted_file_changed_is_recreated(tmp_path, monkeypatch, brain_home):
    reg = _registry(tmp_path, monkeypatch)
    Docker(monkeypatch)
    monkeypatch.setattr(stacks, "state", lambda s, off="": ("OK", ""))
    target = bundles.target("sovereign")
    target.mkdir(parents=True)
    (target / "otelcol.yaml").write_text("an older configuration\n", encoding="utf-8")
    p = bundles.plan(reg, "sovereign")
    assert p.files["otelcol.yaml"] == "changed"
    assert _rows(p)["otel-collector"]["action"] == "recreated: its mounted configuration changed (otelcol.yaml)"


def test_a_component_waits_for_the_token_then_its_dependents_wait_for_it(tmp_path, monkeypatch, brain_home):
    reg = _registry(tmp_path, monkeypatch)
    Docker(monkeypatch)
    monkeypatch.setattr(bundles, "require_token", lambda: ["otel-collector"])
    monkeypatch.setattr(bundles, "_token_ok", lambda: False)
    monkeypatch.setattr(bundles, "_secret_ok", lambda f: True)
    deps = dict(reg)
    deps["qdrant"] = dataclasses.replace(reg["qdrant"], depends_on=["docker", "otel-collector"])
    p = bundles.plan(deps, "sovereign")
    assert p.waiting["otel-collector"].startswith("the machine's token ")
    assert p.waiting["otel-collector"].endswith(" (brain ipc token --init)")
    assert p.waiting["qdrant"] == "otel-collector" and "grafana" not in p.waiting
    assert _rows(p)["qdrant"]["action"] == "waits for otel-collector"
    assert "otel-collector" not in p.pull and "qdrant" not in p.pull

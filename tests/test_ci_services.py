"""Contract checks for the disposable integration stack. No Docker needed here."""

from types import SimpleNamespace

import pytest

from scripts import ci_services as ci


def test_require_one_loopback_port():
    assert ci.port_address("127.0.0.1:42750\n") == "127.0.0.1:42750"
    for address in (
        "127.0.0.1:0",
        "127.0.0.1:65536",
        "0.0.0.0:5432",
        "127.0.0.1:12\n127.0.0.1:14",
        "example.org:5432",
    ):
        with pytest.raises(ValueError, match="loopback"):
            ci.port_address(address)


def test_disposable_project_survives_failed_start(monkeypatch):
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.setenv("GEOMIND_DSN", "external")
    monkeypatch.setenv("COMPOSE_PROJECT_NAME", "existing")
    stack = ci.Stack()
    assert stack.project.startswith("geomindci") and stack.project != ci.Stack().project
    calls = []

    def fake(cmd, **kwargs):
        calls.append(cmd)
        assert cmd[cmd.index("-p") + 1] == stack.project
        assert "GEOMIND_DSN" not in kwargs["env"]
        assert "COMPOSE_PROJECT_NAME" not in kwargs["env"]
        if "up" in cmd:
            raise RuntimeError("start failed")
        return SimpleNamespace(stdout="")

    monkeypatch.setattr(ci.subprocess, "run", fake)
    with pytest.raises(RuntimeError, match="start failed"):
        stack.run(["unused"])
    assert len(calls) == 2 and "down" in calls[-1] and "--volumes" in calls[-1]


def test_integration_command_propagates_failure_and_cleans_up(monkeypatch):
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    stack = ci.Stack()
    calls = []
    monkeypatch.setattr(stack, "compose", lambda *args: calls.append(args))
    monkeypatch.setattr(stack, "settings", lambda: {"GEOMIND_VERIFY_WAREHOUSE": "1"})

    def fake(cmd, **kwargs):
        assert kwargs["env"]["GEOMIND_VERIFY_WAREHOUSE"] == "1"
        return SimpleNamespace(returncode=0 if "--seed" in cmd else 17)

    monkeypatch.setattr(ci.subprocess, "run", fake)
    assert stack.run(["pytest"]) == 17
    assert [call[0] for call in calls] == ["up", "ps", "down"]

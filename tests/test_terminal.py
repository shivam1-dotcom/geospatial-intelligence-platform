"""Check commands against the shipped releases and isolate all incidental writes."""

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from geomind.cli import app
from geomind.terminal import STUDY, replay


def invoke(*args: str):
    result = CliRunner().invoke(app, list(args))
    assert result.exit_code == 0, (result.output[-500:], result.exception)
    return result.stdout


@pytest.mark.parametrize(("model", "horizon"), [("lightgbm", 60), ("poisson", 30), ("xgboost", 15)])
def test_native_offline_forecast(tmp_path, monkeypatch, model, horizon):
    if model == "xgboost":
        pytest.importorskip("xgboost")
    monkeypatch.setenv("GEOMIND_HOME", str(tmp_path))
    data = json.loads(
        invoke(
            "forecast",
            "--model",
            model,
            "--horizon",
            str(horizon),
            "--zone",
            "230",
            "--zone",
            "132",
        )
    )
    assert data["source"] == "release" and data["model"] == model
    assert list(data["counts"]) == ["230", "132"]
    assert datetime.fromisoformat(data["issue"]) - datetime.fromisoformat(
        data["observed_through"]
    ) == timedelta(minutes=15)
    for key, v in data["counts"].items():
        assert 0 <= data["lower"][key] <= v <= data["upper"][key]
    if model == "lightgbm":
        assert data["counts"]["230"] == pytest.approx(212.16, abs=0.01)
    assert len(data["artifact_sha256"]) == 64
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(
    "args",
    [
        ["--profile", "dev"],
        ["--profile", "unknown"],
        ["--horizon", "25"],
        ["--city", "unavailable"],
        ["--model", "unknown"],
        ["--source", "unknown"],
        ["--source", "fit", "--model", "poisson"],
        ["--source", "release", "--profile", "full"],
        ["--index", "17466", "--horizon", "60"],
        ["--index", "0"],
        ["--zone", "230", "--zone", "230"],
    ],
)
def test_no_silent_fallback(args, tmp_path, monkeypatch):
    monkeypatch.setenv("GEOMIND_HOME", str(tmp_path))
    status = CliRunner().invoke(app, ["forecast", *args])
    assert status.exit_code == 2, (args, status.output)


def test_bounded_replay_subsets_and_time(tmp_path, monkeypatch):
    monkeypatch.setenv("GEOMIND_HOME", str(tmp_path))
    from geomind import terminal

    waits = []
    monkeypatch.setattr(terminal.time, "sleep", waits.append)
    frames = list(replay(STUDY, 14660, 2, 60, 60, None, [230, 132]))
    assert len(waits) == 1 and 0 <= waits[0] <= 15
    for frame in frames:
        assert frame["historical"] and frame["zone_ids"] == [230, 132]
        assert len(frame["released"]["pickups"]) == 2 and len(frame["forecast"]["lower"]) == 2
        released = datetime.fromisoformat(frame["released"]["end"])
        assert released == datetime.fromisoformat(frame["forecast"]["observed_through"])
        assert datetime.fromisoformat(frame["issue"]) - released == timedelta(minutes=15)
        assert all(r["zone"] in frame["zone_ids"] for r in frame["released"]["reviews"])
    assert frames[1]["index"] == 14661
    lines = invoke(
        "replay",
        "--index",
        "14660",
        "--horizon",
        "60",
        "--steps",
        "2",
        "--zone",
        "230",
        "--zone",
        "132",
    )
    assert [json.loads(s) for s in lines.splitlines()] == frames
    for pair in [
        ["--speed", "5"],
        ["--steps", "673"],
        ["--horizon", "45"],
        ["--index", "17467", "--steps", "2"],
    ]:
        result = CliRunner().invoke(app, ["replay", *pair])
        assert result.exit_code == 2 and not result.stdout.startswith("{")


def test_brief_cli_and_saved_id(tmp_path):
    record = tmp_path / "decision.json"
    document = tmp_path / "decision.html"
    args = ["report", "--zone", "230", "--simulate", "--output", str(record)]
    summary = json.loads(invoke(*args))
    report = json.loads(record.read_bytes())
    assert summary["id"] == report["id"] and report["summary"]["pickups"] == 163
    run = ["report", "--request", str(record), "--output", str(document)]
    json.loads(invoke(*run))
    assert report["id"] in document.read_text("utf8")
    record.write_text(json.dumps({**report, "id": "changed"}))
    assert CliRunner().invoke(app, run).exit_code == 2
    assert CliRunner().invoke(app, ["report", "--output", str(tmp_path / "a.txt")]).exit_code == 2


def test_route_and_placement_examples(tmp_path):
    out = tmp_path / "route.json"
    invoke("route", "directions", "examples/route.json", "--output", str(out))
    route = json.loads(out.read_bytes())
    assert route["metric"] == "time" and 1 <= len(route["routes"]) <= 3
    plan = json.loads(invoke("sites", "allocate", "examples/hospital.json"))
    assert plan["feasible"] and plan["best"]["within"] >= plan["individual_ranking"]["within"]


@pytest.mark.real
@pytest.mark.skipif(
    not Path("data/models/full/latest.json").is_file(),
    reason="Requires the full locally trained model",
)
def test_local_fit_and_zone_subset(monkeypatch):
    monkeypatch.setenv("GEOMIND_HOME", "data")
    args = ["forecast", "--profile", "full", "--zone", "230"]
    local = json.loads(invoke(*args))
    assert local["source"] == "fit" and list(local["counts"]) == ["230"]
    assert local["counts"]["230"] > 0
    for extra in [["--zone", "230"], ["--index", "17467"]]:
        assert CliRunner().invoke(app, [*args, *extra]).exit_code == 2

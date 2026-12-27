import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from geomind.streaming import cli
from geomind.streaming.events import Event, Trip
from geomind.streaming.store import Store


def example(i: int) -> Event:
    t = datetime(2024, 6, 1, 3, tzinfo=UTC) + timedelta(minutes=15 * i)
    return Event(
        study="audit",
        source="tlc",
        key=str(i),
        occurred_at=t,
        available_at=t + timedelta(minutes=30),
        data=Trip(zone=1),
    )


@pytest.mark.parametrize("speed", [1, 10, 60, 360])
def test_timed_publish_flushes_before_sleep(monkeypatch, speed):
    monkeypatch.setattr(cli, "monotonic", lambda: 500.0)
    checks = []
    with Store() as db:
        sink = db.consumer("events")

        def delay(dt: float):
            checks.append((dt, len(sink.pending("tlc"))))

        monkeypatch.setattr(cli, "sleep", delay)
        for batch in cli.paced([example(0), example(0), example(1)], speed):
            db.publish("tlc", batch)
        assert checks == [(0.0, 0), (900 / speed, 2)]
        assert sink.drain("tlc") == {"accepted": 2, "duplicate": 1, "retries": 0}


def test_cli_real_archive_and_bounded_reader(tmp_path: Path):
    runner = CliRunner()
    state = ["--state", str(tmp_path / "log.sqlite")]

    def invoke(*args):
        result = runner.invoke(cli.app, [*args, *state])
        assert result.exit_code == 0, result.output
        return json.loads(result.output)

    n = invoke("publish", "--start", "2024-06-18T00:00:00-04:00")["acknowledged"]
    assert n >= 2 * 263 + 76 + 5 + 1
    assert invoke("consume", "--limit", "1")["received"] == 1
    assert invoke("consume")["counts"]["accepted"] == n - 1
    assert invoke("consume")["received"] == 0
    info = invoke("inspect", "--kind", "zone", "--limit", "263")
    assert len(info["windows"]) == 263 and info["offsets"][0]["accepted"] == n
    for options in [
        ["--start", "2024-06-18"],
        ["--start", "2024-06-18T00:00:00-04:00", "--speed", "7"],
        ["--start", "2024-06-18T00:00:00-04:00", "--horizon", "42"],
    ]:
        result = runner.invoke(cli.app, ["publish", *options, *state])
        assert result.exit_code == 2

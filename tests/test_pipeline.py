"""Exercise real data in a disposable directory without changing the selected run."""

import json
import shutil
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from backend.snapshot import Snapshot
from geomind.cli import app
from geomind.config import Settings
from geomind.export_run import export_run, predict_issue
from geomind.forecasting.train import latest, train
from geomind.geospatial.explore import explore
from geomind.geospatial.zones import zone_path
from geomind.io import checksum
from geomind.publish import publish_history


def test_offline_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    monkeypatch.setenv("GEOMIND_HOME", str(tmp_path))
    for args in (
        ["init"],
        ["data", "list"],
        ["optimize", "--vehicles", "500"],
        ["simulate", "--scenario", "heavy-rain"],
    ):
        result = runner.invoke(app, args)
        assert result.exit_code == 0, result.output
        payload = json.loads(result.output)
        if args[0] == "optimize":
            assert sum(payload["allocation"]["allocated"]) == 500
        if args[0] == "simulate":
            assert payload["parameters"]["volume_multiplier"] == 1.2
            assert payload["parameters"]["slowdown"] == 1.4
            c = payload["comparison"]
            assert c["simulated_requests"] > c["observed_pickups"]
    assert runner.invoke(app, ["simulate", "--scenario", "invalid"]).exit_code != 0


@pytest.mark.real
@pytest.mark.skipif(
    not Path("data/gold/dev/manifest.json").exists(),
    reason="Prepare the January development study first",
)
def test_train_reproduce_and_publish(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = Settings(home=tmp_path, profile="dev", threads=2)
    cfg.init()
    shutil.copytree("data/gold/dev", cfg.gold)
    shutil.copyfile(zone_path(Path("data")), zone_path(tmp_path))
    analysis = explore(cfg, permutations=19)
    assert len(analysis["zones"]) == 58
    monkeypatch.setenv("GEOMIND_HOME", str(tmp_path))
    monkeypatch.setenv("GEOMIND_PROFILE", "dev")
    cli = CliRunner()
    features = cli.invoke(app, ["features", "generate", "--limit", "1000"])
    assert features.exit_code == 0, features.output
    run = train(cfg, (60,), rounds=6)
    first, details = latest(cfg)
    assert run["id"] == details["id"]
    assert train(cfg, (60,), rounds=6)["created"] == run["created"]
    digest = checksum(first / "60/lightgbm.txt")
    repeat = train(cfg, (60,), rounds=6, force=True)
    assert digest == checksum(first / "60/lightgbm.txt")
    assert run["metrics"]["60"]["test"] == repeat["metrics"]["60"]["test"]
    out = tmp_path / "replay"
    publish_history(cfg, out)
    export_run(cfg, out, evidence=tmp_path / "evidence")
    data = Snapshot(out)
    index = data.meta["default_index"]
    online = predict_issue(cfg, index)
    archived = data.forecasts.at(index, 60, "lightgbm")[0]
    np.testing.assert_allclose(list(online["counts"].values()), archived, rtol=1e-6)
    assert (tmp_path / "evidence/models/nyc/60/lightgbm.txt").is_file()
    (first / "60/lightgbm.txt").write_text("deliberately broken test artifact")
    with pytest.raises(ValueError, match="integrity"):
        latest(cfg)

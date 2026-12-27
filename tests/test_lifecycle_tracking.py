"""Use actual local MLflow tables, artifacts and registered versions when installed."""

import pytest

from geomind.forecasting.features import Features
from geomind.lifecycle.ledger import Ledger
from geomind.lifecycle.tracking import configure, reconcile, track


@pytest.mark.optional
def test_mlflow_round_trip(panel, tmp_path, monkeypatch):
    monkeypatch.delenv("GEOMIND_MLFLOW_URI", raising=False)
    monkeypatch.setenv("MLFLOW_DISABLE_TELEMETRY", "true")
    monkeypatch.setenv("MLFLOW_DISABLE_AGENT_HINT", "1")
    mlflow = pytest.importorskip("mlflow")
    uri, registry = mlflow.get_tracking_uri(), mlflow.get_registry_uri()
    try:
        ledger = Ledger(tmp_path)
        f = Features(panel)
        a = track(ledger, f, 60, 80, 1)
        b = track(ledger, f, 60, 120, 1)
        assert a["id"] != b["id"] and b["version"] > a["version"]
        assert track(ledger, f, 60, 80, 1) == a
        settings = dict(f=f, minutes=60, actor="test owner", reason="MLflow integration")
        ledger.change(a["id"], action="promote", expected=0, **settings)
        assert reconcile(ledger)["champion"] == a["version"]
        ledger.change(b["id"], action="promote", expected=1, **settings)
        assert reconcile(ledger)["champion"] == b["version"]
        ledger.change(a["id"], action="rollback", expected=2, **settings)
        assert reconcile(ledger)["challenger"] == b["version"]
        client = configure(tmp_path).MlflowClient()
        assert client.get_model_version_by_alias(a["name"], "Champion").run_id == a["run_id"]
        run = client.get_run(b["run_id"])
        assert run.info.status == "FINISHED" and "selection_model_mae" in run.data.metrics
        assert run.data.params["dataset"] == "toy"
        client.set_model_version_tag(a["name"], str(a["version"]), "release", "changed")
        with pytest.raises(ValueError, match="identity"):
            reconcile(ledger)
        assert ledger.status()["active"] == a["id"]
    finally:
        mlflow.set_tracking_uri(uri)
        mlflow.set_registry_uri(registry)

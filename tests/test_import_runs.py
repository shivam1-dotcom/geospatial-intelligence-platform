import pytest

from geomind.io import read_json
from geomind.lifecycle.package import location
from geomind.lifecycle.serving import catalog
from infra.containers.import_runs import EXPERIMENT, SOURCE, metrics, mirror


def test_import_metrics_preserve_selection_and_readiness_denominators():
    for receipt in catalog(SOURCE)["versions"]:
        card = read_json(location(SOURCE, receipt["id"]) / "card.json")
        scores = metrics(card, receipt)
        assert scores["fit_seconds"] == receipt["fit_seconds"]
        assert scores["selection_model_n"] == scores["selection_week_n"]
        assert scores["selection_model_n"] > scores["readiness_model_n"]
        assert scores["readiness_model_mean_width"] > 0
        assert "selection_model_mase" not in scores


@pytest.mark.optional
def test_mlflow_import_downloads_and_checks_the_real_artifacts(tmp_path, monkeypatch):
    mlflow = pytest.importorskip("mlflow")
    monkeypatch.delenv("GEOMIND_MLFLOW_URI", raising=False)
    uri, registry = mlflow.get_tracking_uri(), mlflow.get_registry_uri()
    try:
        assert mirror(tmp_path) == dict(inserted=2, verified=2)
        assert mirror(tmp_path) == dict(inserted=0, verified=2)
        exp = mlflow.get_experiment_by_name(EXPERIMENT)
        client = mlflow.MlflowClient()
        runs = client.search_runs([exp.experiment_id])
        assert len(runs) == 2
        assert all(r.data.tags["origin"] == "historical import" for r in runs)
        client.set_tag(runs[0].info.run_id, "source_revision", "altered")
        with pytest.raises(ValueError, match="identity"):
            mirror(tmp_path)
    finally:
        mlflow.set_tracking_uri(uri)
        mlflow.set_registry_uri(registry)

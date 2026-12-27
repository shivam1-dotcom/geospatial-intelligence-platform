"""Mirror the exported historical model cards into a local MLflow experiment."""

import os
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

from geomind.io import checksum
from geomind.lifecycle.package import load_package, location, require_eligible
from geomind.lifecycle.serving import catalog
from geomind.lifecycle.tracking import configure, experiment

EXPERIMENT = "NYC historical releases"
SOURCE = Path("models/operations")
LOCAL = "http://127.0.0.1:5000"


def metrics(card: dict, receipt: dict) -> dict[str, float]:
    scores = {k: receipt[k] for k in ("fit_seconds", "elapsed_seconds")}
    for stage in ("selection", "readiness"):
        for method, row in card["validation"][stage].items():
            scores.update({f"{stage}_{method}_{k}": v for k, v in row.items() if v is not None})
    return scores


def verify_copy(client: Any, run_id: str, folder: Path, receipt: dict, scores: dict) -> None:
    run = client.get_run(run_id)
    if (
        run.data.tags.get("release") != receipt["id"]
        or run.data.tags.get("source_run") != receipt["run_id"]
        or run.data.tags.get("source_revision") != receipt["revision"]
        or any(run.data.metrics.get(k) != v for k, v in scores.items())
    ):
        raise ValueError("Historical run identity or metrics changed")
    with tempfile.TemporaryDirectory() as target:
        for name in ("card.json", "model.txt"):
            copied = Path(client.download_artifacts(run_id, "package/" + name, target))
            if checksum(copied) != checksum(folder / name):
                raise ValueError("Historical artifact changed")


def mirror(home: Path, source: Path = SOURCE) -> dict[str, int]:
    """Designed for one importer. Recheck existing copies instead of appending duplicates."""
    state = catalog(source)
    mlflow = configure(home)
    exp = experiment(home, EXPERIMENT)
    client = mlflow.MlflowClient()
    counts = {"inserted": 0, "verified": 0}
    for receipt in state["versions"]:
        release = receipt["id"]
        card, _ = load_package(source, release)
        if card["sha256"] != receipt["artifact_sha256"]:
            raise ValueError("Catalog and package differ")
        spec = card["contract"]
        require_eligible(card, spec)
        folder = location(source, release)
        scores = metrics(card, receipt)
        previous = client.search_runs(
            [exp],
            filter_string=f"tags.release = '{release}' AND attributes.status = 'FINISHED'",
            max_results=2,
        )
        if len(previous) > 1:
            raise ValueError("Ambiguous historical copies")
        if previous:
            verify_copy(client, previous[0].info.run_id, folder, receipt, scores)
        else:
            with mlflow.start_run(
                experiment_id=exp,
                run_name=f"Historical LightGBM v{receipt['version']} · {card['rounds']} rounds",
                tags={
                    "origin": "historical import",
                    "release": release,
                    "source_run": receipt["run_id"],
                    "source_revision": receipt["revision"],
                    "source_completed_utc": receipt["completed_utc"],
                    "source_version": str(receipt["version"]),
                },
            ) as run:
                mlflow.log_params(
                    {
                        **card["parameters"],
                        **{f"host_{k}": v for k, v in receipt["hardware"].items()},
                        **spec["period"],
                        "dataset": spec["dataset"],
                        "feature_version": spec["feature_version"],
                        "policy": spec["policy"],
                        "horizon": spec["horizon"],
                        "training_rows": card["training_rows"],
                    }
                )
                mlflow.log_metrics(scores)
                mlflow.log_dict(receipt, "execution.json")
                for name in ("model.txt", "card.json"):
                    mlflow.log_artifact(str(folder / name), artifact_path="package")
                verify_copy(client, run.info.run_id, folder, receipt, scores)
            counts["inserted"] += 1
        counts["verified"] += 1
    return counts


def ready() -> None:
    with httpx.Client(base_url=LOCAL, timeout=4, trust_env=False) as api:
        deadline = time.monotonic() + 180
        while time.monotonic() < deadline:
            try:
                if api.get("/health").status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(2)
    raise TimeoutError("Tracking service unavailable")


if __name__ == "__main__" and os.getenv("GEOMIND_IMPORT_HISTORY", "true").lower() == "true":
    ready()
    os.environ["GEOMIND_MLFLOW_URI"] = LOCAL
    with tempfile.TemporaryDirectory() as root:
        print(mirror(Path(root)))

"""MLflow is the experiment and model catalog. Publish only native LightGBM releases."""

import os
import tempfile
from importlib.metadata import version
from pathlib import Path
from typing import Any

import numpy as np

from geomind.forecasting.features import Features
from geomind.io import checksum, read_json
from geomind.lifecycle.gates import contract, digest, gates, predict
from geomind.lifecycle.ledger import Ledger
from geomind.lifecycle.package import load_package, location, train_candidate


def configure(home: Path) -> Any:
    """Use an isolated local SQL database unless an operator configures a tracking server."""
    os.environ.setdefault("MLFLOW_ENABLE_ARTIFACTS_PROGRESS_BAR", "false")
    os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
    import mlflow

    home.mkdir(parents=True, exist_ok=True)
    uri = (
        os.getenv("GEOMIND_MLFLOW_URI")
        or "sqlite:///" + (home.resolve() / "mlflow.sqlite").as_posix()
    )
    mlflow.set_tracking_uri(uri)
    mlflow.set_registry_uri(uri)
    return mlflow


def experiment(home: Path, name: str) -> str:
    mlflow = configure(home)
    previous = mlflow.get_experiment_by_name(name)
    if previous:
        return str(previous.experiment_id)
    if os.getenv("GEOMIND_MLFLOW_URI"):
        return str(mlflow.create_experiment(name))
    dest = home.resolve() / "artifacts" / name
    return str(mlflow.create_experiment(name, artifact_location=dest.as_uri()))


def artifact_check(mlflow: Any, receipt: dict, home: Path) -> None:
    """Pull the exact registered version and compare content before serving or aliasing."""
    identifier = receipt["id"]
    card, _ = load_package(home, identifier)
    model_uri = f"models:/{receipt['name']}/{receipt['version']}"
    client = mlflow.MlflowClient()
    registered = client.get_model_version(receipt["name"], str(receipt["version"]))
    if (
        registered.status != "READY"
        or registered.run_id != receipt["run_id"]
        or registered.tags.get("release") != identifier
    ):
        raise ValueError("MLflow version is not ready or its identity changed")
    with tempfile.TemporaryDirectory() as path:
        package = Path(
            mlflow.artifacts.download_artifacts(
                run_id=receipt["run_id"], artifact_path="package", dst_path=path
            )
        )
        if (
            checksum(package / "model.txt") != card["sha256"]
            or digest(read_json(package / "card.json")) != identifier
        ):
            raise ValueError("MLflow package failed integrity checks")
        directory = Path(mlflow.artifacts.download_artifacts(artifact_uri=model_uri, dst_path=path))
        if checksum(directory / "model.lgb") != receipt["mlflow_native_sha256"]:
            raise ValueError("MLflow native booster changed")


def track(ledger: Ledger, f: Features, minutes: int, rounds: int, threads: int = 2) -> dict:
    """Fit inside an MLflow run. Retain failed gate metrics for comparison."""
    home = ledger.home
    spec = contract(f, minutes)
    name = f"geomind-nyc-{minutes}m-" + digest(spec)[:16]
    mlflow = configure(home)
    from lightgbm import Booster
    from mlflow.models import infer_signature

    experiment_id = experiment(home, name)
    with mlflow.start_run(experiment_id=experiment_id, run_name=f"LightGBM {rounds} rounds") as run:
        mlflow.log_params(
            dict(
                dataset=spec["dataset"],
                feature_version=spec["feature_version"],
                policy=spec["policy"],
                contract=digest(spec),
                horizon=minutes,
                rounds=rounds,
                **spec["period"],
            )
        )
        tracked = train_candidate(home, f, minutes, rounds, threads)
        identifier = tracked["id"]
        card, model = load_package(home, identifier)
        gates_passed = all(gates(card["validation"]).values())
        mlflow.set_tags(
            {
                "release": identifier,
                "source_revision": tracked["revision"],
                "validated": str(gates_passed).lower(),
            }
        )
        mlflow.log_params(card["parameters"])
        mlflow.log_params({"host_" + k: v for k, v in tracked["hardware"].items()})
        mlflow.log_metrics({k: tracked[k] for k in ("fit_seconds", "elapsed_seconds")})
        for window in ("selection", "readiness"):
            for key in ("model", "week"):
                metrics = card["validation"][window][key]
                mlflow.log_metrics(
                    {window + "_" + key + "_" + m: x for m, x in metrics.items() if x is not None}
                )
        mlflow.log_dict(tracked, "execution.json")
        mlflow.log_artifacts(str(location(home, identifier)), artifact_path="package")
        for existing in ledger.status()["versions"]:
            if existing["id"] == identifier:
                artifact_check(mlflow, existing, home)
                mlflow.set_tag("repeat_of", existing["run_id"])
                return existing

        t = np.full(f.N, f.bounds("validation", minutes)[0], dtype=int)
        x = f.design(t, np.arange(f.N), minutes)
        expected = predict(model, x)
        signature = infer_signature(x, expected.astype(np.float64))
        info = mlflow.lightgbm.log_model(
            model,
            name="demand",
            signature=signature,
            metadata={"release": identifier, "dataset": spec["dataset"]},
            pip_requirements=[
                f"{k}=={card['versions'][k]}"
                for k in ("lightgbm", "numpy", "pandas", "scipy", "scikit-learn")
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            native = (
                Path(mlflow.artifacts.download_artifacts(artifact_uri=info.model_uri, dst_path=tmp))
                / "model.lgb"
            )
            restored = Booster(model_file=str(native))
            if not np.array_equal(expected, predict(restored, x)):
                raise ValueError("MLflow native round trip changed predictions")
            native_sha = checksum(native)
        link = mlflow.register_model(
            info.model_uri,
            name,
            tags={"release": identifier, "validated": str(gates_passed).lower()},
        )
        receipt = tracked | dict(
            name=name,
            run_id=run.info.run_id,
            version=int(link.version),
            experiment_id=experiment_id,
            logged_model_id=info.model_id,
            artifact_sha256=card["sha256"],
            mlflow=version("mlflow"),
            mlflow_native_sha256=native_sha,
            checked_points=len(x),
        )
        artifact_check(mlflow, receipt, home)
        mlflow.log_dict(receipt, "catalog.json")
        ledger.record(receipt)
    return receipt


def reconcile(ledger: Ledger) -> dict:
    """Mirroring is retryable. A network failure cannot silently roll the service back."""
    mlflow = configure(ledger.home)
    client = mlflow.MlflowClient()
    generation, champion, challenger = ledger.targets()
    for alias, target in (("Champion", champion), ("Challenger", challenger)):
        if target:
            artifact_check(mlflow, target, ledger.home)
            name = target["name"]
            client.set_registered_model_alias(name, alias, str(target["version"]))
            result = client.get_model_version_by_alias(name, alias)
            if int(result.version) != target["version"] or result.run_id != target["run_id"]:
                raise ValueError("Alias verification failed")
    ledger.mirrored(generation, champion["version"], challenger["version"] if challenger else None)
    return ledger.status()["aliases"][-1]

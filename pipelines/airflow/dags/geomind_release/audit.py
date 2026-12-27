"""Audit a historical bundle independently, without importing its producer or serving code."""

import gzip
import hashlib
import json
import os
import subprocess
import tempfile
from datetime import UTC, date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
TRIALS = ("forecast.json", "challenger.json", "xgboost.json")


def sha(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf8"))


def root() -> Path:
    return Path(os.getenv("GEOMIND_ROOT", Path(__file__).resolve().parents[4])).resolve()


def directory() -> Path:
    return root() / os.environ.get("GEOMIND_RELEASE_DIR", "data/sample/nyc")


def build() -> dict:
    """A rebuild is explicit and goes to a staging directory distinct from the reference."""
    profile = os.environ.get("GEOMIND_REBUILD", "")
    path = directory().resolve()
    if not profile:
        return {"mode": "verify"}
    if profile not in ("dev", "full") or not path.is_relative_to(
        (root() / "runs" / "builds").resolve()
    ):
        raise ValueError("Specify dev or full and a staging directory below runs/builds")
    executable = Path(os.environ["GEOMIND_EXECUTABLE"])
    if not executable.is_absolute() or not executable.is_file():
        raise ValueError("Configure an installed GeoMind application executable")
    subprocess.run(
        [str(executable), "build-study", "--profile", profile, "--output", str(path)],
        cwd=root(),
        check=True,
        timeout=14400,
    )
    return {"mode": "rebuild", "profile": profile}


def inventory(home: Path) -> dict:
    snapshot = read(home / "snapshot.json")
    members = dict(snapshot["files"])
    if not {"zones.geojson.gz", "history.npz"}.issubset(members):
        raise ValueError("Incomplete snapshot manifest")
    members["snapshot.json"] = sha(home / "snapshot.json")
    for name in TRIALS:
        if name != "forecast.json" and not (home / name).is_file():
            continue
        trial = read(home / name)
        if trial["dataset"] != snapshot["dataset"]:
            raise ValueError("Mismatched dataset")
        members[name] = sha(home / name)
        files = trial["files"] if name == "forecast.json" else {trial["file"]: trial["sha256"]}
        if name == "forecast.json" and set(files) != {
            "replay-15.npz",
            "replay-30.npz",
            "replay-60.npz",
        }:
            raise ValueError("Missing forecast horizon")
        expected = {"challenger.json": "stgcn", "xgboost.json": "xgboost"}
        if name != "forecast.json" and (
            trial["name"] != expected[name] or trial["file"] != "replay-" + trial["name"] + ".npz"
        ):
            raise ValueError("Unexpected challenger filename")
        if set(members).intersection(files):
            raise ValueError("Duplicate manifest entry")
        members.update(files)
    for f, digest in members.items():
        if (
            Path(f).name != f
            or not (home / f).resolve().is_relative_to(home.resolve())
            or sha(home / f) != digest
        ):
            raise ValueError("Archive checksum or path mismatch")
    release = hashlib.sha256(json.dumps(members, sort_keys=True).encode()).hexdigest()
    return dict(dataset=snapshot["dataset"], release=release, files=len(members))


def verify_counts(home: Path) -> dict:
    import numpy as np

    meta = read(home / "snapshot.json")
    calendar = meta["period"]
    dates = [
        date.fromisoformat(calendar[k])
        for k in ("start", "validation", "calibration", "test", "end")
    ]
    if dates != sorted(set(dates)) or meta["timezone"] != "America/New_York":
        raise ValueError("Invalid chronology")
    instants = [datetime.combine(day, time.min, NY).astimezone(UTC) for day in dates]
    width = meta["minutes"] * 60
    bins = int((instants[-1] - instants[0]).total_seconds() / width)
    split = int((instants[-2] - instants[0]).total_seconds() / width)
    ids = meta["zone_ids"]
    with gzip.open(home / "zones.geojson.gz") as geo:
        zone_ids = [f["properties"]["zone_id"] for f in json.load(geo)["features"]]
    if zone_ids != ids:
        raise ValueError("Inconsistent zone order")
    if (
        width != 900
        or bins != meta["bins"]
        or split != meta["test_start"]
        or datetime.fromisoformat(meta["start_utc"]) != instants[0]
        or len(ids) != len(set(ids))
        or calendar["availability_lag_bins"] != 1
    ):
        raise ValueError("Study timeline or zone order mismatch")
    with np.load(home / "history.npz", allow_pickle=False) as archive:
        y = archive["pickups"]
        arrivals = archive["arrivals"]
    if (
        y.shape != (bins, len(ids))
        or arrivals.shape != y.shape
        or y.dtype.kind != "i"
        or arrivals.dtype.kind != "i"
        or y.min() < -1
        or arrivals.min() < -1
    ):
        raise ValueError("Invalid count matrix")
    missing = int((y < 0).sum())
    accepted = int(y.sum(dtype="int64")) + missing
    if accepted != meta["total"] or missing != meta["missing_cells"]:
        raise ValueError("Historical counts differ from the manifest")
    if meta["profile"] == "full" and sum(s["accepted"] for s in meta["sources"]) != accepted:
        raise ValueError("Historical counts differ from retained trips")
    return dict(
        dataset=meta["dataset"],
        bins=bins,
        split=split,
        zones=len(ids),
        accepted=accepted,
        missing=missing,
        zeros=int((y == 0).sum()),
    )


def verify_predictions(home: Path) -> dict:
    import numpy as np

    meta = read(home / "snapshot.json")
    study = read(home / "forecast.json")
    split, stop = meta["test_start"], meta["bins"]
    if study["available_after_bins"] != 1:
        raise ValueError("Incorrect lag")
    edges = study["edges"]
    if not np.isfinite(edges).all() or sorted(set(edges)) != edges:
        raise ValueError("Invalid prediction strata")
    with np.load(home / "history.npz", allow_pickle=False) as source:
        history = source["pickups"][split:]
    if (history < 0).any():
        raise ValueError("Incomplete test grid. Investigate the archive before release.")
    scores = []
    for horizon in (15, 30, 60):
        key = str(horizon)
        h = horizon // 15
        actual = np.lib.stride_tricks.sliding_window_view(history, h, axis=0).sum(axis=-1)
        book = study["horizons"][key]
        if (
            set(book["validation"]) != set(book["test"])
            or set(book["calibration"]) != set(book["test"])
            or not all(np.isfinite(s["mae"]) and s["mae"] >= 0 for s in book["validation"].values())
        ):
            raise ValueError("Incomplete validation results")
        if book["champion"] != min(
            book["validation"], key=lambda m: (book["validation"][m]["mae"], m)
        ):
            raise ValueError("Published selection differs from validation MAE")

        def score(
            model: str,
            values: np.ndarray,
            cal: dict,
            metrics: dict,
            run: str,
            actual: np.ndarray = actual,
            horizon: int = horizon,
        ) -> None:
            if (
                not np.isfinite(values).all()
                or (values < 0).any()
                or values.ndim != 2
                or values.shape[1] != actual.shape[1]
                or len(values) > len(actual)
                or values.size != metrics["n"]
                or not values.size
            ):
                raise ValueError("Invalid prediction support")
            widths = cal["widths"]
            if (
                cal["level"] != 0.9
                or len(widths) != len(edges) + 1
                or min(widths) < 0
                or not np.isfinite(widths).all()
            ):
                raise ValueError("Invalid conformal calibration")
            observed = actual[: len(values)]
            delta = observed - values
            mae = float(np.abs(delta).mean())
            q = np.take(widths, np.digitize(values, edges))
            coverage = float((np.abs(delta) <= q).mean())
            if (
                not np.isfinite([metrics["mae"], metrics["coverage"]]).all()
                or abs(mae - metrics["mae"]) > 1e-5
                or abs(coverage - metrics["coverage"]) > 1e-5
            ):
                raise ValueError(f"Prediction replay failed for {model} at {horizon} min")
            scores.append(
                dict(
                    model=model, run=run, horizon=horizon, n=values.size, mae=mae, coverage=coverage
                )
            )

        with np.load(home / f"replay-{horizon}.npz", allow_pickle=False) as z:
            if set(z.files) != set(book["test"]):
                raise ValueError("Inconsistent published model names")
            for model in sorted(z.files):
                values = z[model]
                if values.shape != history.shape or not np.isnan(values[len(actual) :]).all():
                    raise ValueError("Prediction past the complete horizon")
                score(
                    model,
                    values[: len(actual)],
                    book["calibration"][model],
                    book["test"][model],
                    study["id"],
                )
        for file in TRIALS[1:]:
            if not (home / file).exists():
                continue
            extra = read(home / file)
            if extra["start"] != split or not split < extra["stop"] <= stop:
                raise ValueError("Challenger period mismatch")
            recipe = extra["horizons"][key]
            with np.load(home / extra["file"], allow_pickle=False) as z:
                part = z[key]
            if len(part) != min(len(actual), extra["stop"] - split):
                raise ValueError("Challenger horizon mismatch")
            score(extra["name"], part, recipe["calibration"], recipe["test"], extra["id"])
    return dict(
        dataset=meta["dataset"], evaluations=scores, scored_values=sum(s["n"] for s in scores)
    )


def attest(home: Path, output: Path, version: dict, counts: dict, scores: dict) -> dict:
    """Recheck the exact bytes before atomically writing a receipt. No model promotion."""
    if (
        version != inventory(home)
        or counts["dataset"] != version["dataset"]
        or scores["dataset"] != version["dataset"]
        or not scores["evaluations"]
    ):
        raise ValueError("Study changed during validation")
    report = dict(version=version, counts=counts, predictions=scores, validator=sha(Path(__file__)))
    output.mkdir(parents=True, exist_ok=True)
    target = output / (version["release"] + ".json")
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf8", dir=output, delete=False) as fp:
        json.dump(report, fp, indent=2, sort_keys=True, allow_nan=False)
        fp.write("\n")
    Path(fp.name).replace(target)
    return {"release": version["release"], "sha256": sha(target)}

"""Verified offline material for investigation. No training or graph stack required."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

from geomind.anomalies.quality import Quality
from geomind.anomalies.ranks import ALPHA, COLUMNS, review
from geomind.anomalies.workload import BANDS, METHODS
from geomind.environment.release import FILES as ENVIRONMENT
from geomind.environment.release import load_arrays
from geomind.io import read_json, verify_bundle

LABEL = {
    "ensemble": "Five-family ensemble",
    "z": "Z score",
    "mad": "Median deviation",
    "isolation": "Isolation Forest",
    "lof": "Local outlier factor",
    "svm": "One-class SVM",
    "dense": "Dense autoencoder",
    "lstm": "LSTM autoencoder",
    "cusum": "Cumulative shift",
    "spatial": "Spatial contrast",
    "rolling": "Rolling reference",
    "conditional": "Conditional model",
    "station": "Site history",
    "link": "Link history",
}
NAMES = {
    "june": "Pickups · June",
    "july": "Pickups · July",
    "travel": "Link travel time",
    "pm25": "Air · PM2.5",
    "precip_mm": "Precipitation",
}
SENSORS = ("travel", "pm25", "precip_mm")
TLC = "NYC TLC Yellow Taxi"


@dataclass(frozen=True)
class Method:
    reference: np.ndarray
    direction: np.ndarray
    tail: np.ndarray
    support: int | np.ndarray
    cutoff: float
    comparison: str
    denominator: int = 1

    def history_size(self, i: int, j: int) -> int:
        if isinstance(self.support, int):
            return self.support
        if self.support.ndim == 1:
            return int(self.support[j])
        return int(self.support[i, j])

    def overview(self, key: str) -> dict:
        return {
            "id": key,
            "name": LABEL[key],
            "comparison": self.comparison,
            "up": int((self.direction > 0).sum()),
            "down": int((self.direction < 0).sum()),
            "cutoff": self.cutoff,
        }


@dataclass(frozen=True)
class Layer:
    key: str
    release: str
    sites: list[dict]
    first: str
    interval: int
    unit: str
    source: str
    notice: str
    threshold: float
    observed: np.ndarray
    quality: np.ndarray
    methods: dict[str, Method]
    evidence: dict[str, np.ndarray]
    model: str | None = None

    def __post_init__(self) -> None:
        size = self.observed.shape
        if (
            self.observed.ndim != 2
            or len(self.sites) != size[1]
            or not self.methods
            or self.quality.shape != size
            or len(self.ids) != len(set(self.ids))
            or self.interval not in (15, 1440)
            or size[0] % self.daily
        ):
            raise ValueError("Invalid geography, timeline or quality mask")
        usable = self.quality == int(Quality.OK)
        if np.any(usable & ~np.isfinite(self.observed)):
            raise ValueError("A missing observation was accepted")
        for m in self.methods.values():
            if not all(x.shape == size for x in (m.tail, m.reference, m.direction)):
                raise ValueError("Mismatched review dimensions")
            if (
                np.any(m.direction[~usable])
                or not np.isin(m.direction, (-1, 0, 1)).all()
                or not np.isfinite(m.reference[usable]).all()
                or not np.array_equal(usable, np.isfinite(m.tail))
                or (m.tail[usable] <= 0).any()
                or (m.tail[usable] > m.denominator).any()
            ):
                raise ValueError("Inconsistent review values")

    @property
    def ids(self) -> list[str]:
        return [s["id"] for s in self.sites]

    @property
    def daily(self) -> int:
        return 1440 // self.interval

    @property
    def start(self) -> date:
        return date.fromisoformat(self.first[:10])

    @property
    def last(self) -> date:
        return self.start + timedelta(days=len(self.observed) // self.daily - 1)

    def stamp(self, i: int) -> str:
        if not 0 <= i < len(self.observed):
            raise ValueError("Time outside the selected archive")
        if self.daily == 1:
            return (self.start + timedelta(days=int(i))).isoformat()
        # Published quarter-hour periods lie entirely in summer time.
        return (
            datetime.fromisoformat(self.first) + timedelta(minutes=int(i) * self.interval)
        ).isoformat()

    def column(self, site: str) -> int:
        try:
            return self.ids.index(site)
        except ValueError as exc:
            raise ValueError("Unknown location in this archive") from exc

    def rule(self, method: str | None) -> tuple[str, Method]:
        key = method if method is not None else next(iter(self.methods))
        if key not in self.methods:
            raise ValueError("Unknown method for this archive")
        return key, self.methods[key]

    def context(self) -> dict:
        return {
            "id": self.key,
            "name": NAMES[self.key],
            "release": self.release,
            "first": str(self.start),
            "last": str(self.last),
            "interval": self.interval,
            "steps": len(self.observed),
            "unit": self.unit,
            "source": self.source,
            "notice": self.notice,
            "threshold": self.threshold,
            "sites": self.sites,
            "model": self.model,
            "gaps": int(np.count_nonzero(self.quality)),
            "methods": [m.overview(k) for k, m in self.methods.items()],
        }


def geography(zones: list[dict], order: list[int]) -> list[dict]:
    if [r["zone_id"] for r in zones] != order:
        raise ValueError("Incompatible zone order")
    return [
        {
            "id": str(r["zone_id"]),
            "name": r["name"],
            "borough": r["borough"],
            "point": [r["lon"], r["lat"]],
        }
        for r in zones
    ]


def winter(method: str) -> str:
    period = "May 17–31" if method == "ensemble" else "May 1–16"
    return (
        f"January–February weekday and clock mean ±30 minutes. Rank within this zone in {period}."
    )


def june(root: Path, dataset: str, zones: list[dict], pickups: np.ndarray, first: str) -> Layer:
    meta = verify_bundle(root, ("signals.npz", "ranks.npz"))
    if (
        meta["source"]["dataset"] != dataset
        or meta["methods"] != list(COLUMNS)
        or meta["start"] != first
        or meta["stop"] > len(pickups)
    ):
        raise ValueError("Incorrect history for this review study")
    sites = geography(zones, meta["source"]["zone_ids"])
    x = load_arrays(root / "signals.npz")
    y = pickups[meta["first"] : meta["stop"]]
    ref = x["mean"][x["key"]]
    delta = y - ref
    z = delta / x["sd"][x["key"]]
    directions = np.sign(delta).astype("int8")
    methods = {}
    ranks = load_arrays(root / "ranks.npz")
    for key in ("ensemble", *COLUMNS[:-1]):
        denominator = int(meta["denominators"][COLUMNS.index(key)])
        tail = ranks[key]
        decision = directions * review(tail / denominator, delta, z, meta["alpha"])
        if np.count_nonzero(decision) != meta["reviews"][key]["reviews"] or (
            key == "ensemble" and not np.array_equal(decision, x["direction"])
        ):
            raise ValueError("Original decision could not be reproduced")
        methods[key] = Method(
            ref, decision, tail, denominator - 1, meta["alpha"], winter(key), denominator
        )
    return Layer(
        "june",
        meta["id"],
        sites,
        first,
        15,
        "pickups",
        TLC,
        meta["notice"],
        4,
        y,
        np.zeros_like(y, dtype="int8"),
        methods,
        {**x, "z": z},
        meta["id_fit"],
    )


def july(root: Path, dataset: str, zones: list[dict], previous: str) -> Layer:
    meta = verify_bundle(root, ("july.npz",))
    if meta["dataset"] != dataset or meta["previous"] != previous:
        raise ValueError("Incompatible July release")
    sites = geography(zones, meta["zone_ids"])
    x = load_arrays(root / "july.npz")
    y = x["observed"]
    methods = {}
    for key in ("conditional", "rolling", *METHODS[:2]):
        history: int | np.ndarray
        if key in meta["calibration"]:
            ref = x[key]
            n = meta["calibration"][key]["support"]
            history = np.asarray(n, dtype=np.int32)[np.digitize(ref, BANDS)]
            label = (
                "Poisson model using concurrent activity elsewhere"
                if key == "conditional"
                else "Four earlier matching weekdays ±15 minutes"
            )
            comparison = (
                label + ". Rank by expected count band in June 1–15. Workload set June 16–30."
            )
        else:
            ref = x["winter"]
            history = 1440 if key == "ensemble" else 1536
            comparison = winter(key)
        direction = x["flag_" + key]
        if np.count_nonzero(direction) != meta["workload"][key]["reviews"]:
            raise ValueError("Invalid July workload")
        methods[key] = Method(
            ref, direction, x["tail_" + key], history, meta["cutoffs"][key], comparison
        )
    return Layer(
        "july",
        meta["id"],
        sites,
        meta["first"],
        15,
        "pickups",
        TLC,
        meta["notice"],
        4,
        y,
        np.zeros_like(y, dtype="int8"),
        methods,
        {},
        meta["model"],
    )


def monitors(root: Path, traffic: Path, environment: Path) -> dict[str, Layer]:
    m = verify_bundle(root, tuple(f"{s}.npz" for s in SENSORS))
    road = verify_bundle(traffic, ("links.json", "recorders.json", "replay.npz"))
    stations = verify_bundle(environment, ENVIRONMENT)
    result = {}
    for key in SENSORS:
        d = m["layers"][key]
        link = key == "travel"
        records = read_json(traffic / "links.json") if link else stations["daily"]["stations"][key]
        if d["id"] != (road if link else stations)["id"] or d["columns"] != [
            str(r["id"]) for r in records
        ]:
            raise ValueError("Incompatible measurement geography")
        sites = []
        for r in records:
            if link:
                points = r["geometry"]["coordinates"]
                sites.append({**r, "id": str(r["id"]), "point": points[len(points) // 2]})
            else:
                sites.append(r)
        x = load_arrays(root / f"{key}.npz")
        method = Method(
            x["reference"], x["direction"], x["tail"], x["support"], ALPHA, d["calibration"]
        )
        result[key] = Layer(
            key,
            m["id"],
            sites,
            d["start"],
            d["interval"],
            d["unit"],
            d["source"],
            d["notice"],
            d["threshold"],
            x["observed"],
            x["quality"],
            {"link" if link else "station": method},
            x,
            d["model"],
        )
    return result

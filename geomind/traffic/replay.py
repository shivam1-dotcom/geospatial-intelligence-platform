"""Read-only historical DOT replay. No training libraries needed at request time."""

from functools import cached_property
from pathlib import Path

import numpy as np

from geomind.io import read_json, verify_bundle
from geomind.traffic.behavior import response
from geomind.traffic.features import clock_key, iso_at
from geomind.traffic.prepare import BINS, TEST


def numbers(values: np.ndarray, decimals: int = 2) -> list[float | None]:
    return [round(float(x), decimals) if np.isfinite(x) else None for x in values]


class Replay:
    def __init__(self, root: Path):
        self.meta = verify_bundle(root, ("links.json", "recorders.json", "replay.npz"))
        self.links = read_json(root / "links.json")
        self.sites = read_json(root / "recorders.json")
        self.index = {link["id"]: i for i, link in enumerate(self.links)}
        self.root = root
        self.k = clock_key(BINS)[TEST:]
        if (
            len(self.index) != self.meta["links"]
            or len(self.k) != self.meta["steps"]
            or len(self.sites) != self.meta["recorder_sites"]
        ):
            raise ValueError("Traffic archive dimensions differ")
        self.reference = np.array(self.meta["features"]["reference_mph"])

    @cached_property
    def arrays(self) -> dict[str, np.ndarray]:
        with np.load(self.root / "replay.npz", allow_pickle=False) as data:
            values = dict(data)
        if values["speed"].shape != (len(self.k), len(self.index)):
            raise ValueError("Invalid speed array")
        return values

    def snapshot(self, t: int, model: str | None = None, link: int | None = None) -> dict:
        model = model or self.meta["primary"]
        if not 0 <= t < len(self.k) or model not in self.meta["models"]:
            raise ValueError("Invalid replay interval or estimator")
        if link is not None and link not in self.index:
            raise ValueError("Unknown sensor ID")
        data = self.arrays
        y = data["seconds"][t]
        obs = np.isfinite(y)
        speed = data["speed"][t]
        ratio = speed / self.reference
        z = data["z"][t]
        pred = data["pred_" + model][t]
        radius = data["radius_" + model]
        matched = np.isfinite(pred) & obs
        slow = ratio < 0.6
        result = {
            "id": self.meta["id"],
            "t": t,
            "issue": iso_at(TEST + t),
            "end": iso_at(TEST + t + 1),
            "model": model,
            "link_ids": [row["id"] for row in self.links],
            "samples": data["samples"][t].tolist(),
            "mph": numbers(speed),
            "ratio": numbers(ratio, 4),
            "seconds": numbers(y),
            "expected": numbers(data["expected_seconds"][self.k[t]]),
            "robust_z": numbers(z),
            "prediction": numbers(pred),
            "lower": numbers(np.maximum(5, pred - radius)),
            "upper": numbers(np.minimum(3600, pred + radius)),
            "summary": {
                "observed": int(obs.sum()),
                "slow": int(slow.sum()),
                "unusual_delays": int((z >= 3.5).sum()),
                "paired": int(matched.sum()),
                "issued": int(np.isfinite(pred).sum()),
                "median_mph": round(float(np.median(speed[obs])), 1) if obs.any() else None,
                "mae_seconds": round(float(np.abs(y[matched] - pred[matched]).mean()), 2)
                if matched.any()
                else None,
            },
        }
        if link is not None:
            j = self.index[link]
            start = max(0, t - 95)
            window = slice(start, t + 1)
            result["history"] = {
                "link": link,
                "first": iso_at(TEST + start),
                "seconds": numbers(data["seconds"][window, j]),
                "prediction": numbers(data["pred_" + model][window, j]),
                "speed": numbers(data["speed"][window, j]),
            }
        return result

    def shock(self, t: int, link: int, delay: float, steps: int) -> dict:
        if link not in self.index or not 0 <= t < len(self.k):
            raise ValueError("Unknown link or time")
        params = self.meta["features"]["propagation"]
        effect = response(self.arrays["matrix"], params, self.index[link], delay, steps)
        initial = self.arrays["seconds"][t, self.index[link]]
        if not np.isfinite(initial):
            raise ValueError("No observed source travel time for this scenario")
        return {
            "id": self.meta["id"],
            "kind": "simulation",
            "link": link,
            "t": t,
            "delay": delay,
            "observed_seconds": float(initial),
            "shocked_seconds": round(float(initial) * (1 + delay), 2),
            "link_ids": [row["id"] for row in self.links],
            "change_fraction": effect.round(6).tolist(),
            "times": [iso_at(TEST + t + i) for i in range(steps + 1)],
            "method": params,
        }

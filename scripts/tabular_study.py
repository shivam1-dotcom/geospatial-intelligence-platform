"""One-command controlled comparisons. Results include both successes and failures of transfer."""

import argparse
from pathlib import Path

from geomind.config import Settings
from geomind.io import read_json, write_json
from geomind.research.benchmark import Spec, evaluate
from geomind.research.paired import Daily, pool


def cases(profile: str) -> list[Spec]:
    full = profile == "full"
    seeds = [42, 11, 97] if full else [42]
    horizons = [60, 15, 30] if full else [60]
    plans = [
        Spec("lightgbm", variant, 60, seed)
        for seed in seeds
        for variant in ("standard", "without-neighbors", "weather")
    ]
    plans.extend(
        Spec(method, minutes=minutes)
        for minutes in horizons
        for method in ("xgboost", "catboost", "negative-binomial", "forest")
    )
    plans.extend(
        Spec("lightgbm", variant, holdout=area)
        for area in ("Queens", "Brooklyn")
        for variant in ("transfer", "cold-start")
    )
    return plans


def contrasts(report: dict) -> dict:
    specs = [r["config"]["spec"] for r in report["results"]]

    def subset(variant: str, borough: str | None = None) -> Daily:
        selected = [
            row["daily"]
            for row, s in zip(report["results"], specs, strict=True)
            if s["method"] == "lightgbm" and s["variant"] == variant and s["holdout"] == borough
        ]
        return pool(
            [Daily(d["dates"], np.asarray(d["totals"]), np.asarray(d["counts"])) for d in selected]
        )

    import numpy as np

    standard = subset("standard")
    output = {
        "with_minus_without_neighbor_lags": standard.contrast(subset("without-neighbors")),
        "weather_minus_standard": subset("weather").contrast(standard),
    }
    for borough in ("Queens", "Brooklyn"):
        output["warm_minus_cold_" + borough] = subset("transfer", borough).contrast(
            subset("cold-start", borough)
        )
    return output


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--profile", choices=("dev", "full"), default="full")
    args = p.parse_args()
    cfg = Settings(profile=args.profile)
    dest = Path("reports") / f"tabular-{args.profile}.json"
    runs = evaluate(cfg, cases(args.profile), dest)
    result = read_json(dest)
    result["contrasts"] = contrasts(result)
    write_json(dest, result)

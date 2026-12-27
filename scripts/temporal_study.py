"""Seasonal comparison, rolling-origin tuning and quantile bands on the verified full panel."""

import argparse
import gc
import time
from importlib.metadata import version
from pathlib import Path

from threadpoolctl import threadpool_limits

from geomind.config import Settings
from geomind.forecasting.features import Features
from geomind.forecasting.train import revision, train_horizon
from geomind.io import checksum, read_json, write_json
from geomind.lake.panel import Panel
from geomind.research.seasonal import city
from geomind.research.validation import quantiles, tune


def execute(cfg: Settings, items: list[str]) -> None:
    root = cfg.home / "extended" / cfg.profile
    study = read_json(cfg.gold / "manifest.json")["dataset"]
    f = None
    with threadpool_limits(limits=cfg.threads):
        for item in items:
            start = time.perf_counter()
            print("Starting", item, flush=True)
            code = revision()
            path = root / item
            if item == "sarima":
                result, predictions = city(cfg)
                predictions.to_csv("reports/hourly-forecast.csv", index=False, lineterminator="\n")
            else:
                if f is None:
                    f = Features(Panel.read(cfg))
                if item == "rolling":
                    result = tune(cfg, f)
                elif item == "quantile":
                    result = quantiles(cfg, f, path)
                else:
                    result = train_horizon(f, int(item), path, cfg.threads)
            details = {
                "dataset": study,
                "revision": code,
                "method": item,
                "threads": cfg.threads,
                "seed": cfg.study.seed,
                "seconds": round(time.perf_counter() - start, 3),
                "versions": {
                    name: version(name)
                    for name in ("numpy", "lightgbm", "statsmodels", "optuna", "pandas")
                },
                "study": cfg.study.model_dump(mode="json"),
                "results": result,
                "artifacts": {p.name: checksum(p) for p in path.glob("*") if p.is_file()},
            }
            write_json(Path("reports") / f"extended-{item}.json", details)
            print("Completed", item, details["seconds"], flush=True)
            gc.collect()


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    options = ["sarima", "rolling", "quantile", "180", "1440"]
    args.add_argument("--methods", nargs="+", choices=options, default=options)
    execute(Settings(profile="full"), args.parse_args().methods)

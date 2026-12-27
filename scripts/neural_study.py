"""Run the prespecified graph factorial and time-series controls, one fit at a time."""

import argparse
import gc
from pathlib import Path

from geomind.config import Settings
from geomind.io import write_json
from geomind.research.train import Options, train


def study(cfg: Settings, path: Path, seeds: list[int]) -> None:
    if not seeds or len(set(seeds)) != len(seeds):
        raise ValueError("Use distinct seeds")
    full = cfg.profile == "full"
    fits = []
    for seed in seeds:
        for connected in (True, False):
            for weather in (False, True):
                fits.append(
                    Options(
                        seed=seed,
                        connected=connected,
                        weather=weather,
                        epochs=6 if full else 4,
                        max_times=1536 if full else 768,
                    )
                )
    controls = (
        ("gru", "tcn") if full else ("gru", "tcn", "lstm", "tft", "nbeats", "gcn", "gat", "dcrnn")
    )
    for name in controls:
        fits.append(
            Options(
                model=name, seed=seeds[0], epochs=6 if full else 4, max_times=1536 if full else 768
            )
        )
    rows = []
    for options in fits:
        r = train(cfg, options)
        print(
            "Scored",
            r["id"],
            options.model,
            "graph",
            options.connected,
            "weather",
            options.weather,
            "seed",
            options.seed,
            flush=True,
        )
        rows.append({"id": r["id"], "options": r["config"]["options"]})
        write_json(
            path,
            {
                "profile": cfg.profile,
                "dataset": r["config"]["dataset"],
                "planned": len(fits),
                "runs": rows,
            },
        )
        gc.collect()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("full", "dev"), default="full")
    parser.add_argument("--seeds", type=int, nargs="+")
    args = parser.parse_args()
    cfg = Settings(profile=args.profile)
    study(
        cfg,
        cfg.home / "research" / cfg.profile / "study.json",
        args.seeds or ([42, 11, 97] if cfg.profile == "full" else [42]),
    )

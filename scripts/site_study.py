"""Run the prespecified weight, threshold, and portfolio sensitivity study."""

import platform
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.stats import spearmanr
from threadpoolctl import threadpool_limits

from geomind.io import checksum, write_json
from geomind.sites.contracts import Allocation, Screen
from geomind.sites.service import Sites
from geomind.sites.types import PROFILES


def score_study(sites: Sites, business: str) -> dict:
    variants = {}
    for method, minutes in [("weighted", 10), ("topsis", 10), ("topsis", 5), ("topsis", 15)]:
        result = sites.screen(Screen(business=business, minutes=minutes, method=method))
        ordering = result["sites"]
        key = f"{method}_{minutes}"
        variants[key] = {
            "ranking": [s["id"] for s in ordering],
            "leaders": [
                {
                    k: s[k]
                    for k in (
                        "id",
                        "name",
                        "area",
                        "score",
                        "rank_range",
                        "win_fraction",
                        "top5_fraction",
                        "strengths",
                        "limitations",
                    )
                }
                for s in ordering[:5]
            ],
            "weights": result["weights"],
            "stability": result["stability"],
            "existing": result["existing"],
        }
    main = variants["topsis_10"]["ranking"]
    for variant in variants.values():
        ranking = variant["ranking"]
        variant["overlap_first5"] = len(set(ranking[:5]) & set(main[:5]))
        variant["spearman_vs_topsis_10"] = float(
            spearmanr(range(len(ranking)), [ranking.index(i) for i in main]).statistic
        )
    return variants


def run(root: Path = Path("data/sample")) -> dict:
    s = Sites(root / "osm-nyc" / "sites", root / "census")
    with threadpool_limits(limits=1):
        start = perf_counter()
        scores = {k: score_study(s, k) for k in PROFILES}
        scoring = perf_counter() - start
        networks = []
        for kind, p, include in (("hospital", 3, True), ("charging", 2, True), ("hub", 2, False)):
            for objective in ("max_cover", "p_median"):
                tic = perf_counter()
                result = s.allocate(
                    Allocation(business=kind, p=p, objective=objective, include_existing=include)
                )
                assert result["feasible"]
                best, individual = result["best"], result["individual_ranking"]
                assert (
                    best["within"] >= individual["within"] - 1.0e-4
                    if objective == "max_cover"
                    else best["mean_minutes"] <= individual["mean_minutes"] + 1.0e-6
                )
                assert result["sets_evaluated"] == (9880 if p == 3 else 780)
                result["wall_seconds"] = perf_counter() - tic
                result["selected_names"] = [s.candidates[s.ids[k]]["name"] for k in best["ids"]]
                networks.append(result)
                print(
                    kind,
                    objective,
                    round(best["within"]),
                    round(best["mean_minutes"], 4),
                    flush=True,
                )
    return {
        "archive": s.meta["id"],
        "scores": scores,
        "networks": networks,
        "ranking_seconds": scoring,
        "attribution": s.meta["attribution"],
        "license": s.meta["license"],
        "notice": s.meta["notice"],
        "context": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "threads": 1,
            "code": {f.name: checksum(f) for f in sorted(Path("geomind/sites").glob("*.py"))},
        },
        "interpretation": "Weight perturbations are conditional scenario frequencies. They exclude sampling, map and market uncertainty.",
    }


if __name__ == "__main__":
    write_json(Path("reports/site-study.json"), run())

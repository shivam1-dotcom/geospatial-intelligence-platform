"""Paired policy comparisons, resampling whole issue dates to preserve within-day dependence."""

from pathlib import Path

import numpy as np
import pandas as pd

from backend.planning import inputs
from backend.snapshot import Snapshot
from geomind.fleet.contracts import POLICIES, Scenario
from geomind.fleet.dispatch import plan, summarize
from geomind.fleet.simulation import generate, replay
from geomind.io import write_json


def run() -> None:
    data = Snapshot(Path("data/sample/nyc"))
    seeds = [11, 42, 97]
    hours = [8, 12, 18, 22]
    rows = []
    for midnight in range(data.meta["test_start"], data.meta["bins"], 96):
        for hour in hours:
            t = midnight + hour * 4
            body = Scenario(index=t, vehicles=1500, horizon=60)
            context = inputs(data, body)
            actions = {policy: plan(context, body, policy) for policy in POLICIES}
            for seed in seeds:
                event = generate(
                    data.pickups[t : t + 4],
                    data.training_flows,
                    context,
                    body.model_copy(update={"seed": seed}),
                )
                for policy, allocation in actions.items():
                    result = summarize(allocation, context, body, policy)
                    record = replay(event, allocation, context.minutes, 60)
                    rows.append(
                        {"date": data.stamp(t)[:10], "hour": hour, "seed": seed, **result, **record}
                    )
    df = pd.DataFrame(rows)
    df.to_csv("reports/fleet-paired.csv", index=False)
    paired = df.pivot_table(values="served", index="date", columns="policy")
    rng = np.random.default_rng(42)
    draws = rng.integers(0, len(paired), size=(5000, len(paired)))
    result = {}
    for policy in POLICIES:
        sample = df[df.policy == policy]
        metrics = (
            sample[
                [
                    "served",
                    "simulated_shortfall",
                    "requests",
                    "service_rate",
                    "utilization",
                    "moved",
                    "empty_km",
                    "cost",
                    "solver_ms",
                ]
            ]
            .mean()
            .round(5)
            .to_dict()
        )
        for reference in ("stay", "forecast"):
            diff = (paired[policy] - paired[reference]).to_numpy()
            low, high = np.quantile(diff[draws].mean(axis=1), [0.025, 0.975])
            metrics["vs_" + reference] = {
                "mean_served_delta": float(diff.mean()),
                "paired_day_bootstrap_95": [float(low), float(high)],
            }
        result[policy] = metrics
    write_json(
        Path("reports/fleet-study.json"),
        {
            "dataset": data.meta["dataset"],
            "run": data.forecasts.info["id"] if data.forecasts.info else None,
            "template": body.model_dump(),
            "seeds": seeds,
            "local_hours": hours,
            "days": len(paired),
            "pairs": len(df) // len(POLICIES),
            "results": result,
        },
    )
    print(df.groupby("policy")[["served", "empty_km", "cost", "utilization"]].mean().round(3))


if __name__ == "__main__":
    run()

"""Compare typical speeds, episodes of delay and conditional associations."""

import numpy as np
import pandas as pd

from geomind.traffic.features import Panel, clock_key, lag, pooled, typical
from geomind.traffic.prepare import TEST, TRAIN


def propagation(
    p: Panel, typical_seconds: np.ndarray, train: int = TRAIN, test: int = TEST
) -> dict:
    """One-step conditional log-delay association. Bound the response to a shock."""
    from scipy.optimize import lsq_linear

    obs = p.n > 0
    centered = np.where(obs, np.log(p.seconds / typical_seconds[clock_key(len(obs))]), 0.0)
    history = np.clip(centered, -2, 2)
    near, mass = pooled(history, obs, p.matrix)
    features = np.stack([lag(history), lag(near)], axis=-1)
    mask = obs & lag(obs) & (lag(mass) > 0)
    x = features[:train][mask[:train]]
    y = history[:train][mask[:train]]
    if len(y) < 10:
        raise ValueError("Insufficient paired road windows for propagation")
    own = lsq_linear(x[:, :1], y, bounds=(0, 0.99)).x
    coeff = lsq_linear(x, y, bounds=(0, 0.99)).x
    coeff *= min(1.0, 0.99 / max(float(coeff.sum()), 1.0e-9))
    xt = features[test:][mask[test:]]
    yt = history[test:][mask[test:]]
    if len(yt) == 0:
        raise ValueError("No observed test pairs")
    return {
        "self": float(coeff[0]),
        "neighbors": float(coeff[1]),
        "self_only": float(own[0]),
        "train_n": len(y),
        "test_n": len(yt),
        "test_self_mae_log": float(np.mean(np.abs(yt - xt[:, 0] * own[0]))),
        "test_spatial_mae_log": float(np.mean(np.abs(yt - xt @ coeff))),
        "assumption": "One-time slowdown in the last observed interval. Subsequent log deviations use the same fitted weights. Endpoint proximity is an association, without a causal direction.",
    }


def response(
    w: np.ndarray, parameters: dict, node: int, delay: float, steps: int = 4
) -> np.ndarray:
    """Deviations relative to an unchanged forecast trajectory with a fixed graph."""
    if not 0 <= node < len(w) or not 0 <= delay <= 3 or not 1 <= steps <= 8:
        raise ValueError("Invalid shock")
    effect = np.zeros(len(w))
    effect[node] = np.log1p(delay)
    out = [effect]
    for _ in range(steps):
        effect = parameters["self"] * effect + parameters["neighbors"] * (w @ effect)
        out.append(effect)
    return np.expm1(np.stack(out))


def summary(p: Panel, train: int = TRAIN, test: int = TEST) -> tuple[dict, dict[str, np.ndarray]]:
    """Freeze clusters and speed reference on the training month. Describe held-out periods."""
    from sklearn.cluster import KMeans
    from sklearn.metrics import silhouette_score

    nt, n = p.seconds.shape
    if not 7 * 96 <= train < test < nt or n < 6:
        raise ValueError("Require at least six links and three periods")
    med, mad = typical(p.seconds, train)
    reference = np.nanquantile(p.speed[:train], 0.85, axis=0)
    typical_speed, _ = typical(p.speed, train)
    profile = np.median(typical_speed.reshape(48, 4, n), axis=1).T / reference[:, None]
    model = KMeans(n_clusters=5, random_state=42, n_init=20).fit(profile)
    order = np.argsort(-model.cluster_centers_.mean(axis=1))
    labels = np.argsort(order)[model.labels_]
    k = clock_key(nt)[test:]
    target = p.seconds[test:]
    # Impose a minimum variation to avoid unbounded scores in flat reference histories.
    scale = np.maximum(np.maximum(15, med[k] * 0.10), mad[k])
    z = (target - med[k]) / scale
    ratio = p.speed[test:] / reference
    obs = p.n[test:] > 0
    share = np.divide(
        ((ratio < 0.6) & obs).sum(axis=0),
        obs.sum(axis=0),
        where=obs.sum(axis=0) > 0,
        out=np.zeros(n),
    )
    hours = np.arange(test, nt) % 96 // 4
    weekend = k >= 96
    peak = ((hours >= 7) & (hours < 10)) | ((hours >= 16) & (hours < 19))
    periods = {}
    for label, mask in {
        "am_pm": ~weekend & peak,
        "off_peak": ~weekend & ~peak,
        "weekend": weekend,
    }.items():
        available = obs[mask]
        if not available.any():
            continue
        periods[label] = {
            "n": int(available.sum()),
            "median_mph": float(np.nanmedian(p.speed[test:][mask])),
            "median_speed_ratio": float(np.nanmedian(ratio[mask])),
            "slow_share": float((ratio[mask][available] < 0.6).mean()),
        }
    clusters = []
    for j, i in enumerate(order):
        clusters.append(
            {
                "id": j + 1,
                "n": int((labels == j).sum()),
                "hourly_ratio": model.cluster_centers_[i].round(5).tolist(),
            }
        )
    data = {
        "reference_mph": reference.tolist(),
        "clusters": clusters,
        "silhouette": float(silhouette_score(profile, labels)),
        "groups": (labels + 1).tolist(),
        "periods": periods,
        "observed": obs.sum(axis=0).tolist(),
        "slow_share": share.tolist(),
        "delays": (z >= 3.5).sum(axis=0).tolist(),
        "propagation": propagation(p, med, train, test),
    }
    return data, {
        "z": z.astype("f"),
        "expected_seconds": med.astype("f"),
        "matrix": p.matrix.astype("f"),
    }


def recorders(frame: pd.DataFrame) -> list[dict]:
    """Keep requests, directions and sites separate. Report support for each clock hour."""
    frame = frame.copy()
    frame["hour"] = frame.stamp.dt.hour
    out = []
    for key, group in frame.groupby(
        ["requestid", "segmentid", "direction", "lon", "lat"], sort=True, dropna=False
    ):
        request, segment, direction, lon, lat = key
        hours = group.groupby("hour").vehicles.agg(["median", "size"]).reindex(range(24))
        row = group.iloc[0]
        out.append(
            {
                "segment": str(segment),
                "request": str(request),
                "direction": str(direction),
                "point": [round(float(lon), 6), round(float(lat), 6)],
                "street": str(row.street),
                "borough": str(row.boro),
                "from": str(row.fromst),
                "to": str(row.tost),
                "first": group.stamp.min().isoformat(),
                "last": group.stamp.max().isoformat(),
                "days": int(group.stamp.dt.date.nunique()),
                "n": len(group),
                "median": float(group.vehicles.median()),
                "p90": float(group.vehicles.quantile(0.9)),
                "hourly": [float(x) if pd.notna(x) else None for x in hours["median"]],
                "support": hours["size"].fillna(0).astype(int).tolist(),
            }
        )
    if sum(row["n"] for row in out) != len(frame):
        raise ValueError("Incomplete recorder grouping")
    return out

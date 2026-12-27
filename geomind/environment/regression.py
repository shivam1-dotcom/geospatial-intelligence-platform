"""Cross-sectional spatial error analysis for the September 2023 surface snapshot."""

from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.sparse import csr_matrix, eye
from scipy.sparse.linalg import splu
from threadpoolctl import threadpool_limits

from geomind.environment.tracts import land_layer
from geomind.io import checksum, fingerprint, read_json, staged, write_json

LABELS = ("intercept", "ndvi", "ndbi", "log_density", "east", "north")


def graph(coords: np.ndarray, k: int):
    from libpysal.weights import KNN

    if (
        len(coords) <= k
        or k < 1
        or coords.ndim != 2
        or coords.shape[1] != 2
        or len(np.unique(coords, axis=0)) != len(coords)
    ):
        raise ValueError("Expected unique tract support coordinates and feasible k")
    w = KNN.from_array(coords, k=k, silence_warnings=True).symmetrize()
    w.transform = "r"
    return w


def moran(e: np.ndarray, w: csr_matrix, draws: int = 499) -> dict:
    """Permutation reference for residual structure. Descriptive after estimating parameters."""
    z = e - e.mean()
    scale = float(z @ z)
    if scale < 1e-12:
        return {"i": None, "p": None}
    denom = scale * float(w.sum()) / len(z)
    score = float((z @ (w @ z)) / denom)
    rng = np.random.default_rng(42)
    null = -1 / (len(z) - 1)
    extreme = 0
    for _ in range(draws):
        y = rng.permutation(z)
        extreme += int(abs((y @ (w @ y)) / denom - null) >= abs(score - null) - 1.0e-12)
    return {"i": score, "p": (1 + extreme) / (draws + 1), "permutations": draws}


def standardize(a: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    if a.ndim != 2 or not np.isfinite(a).all():
        raise ValueError("Invalid covariates")
    center = a.mean(0)
    scale = a.std(0)
    if np.any(scale <= 1e-10):
        raise ValueError("Constant covariate")
    x = np.column_stack([np.ones(len(a)), (a - center) / scale])
    if np.linalg.matrix_rank(x) != x.shape[1]:
        raise ValueError("Linearly dependent covariates")
    return x, center, scale


def solve(
    x: np.ndarray, y: np.ndarray, w: csr_matrix, labels: tuple[str, ...] = LABELS
) -> tuple[dict, np.ndarray]:
    """Maximize the concentrated Gaussian likelihood, using sparse log determinants."""
    n, p = x.shape
    if (
        p != len(labels)
        or len(set(labels)) != p
        or not np.isfinite(x).all()
        or y.shape != (n,)
        or w.shape != (n, n)
        or n <= p + 1
        or not np.isfinite(y).all()
        or not np.allclose(np.asarray(w.sum(axis=1)).ravel(), 1)
    ):
        raise ValueError("Invalid outcome or weights")
    wx = w @ x
    wy = w @ y
    unit = eye(n, format="csc")
    wc = w.tocsc()

    def step(lam: float) -> tuple[float, np.ndarray, np.ndarray, np.ndarray, float]:
        xt = x - lam * wx
        yt = y - lam * wy
        beta = np.linalg.lstsq(xt, yt, rcond=None)[0]
        e = yt - xt @ beta
        variance = float((e @ e) / n)
        if variance <= 1e-12:
            raise ValueError("No residual variation")
        factor = splu(unit - lam * wc)
        logdet = float(np.log(np.abs(factor.U.diagonal())).sum())
        negative_ll = n / 2 * (1 + np.log(2 * np.pi * variance)) - logdet
        return float(negative_ll), beta, xt, e, variance

    fit = minimize_scalar(
        lambda lam: step(lam)[0], bounds=(-0.995, 0.995), method="bounded", options={"xatol": 1e-7}
    )
    if not fit.success:
        raise ValueError("Spatial likelihood failed to converge")
    lam = float(fit.x)
    ll, beta, xt, err, var = step(lam)
    ols, b, _, res, sig = step(0.0)
    se = np.sqrt(np.diag(var * np.linalg.inv(xt.T @ xt)))
    return {
        "lambda": lam,
        "coefficients": dict(zip(labels, beta.tolist(), strict=True)),
        "conditional_se": dict(zip(labels, se.tolist(), strict=True)),
        "negative_log_likelihood": ll,
        "aic": 2 * (ll + p + 2),
        "variance": var,
        "ols_aic": 2 * (ols + p + 1),
        "ols_coefficients": dict(zip(labels, b.tolist(), strict=True)),
        "ols_variance": sig,
        "ols_residual": moran(res, w),
        "filtered_residual": moran(err, w),
    }, err


def verify(x: np.ndarray, y: np.ndarray, coords: np.ndarray) -> dict:
    """Reference calculation on a bounded subset avoids a large dense variance matrix."""
    from spreg import ML_Error

    idx = np.sort(np.random.default_rng(42).choice(len(y), min(200, len(y)), replace=False))
    g = graph(coords[idx], 6)
    sol, _ = solve(x[idx], y[idx], g.sparse)
    model = ML_Error(y[idx, None], x[idx, 1:], w=g, method="LU", epsilon=1e-7)
    est = np.r_[list(sol["coefficients"].values()), sol["lambda"]]
    maximum = float(np.max(np.abs(est - model.betas.ravel())))
    if not np.isfinite(maximum) or maximum > 1e-4:
        raise ValueError("Spatial regression disagrees with PySAL")
    return {
        "n": len(idx),
        "seed": 42,
        "maximum_parameter_error": maximum,
        "package": "spreg.ML_Error LU",
    }


def study(land, heat: dict, elevation: np.ndarray) -> tuple[dict, np.ndarray]:
    y = heat["thermal_2023_4"].astype(float)
    coverage = heat["hist_2023_4"].sum(1)
    count = heat["optical_2023"]
    accept = (
        (coverage >= 24)
        & (coverage >= 0.5 * heat["land_30"])
        & (count >= 24)
        & (count >= 0.5 * heat["land_20"])
    )
    if accept.sum() <= 30:
        raise ValueError("Insufficient coverage for spatial regression")
    pts = land.geometry.representative_point()
    coords = np.column_stack([pts.x, pts.y])[accept] / 1000
    measurements = np.column_stack(
        [heat["ndvi_2023"], heat["ndbi_2023"], np.log1p(land.density_km2.to_numpy(float))]
    )[accept]
    x, center, scale = standardize(np.c_[measurements, coords])
    outcome = y[accept]
    comparison = {}
    baseline = np.full(len(y), np.nan, dtype="float32")
    for k in (4, 6, 8):
        w = graph(coords, k)
        detail, residual = solve(x, outcome, w.sparse)
        comparison[str(k)] = {
            **detail,
            "components": int(w.n_components),
            "arcs": int(w.sparse.nnz),
            "per_0_1_ndvi": float(detail["coefficients"]["ndvi"] * 0.1 / scale[0]),
            "per_0_1_ndbi": float(detail["coefficients"]["ndbi"] * 0.1 / scale[1]),
        }
        if k == 6:
            baseline[accept] = residual
    check = graph(coords, 6).sparse
    alternate = {}
    names: tuple[str, ...]
    for select in ("ndvi", "ndbi", "both_with_elevation"):
        if select == "both_with_elevation":
            alt, c, s = standardize(np.c_[measurements, coords, elevation[accept]])
            names = (*LABELS, "elevation_m")
        else:
            keep = [i for i, name in enumerate(LABELS) if name in (select, *LABELS[3:])]
            alt = x[:, [0, *keep]]
            names = ("intercept", *[LABELS[i] for i in keep])
            c, s = center[np.subtract(keep, 1)], scale[np.subtract(keep, 1)]
        detail, _ = solve(alt, outcome, check, names)
        alternate[select] = {
            "aic": detail["aic"],
            "lambda": detail["lambda"],
            "coefficients": detail["coefficients"],
            "per_unit": dict(
                zip(
                    names[1:],
                    (np.array(list(detail["coefficients"].values())[1:]) / s).tolist(),
                    strict=True,
                )
            ),
            "center": dict(zip(names[1:], c.tolist(), strict=True)),
            "scale": dict(zip(names[1:], s.tolist(), strict=True)),
        }
    report = {
        "sensitivity": alternate,
        "ndvi_ndbi_correlation": float(np.corrcoef(x[:, 1], x[:, 2])[0, 1]),
        "n": int(accept.sum()),
        "dropped": int((~accept).sum()),
        "primary": 6,
        "reference_check": verify(x, outcome, coords),
        "weights": comparison,
        "center": dict(zip(LABELS[1:], center.tolist(), strict=True)),
        "scale": dict(zip(LABELS[1:], scale.tolist(), strict=True)),
        "outcome_mean_c": float(outcome.mean()),
        "condition_number": float(np.linalg.cond(x)),
        "notice": "Tract-level spatial associations at one overpass. Model-dependent errors and incomplete coverage limit inference. A coefficient is not a cooling effect of a proposed intervention.",
    }
    return report, baseline


def run(home: Path, output: Path) -> dict:
    start = perf_counter()
    root = home / "gold" / "environment"
    land, version = land_layer(home)
    meta = read_json(root / "heat.json")
    if meta["heat_sha256"] != checksum(root / "heat.npz") or meta["census"] != version:
        raise ValueError("Tract and temperature products differ")
    terrain = read_json(root / "terrain.json")
    if (
        terrain["files"]["terrain.npz"] != checksum(root / "terrain.npz")
        or terrain["census"] != version
    ):
        raise ValueError("Tract and terrain products differ")
    with np.load(root / "terrain.npz", allow_pickle=False) as z:
        if not np.array_equal(z["geoid"], land.geoid):
            raise ValueError("Inconsistent terrain tract order")
        elevation = z["elevation_m"]
    with (
        np.load(root / "heat.npz", allow_pickle=False) as data,
        threadpool_limits(limits=1, user_api="blas"),
    ):
        if not np.array_equal(data["geoid"], land.geoid):
            raise ValueError("Inconsistent Census tract order")
        result, errors = study(land, dict(data), elevation)
    with staged(root / "residual.npy") as tmp:
        np.save(tmp, errors, allow_pickle=False)
    report = {
        **result,
        "terrain": terrain["id"],
        "heat": meta["id"],
        "residual_sha256": checksum(root / "residual.npy"),
    }
    write_json(root / "spatial-error.json", {**report, "id": fingerprint(report)})
    write_json(output, {**report, "seconds": perf_counter() - start})
    return {"n": report["n"], "model": report["weights"]["6"], "check": report["reference_check"]}

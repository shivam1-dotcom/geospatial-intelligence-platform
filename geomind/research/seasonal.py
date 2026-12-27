"""Citywide hourly SARIMA with a full-hour reporting delay at hourly origins."""

from dataclasses import asdict

import numpy as np
import pandas as pd

from geomind.config import Settings
from geomind.forecasting.metrics import Intervals, losses
from geomind.forecasting.train import latest
from geomind.lake.panel import Panel
from geomind.research.paired import daily


def two_step(series: np.ndarray, fit_end: int, season: int = 24) -> tuple[np.ndarray, dict]:
    """Condition t only on data through t-2, with a prespecified seasonal ARMA on log counts."""
    from statsmodels.tsa.statespace.sarimax import SARIMAX

    if (
        series.ndim != 1
        or not np.isfinite(series).all()
        or (series < 0).any()
        or fit_end < season * 3
        or len(series) <= fit_end
    ):
        raise ValueError("Invalid citywide hourly count series")
    levels = np.log1p(series.astype(float))

    def model(x: np.ndarray):
        return SARIMAX(
            x,
            order=(1, 0, 1),
            seasonal_order=(0, 1, 0, season),
            simple_differencing=True,
            trend="c",
            enforce_stationarity=True,
            enforce_invertibility=True,
        )

    fitted = model(levels[:fit_end]).fit(maxiter=150, disp=False)
    if not fitted.mle_retvals["converged"]:
        raise ValueError("The SARIMA likelihood did not converge")
    params = dict(zip(fitted.param_names, map(float, fitted.params), strict=True))
    # Filtering is forward-only. One-step predictions for t-1 do not read y[t-1].
    # Two-step innovations have zero expectation. Add back the known seasonal level.
    one = model(levels).filter(fitted.params).forecasts[0]
    result = np.full(len(series), np.nan)
    result[season + 1 :] = np.maximum(
        0, np.expm1(levels[1:-season] + params["intercept"] + params["ar.L1"] * one[:-1])
    )
    return result, params


def city(cfg: Settings) -> tuple[dict, pd.DataFrame]:
    panel = Panel.read(cfg)
    hourly = panel.counts.reshape(-1, 4, panel.counts.shape[1]).sum(axis=(1, 2), dtype=float)
    hours = panel.times[::4]
    study = panel.study
    fit_end = panel.offset(study.validation) // 4 - 1
    p, params = two_step(hourly, fit_end)
    test = panel.offset(study.test) // 4
    cal = panel.offset(study.calibration) // 4
    ref, record = latest(cfg)
    with np.load(ref / "60" / "predictions.npz", allow_pickle=False) as archive:
        t = archive["t"]
        mask = (t % 4) == 0
        totals = np.bincount(t[mask] // 4, weights=archive["lightgbm"][mask], minlength=len(hourly))
        assert len(np.unique(t[mask])) == len(hourly) - test
    seen = np.arange(cal, test - 1)
    scale = float(np.mean(np.abs(hourly[168:fit_end] - hourly[: fit_end - 168])))
    intervals = Intervals.fit(hourly[seen], p[seen])
    actual = hourly[test:]
    frame = pd.DataFrame(
        {
            "issue": hours[test:],
            "actual": actual,
            "sarima": p[test:],
            "previous_week": hourly[test - 168 : -168],
            "summed_zone_lightgbm": totals[test:],
        }
    )
    detail = {}
    for name in ("sarima", "previous_week", "summed_zone_lightgbm"):
        values = frame[name].to_numpy()
        detail[name] = losses(actual, values, scale, intervals if name == "sarima" else None)
    by_day = [
        daily(hours[test:], actual[:, None], frame[key].to_numpy()[:, None])
        for key in ("sarima", "previous_week", "summed_zone_lightgbm")
    ]
    report = {
        "dataset": panel.dataset,
        "reference": record["id"],
        "unit": "Total recorded pickups in the next civil hour, all study zones",
        "design": "SARIMA(1,0,1)(0,1,0)[24] on log1p hourly totals with drift. Forecast at hour t uses observations through hour t-2. The summed zone model can use finer-grained counts through t minus 15 minutes.",
        "fit_last_included_hour": hours[fit_end - 1].isoformat(),
        "params": params,
        "calibration": asdict(intervals),
        "validation": losses(hourly[fit_end + 1 : cal - 1], p[fit_end + 1 : cal - 1], scale),
        "test": detail,
        "sarima_minus_week": by_day[0].contrast(by_day[1]),
        "sarima_minus_zone_model": by_day[0].contrast(by_day[2]),
    }
    return report, frame

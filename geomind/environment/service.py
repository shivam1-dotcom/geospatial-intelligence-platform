"""Explore coverage, thresholds and model assumptions from verified readonly results."""

import gzip
import json
from datetime import date
from pathlib import Path

import numpy as np

from geomind.environment.contracts import Air, Heat, Parks, Rain, Study, Terrain
from geomind.environment.counts import exposure
from geomind.environment.release import check_order, load_arrays, verify_panels, verify_release
from geomind.environment.stations import Records, archive, estimate, number, vector
from geomind.io import fingerprint, read_json


def count_above(counts: np.ndarray, cuts: np.ndarray, value: float) -> np.ndarray:
    i = np.flatnonzero(cuts == value)
    if len(i) != 1:
        raise ValueError("Choose a threshold on the published scale")
    return counts[:, i[0]]


def percent(z: np.ndarray, d: np.ndarray) -> np.ndarray:
    return np.divide(100 * z, d, out=np.full(d.shape, np.nan), where=d > 0)


class Environment:
    def __init__(self, root: Path, census: Path, parks: Path):
        self.meta, self.green = verify_release(root, census, parks)
        self.tracts = load_arrays(root / "tracts.npz")
        self.heat = load_arrays(root / "heat.npz")
        self.topo = load_arrays(root / "terrain.npz")
        self.parks = load_arrays(parks / "proximity.npz")
        self.park_layer = parks / "parks.geojson.gz"
        self.sensors = read_json(root / "sensors.json")
        with gzip.open(root / "events.json.gz") as fp:
            self.events = json.load(fp)
        self.errors = np.load(root / "residual.npy", allow_pickle=False)
        self.ids = self.tracts["geoid"]
        self.pop = self.tracts["population"]
        check_order(self.ids, self.heat["geoid"], self.topo["geoid"], self.parks["geoid"])
        if (
            self.meta["tracts"] != len(self.ids)
            or self.errors.shape != self.ids.shape
            or self.meta["regression"]["n"] != np.isfinite(self.errors).sum()
            or self.meta["schema"] != 1
        ):
            raise ValueError("Incompatible environmental fields")
        daily = load_arrays(root / "daily.npz")
        flags = load_arrays(root / "quality.npz")
        outlook = load_arrays(root / "outlook.npz")
        verify_panels(self.meta, daily, outlook, flags)
        self.measurements = {
            k: archive(k, self.meta, daily, flags, outlook)
            for k in ("pm25", "precip_mm", "outlook")
        }

    def context(self) -> dict:
        h = self.meta["heat"]
        return {
            "available": True,
            "id": self.meta["id"],
            "census": self.meta["census"],
            "dates": h["dates"],
            "qa": h["qa"],
            "primary": h["primary"],
            "first": self.meta["first"],
            "last": self.meta["last"],
            "test_start": self.meta["daily"]["boundary_dates"][-1],
            "archive_start": self.meta["outlook"]["first"],
            "archive_end": self.meta["outlook"]["last"],
            "boroughs": ["NYC", *np.unique(self.tracts["borough"]).tolist()],
            "bands": self.green["bands"][1:],
            "selected": self.meta["spatial"]["selected"],
            "credits": {**self.meta["credits"], "parks": self.green["attribution"]},
        }

    def stations(self, layer: str, day: date) -> Records:
        if layer == "air":
            return self.measurements["pm25"]
        if layer == "rain":
            return self.measurements[
                "outlook"
                if day >= date.fromisoformat(self.meta["outlook"]["first"])
                else "precip_mm"
            ]
        raise ValueError("Choose an air or precipitation series")

    def series(self, layer: str, station: str, day: date, days: int) -> dict:
        r = self.stations(layer, day).series(station, day, days)
        return {
            **r,
            "release": self.meta["id"],
            "credit": self.meta["credits"]["pm25" if layer == "air" else "precip_mm"],
        }

    def episodes(self, sensor: str, year: int) -> dict:
        if sensor not in self.events or year not in (2023, 2024):
            raise ValueError("Choose a known sensor and published year")
        data = [e for e in self.events[sensor] if e["start"].startswith(str(year))]
        return {
            "sensor": sensor,
            "year": year,
            "events": data,
            "credit": self.meta["credits"]["water"],
            "scope": "Recorded episodes starting in this GMT year. No reports can include sensor downtime.",
            "release": self.meta["id"],
        }

    def mask(self, borough: str) -> np.ndarray:
        mask = (
            (self.tracts["borough"] == borough)
            if borough != "NYC"
            else np.ones(len(self.ids), bool)
        )
        if not mask.any():
            raise ValueError("Unknown borough")
        return mask

    def analyze(self, request: Study) -> dict:
        args = request.model_dump(mode="json")
        study = {"release": self.meta["id"], "request": args}
        result = {**study, "id": fingerprint(study), "census": self.meta["census"]}
        credits = self.meta["credits"]
        if isinstance(request, Rain):
            return {
                **result,
                **self.stations("rain", request.day).snapshot(request.day),
                "credits": [credits["precip_mm"]],
            }
        mask = self.mask(request.borough)
        detail: dict
        if isinstance(request, Heat):
            values, detail = self.surface(request, mask)
            cite = [credits["heat"]]
        elif isinstance(request, Parks):
            values, detail = self.proximity(request, mask)
            cite = [self.green["attribution"], self.green["license"]]
        elif isinstance(request, Terrain):
            values, detail = self.terrain(request, mask)
            cite = [credits["terrain"], credits["water"]]
        else:
            values, detail = self.air(request, mask)
            cite = [credits["pm25"]]
        fields = {k: vector(np.where(mask, v, np.nan)) for k, v in values.items()}
        detail["summary"].update(
            {"tracts": int(mask.sum()), "population": int(self.pop[mask].sum())}
        )
        return {
            **result,
            **detail,
            "fields": fields,
            "geoid": self.ids.tolist(),
            "credits": [*cite, credits["population"]],
        }

    def surface(self, r: Heat, mask: np.ndarray) -> tuple[dict, dict]:
        key = f"{r.year}_{r.qa}"
        meta = self.meta["heat"]
        scene = meta["thermal"][key]
        yr = scene["context"]
        land = self.heat["land_30"]
        hist = self.heat["hist_" + key]
        valid = hist.sum(1)
        supported, tails = exposure(hist, land, self.pop)
        cuts = self.heat["temperature_cutoffs"]
        base = count_above(tails, cuts, r.cutoff_c)
        after = count_above(tails, cuts, r.cutoff_c - r.offset_c)
        temp = self.heat["thermal_" + key].astype(float)
        both = mask & (valid > 0)
        cells = valid[both].sum()
        people = float(supported[mask].sum())
        values = {
            "surface_c": temp,
            "coverage_pct": percent(valid, land),
            "supported": supported,
            "before": np.where(valid > 0, base, np.nan),
            "after": np.where(valid > 0, after, np.nan),
            "change": np.where(valid > 0, after - base, np.nan),
            "vegetation_pct": 100 * self.heat[f"vegetation_{yr}"].astype(float),
            "ndvi": self.heat[f"ndvi_{yr}"],
            "ndbi": self.heat[f"ndbi_{yr}"],
            "optical_pct": percent(self.heat[f"optical_{yr}"], self.heat["land_20"]),
        }
        result = {
            "date": meta["dates"][str(r.year)],
            "context_year": yr,
            "summary": {
                "supported": people,
                "unknown": float(self.pop[mask].sum() - people),
                "cells": int(cells),
                "observed_tracts": int(both.sum()),
                "surface_c": number(np.average(temp[both], weights=valid[both])) if cells else None,
                "before": float(base[mask].sum()),
                "after": float(after[mask].sum()),
                "change": float((after - base)[mask].sum()),
            },
            "contrast_region": scene["contrast"],
            "notice": meta["notice"],
        }
        if key == "2023_4":
            values["residual_c"] = self.errors
            reg = self.meta["regression"]
            result["regression"] = {
                "n": reg["n"],
                "notice": reg["notice"],
                "correlation": reg["ndvi_ndbi_correlation"],
                "model": reg["weights"][str(reg["primary"])],
            }
        return values, result

    def air(self, r: Air, mask: np.ndarray) -> tuple[dict, dict]:
        records = self.measurements["pm25"]
        detail = records.snapshot(r.day)
        fields, method = estimate(records, r.day, self.tracts["km"], self.meta["spatial"], r.method)
        ok = np.isfinite(fields["pm25"]) & mask
        detail["summary"].update(
            {
                "estimated_tracts": int(ok.sum()),
                "supported": int(self.pop[ok].sum()),
                "unknown": int(self.pop[mask & ~ok].sum()),
            }
        )
        detail["interpolation"] = method
        detail["notice"] = (
            "Same-day regional monitor interpolation at each tract's land reference point. "
            "Population totals describe support only. Station forecasts are independent."
        )
        return fields, detail

    def proximity(self, r: Parks, mask: np.ndarray) -> tuple[dict, dict]:
        reach = self.parks[
            ("outside_" if r.residential_only else "within_") + str(r.radius_m)
        ].astype(float)
        known = mask & np.isfinite(reach)
        people = self.pop * reach
        total = float(self.pop[known].sum())
        placed = float(people[known].sum())
        values = {
            "within_pct": 100 * reach,
            "park_pct": 100 * self.parks["within_0"].astype(float),
            "near": people,
            "beyond": self.pop - people,
        }
        result = {
            "summary": {
                "supported": total,
                "near": placed,
                "beyond": total - placed,
                "share": placed / total if total else None,
                "unknown": float(self.pop[mask].sum() - total),
            },
            "as_of": self.green["as_of"],
            "notice": self.green["notice"],
            "version": self.green["id"],
        }
        return values, result

    def terrain(self, r: Terrain, mask: np.ndarray) -> tuple[dict, dict]:
        values = {
            k: self.topo[k]
            for k in (
                "terrain_index",
                "elevation_m",
                "slope_percent",
                "local_depression_m",
                "seam_change",
            )
        }
        _, tails = exposure(self.topo["hist"], self.topo["total"], self.pop)
        high = count_above(tails, self.topo["cuts"], r.threshold)
        values["screened"] = high
        year = 2023 if r.cohort == "2023" else 2024
        rows = []
        for s in self.sensors:
            if r.borough != "NYC" and s["borough"] != r.borough:
                continue
            if r.sites != "all" and (r.sites == "tidal") != s["tidal"]:
                continue
            if r.cohort == "full_2024" and not s["full"]:
                continue
            if s["installed"] > f"{year}-12-31" or (
                s["removed"] and s["removed"] < f"{year}-01-01"
            ):
                continue
            rows.append({**s, "count": s["count"][year - 2023], "peak": s["peak"][year - 2023]})
        info = self.meta["terrain"]
        return values, {
            "stations": rows,
            "year": year,
            "notice": info["notice"],
            "comparison_citywide_2024": info["comparison"]["by_site_type"][r.sites],
            "summary": {
                "screened": float(high[mask].sum()),
                "events": sum(s["count"] for s in rows),
                "reporting": sum(s["count"] > 0 for s in rows),
                "sites": len(rows),
                "max_seam_change": number(np.max(values["seam_change"][mask])),
            },
        }

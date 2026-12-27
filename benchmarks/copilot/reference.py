"""Evaluate question targets from released arrays. No application services or SQL."""

import gzip
import json
import math
from bisect import bisect_right
from datetime import date, datetime, timedelta
from functools import cached_property
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pyarrow.parquet as pq
import shapely
from geographiclib.geodesic import Geodesic

ROOT = Path("data/sample")
SQL_INTENTS = {"compare", "statistics", "map", "report", "spatial"}
BEGIN = date(2024, 1, 1)
JUNE = date(2024, 6, 1)
MARGIN_M = 1e-5


def book(name: str) -> dict:
    return json.loads((ROOT / f"{name}.json").read_bytes())


def compressed(name: str) -> list[dict]:
    with gzip.open(ROOT / name) as f:
        return [row["properties"] for row in json.load(f)["features"]]


def dates(row: dict) -> tuple[date, date]:
    return date.fromisoformat(row["first"]), date.fromisoformat(row["last"])


def positions(items: list[int]) -> np.ndarray:
    return np.array(items, dtype=int) - 1


def proposed_area(case: dict) -> dict:
    area = case.get("area", [])
    if not area:
        return {}
    key = (
        "ids" if isinstance(area[0], int) else "boroughs" if isinstance(area[0], str) else "points"
    )
    return {key: area}


class Reference:
    def __init__(self) -> None:
        self.study = book("nyc/snapshot")
        self.zones = {z["zone_id"]: z for z in compressed("nyc/zones.geojson.gz")}
        columns = pq.read_table(ROOT / "nyc/analysis.parquet", use_threads=False)
        self.anchors = {r["zone_id"]: r for r in columns.to_pylist()}
        self.calendar = [BEGIN + timedelta(days=i) for i in range(182)]
        ny = ZoneInfo("America/New_York")
        midnights = [
            datetime.combine(day, datetime.min.time(), ny).timestamp()
            for day in [*self.calendar, date(2024, 7, 1)]
        ]
        self.bins = (np.diff(midnights) / 900).astype(int)
        with np.load(ROOT / "nyc/history.npz") as f:
            pickups = f["pickups"]
        if (
            pickups.shape != (sum(self.bins), 263)
            or (pickups < 0).any()
            or self.study["zone_ids"] != list(range(1, 264))
        ):
            raise ValueError("Benchmark expects complete NYC zone-quarter observations")
        self.daily = np.add.reduceat(pickups, np.r_[0, self.bins.cumsum()[:-1]], axis=0)
        self.weekend = np.array([d.weekday() >= 5 for d in self.calendar])

    def ids(self, case: dict) -> list[int]:
        area = proposed_area(case)
        if "ids" in area:
            return area["ids"]
        return [
            k for k, z in self.zones.items() if not area or z["borough"] in area.get("boroughs", [])
        ]

    def point(self, key: int) -> tuple[float, float]:
        anchor = self.anchors[key]
        return anchor["lon"], anchor["lat"]

    def spatial(
        self,
        location: tuple[float, float],
        ids: list[int],
        contains: bool,
        radius: float | None,
        limit: int,
    ) -> list[dict]:
        x, y = location
        matches = []
        for key in ids:
            lon, lat = self.point(key)
            if contains and not shapely.Point(x, y).intersects(
                shapely.from_wkb(self.anchors[key]["geometry"])
            ):
                continue
            dist = Geodesic.WGS84.Inverse(y, x, lat, lon)["s12"]
            if radius is not None and dist > radius:
                continue
            z = self.zones[key]
            matches.append(dict(zone_id=key, name=z["name"], borough=z["borough"], distance_m=dist))
        return sorted(matches, key=lambda s: (s["distance_m"], s["zone_id"]))[:limit]

    def expected_places(self, case: dict) -> list[dict]:
        p = case["params"]
        area = proposed_area(case)
        if area.get("points"):
            point = area["points"][0]
            ids = list(self.zones)
        else:
            centre = area["ids"][0]
            point = self.point(centre)
            ids = [k for k in self.zones if k != centre]
        return self.spatial(
            point, ids, p["spatial"] == "contains", p.get("radius_m"), p.get("limit", 300)
        )

    def aggregate(
        self, first: date, stop: date, ids: list[int], group: str, limit: int = 300
    ) -> list[dict]:
        days = np.arange((first - BEGIN).days, (stop - BEGIN).days)
        if first < BEGIN or len(days) == 0 or stop > date(2024, 7, 1):
            raise ValueError("Unknown calendar window")

        def counts(which: np.ndarray, where: list[int]) -> dict:
            n = int(self.bins[which].sum()) * len(where)
            total = int(self.daily[np.ix_(which, positions(where))].sum())
            return dict(
                days=len(which), locations=len(where), observed=n, expected=n, pickups=total
            )

        if group == "total":
            rows = [counts(days, ids)]
        elif group == "zones":
            rows = [
                dict(
                    zone_id=k,
                    name=self.zones[k]["name"],
                    borough=self.zones[k]["borough"],
                    **counts(days, [k]),
                )
                for k in ids
            ]
            rows.sort(key=lambda r: (-r["pickups"], r["zone_id"]))
        elif group == "boroughs":
            by_place: dict[str, list[int]] = {}
            for key in ids:
                by_place.setdefault(self.zones[key]["borough"], []).append(key)
            rows = [dict(borough=k, **counts(days, v)) for k, v in by_place.items()]
            rows.sort(key=lambda r: (-r["pickups"], r["borough"]))
        elif group == "days":
            rows = [
                dict(local_day=str(self.calendar[i]), **counts(np.array([i]), ids)) for i in days
            ]
        elif group == "weekparts":
            rows = []
            for weekend in (False, True):
                part = days[self.weekend[days] == weekend]
                if part.size:
                    rows.append(dict(is_weekend=weekend, **counts(part, ids)))
        else:
            raise ValueError("Unknown calendar grouping")
        return rows[:limit]

    def verify_statement(self, request: dict, actual: list[dict]) -> dict:
        group = request["group"]
        if request["point"] is None:
            expected = self.aggregate(
                request["start"], request["stop"], list(request["zones"]), group, request["limit"]
            )
        else:
            expected = self.spatial(
                request["point"],
                list(request["zones"]),
                group == "contains",
                request["radius_m"],
                request["limit"],
            )
        error = 0.0
        ok = len(expected) == len(actual)
        if ok:
            for exp, got in zip(expected, actual, strict=True):
                if "distance_m" in exp:
                    error = max(error, abs(got["distance_m"] - exp["distance_m"]))
                    exp["distance_m"] = got["distance_m"]
                ok = ok and exp == got
        return dict(
            group=group,
            rows=len(actual),
            correct=ok and error <= MARGIN_M,
            distance_max_error_m=error,
        )

    def historical(self, p: dict, ids: list[int]) -> dict:
        first, last = dates(p)
        days = np.arange((first - BEGIN).days, (last - BEGIN).days + 1)
        sums = self.daily[np.ix_(days, positions(ids))].sum(axis=1)
        if p.get("breakdown") == "weekparts":
            pair = {}
            count = 0
            for weekend in (False, True):
                label = "Weekend" if weekend else "Weekday"
                if p.get("part") and p["part"] != label.lower():
                    continue
                y = sums[self.weekend[days] == weekend]
                pair[label + " total"] = int(y.sum())
                count += len(y)
            return pair | {"Days": count}
        return {
            "Pickup total": int(sums.sum()),
            "Daily mean": float(sums.mean()),
            "Days": len(days),
        }

    def expected_forecast(self, c: dict, ids: list[int]) -> dict:
        p = c["params"]
        h = str(p["horizon"])
        model = p.get("model", "lightgbm")
        i = p["index"] - int(self.bins[: (JUNE - BEGIN).days].sum())
        data = book("nyc/forecast")
        variant = {"stgcn": "challenger", "xgboost": "xgboost"}.get(model)
        if variant:
            meta = book("nyc/" + variant)
            if p["index"] >= meta["stop"]:
                return {}
            source, key = meta["file"], h
            widths = meta["horizons"][h]["calibration"]["widths"]
        else:
            source, key = f"replay-{h}.npz", model
            widths = data["horizons"][h]["calibration"][model]["widths"]
        with np.load(ROOT / "nyc" / source) as archive:
            values = archive[key][i, positions(ids)].astype("d")
        if c["intent"] == "explain":
            with np.load(ROOT / "nyc" / f"replay-{h}.npz") as archive:
                return {
                    "Estimate": float(values[0]),
                    "Week earlier": int(archive["week"][i, ids[0] - 1]),
                }
        if len(values) > 1:
            return {
                "Selected total": float(values.sum()),
                "Top zone": float(values.max()),
                "Zones": len(ids),
            }
        point = float(values[0])
        width = widths[bisect_right(data["edges"], point)]
        return {"Point estimate": point, "Lower": max(0.0, point - width), "Upper": point + width}

    @cached_property
    def tracts(self) -> list[dict]:
        return compressed("census/land.geojson.gz")

    def access(self, c: dict) -> dict:
        p = c["params"]
        with np.load(ROOT / "osm-nyc/sites/access.npz") as f:
            tract, valid, people, travel = (
                f[k] for k in ("tract", "valid", "population", "existing_" + p["business"])
            )
        chosen = proposed_area(c).get("boroughs")
        group = np.array([not chosen or row["borough"] in chosen for row in self.tracts])
        eligible = np.zeros(len(people), dtype=bool)
        eligible[valid] = True
        use = eligible & group[tract]
        supported = math.fsum(people[use])
        gap = math.fsum(people[use & (travel > p["minutes"] * 60)])
        return {
            "Beyond reach": gap,
            "Supported": supported,
            "Outside share": 100.0 * gap / supported,
        }

    def imagery(self, p: dict, ids: list[int]) -> dict:
        rows = [
            r
            for r in book("imagery-zones/areas")
            if p["regional"] or (r["zone_id"] in ids and r["zone_id"] != 1)
        ]
        if p["theme"] == "ndvi":
            n = sum(r["ndvi_cells"] for r in rows)
            a, b = [sum(r["ndvi"][k] for r in rows) / n for k in range(2)]
            return {"2018": a, "2023": b, "Difference": b - a}
        idx = 2 if p["theme"] == "built" else 1

        def delta(key: str) -> float:
            after = sum(r[key][j][idx] for r in rows for j in range(3))
            before = sum(sum(r[key][idx]) for r in rows)
            return (after - before) * 0.0004

        return {"Model change": delta("model"), "Reference change": delta("reference")}

    def reviews(self, p: dict, ids: list[int]) -> dict:
        a, b = dates(p)
        june = a.month == 6
        with np.load(
            ROOT / "anomalies" / ("demand/signals.npz" if june else "later/july.npz")
        ) as f:
            flags = f["direction" if june else "flag_conditional"][
                (a.day - 1) * 96 : b.day * 96, positions(ids)
            ]
        selected = {"both": flags != 0, "up": flags == 1, "down": flags == -1}[p["direction"]]
        return {
            "Flagged": int(selected.sum()),
            "Higher": int((flags[selected] > 0).sum()),
            "Lower": int((flags[selected] < 0).sum()),
            "Examined": int(flags.size),
        }

    def metrics(self, c: dict) -> dict:
        group, ids, p = c["intent"], self.ids(c), c.get("params", {})
        if group == "spatial":
            return {"Returned": len(self.expected_places(c))}
        if group in SQL_INTENTS:
            return self.historical(p, ids)
        if group in {"forecast", "explain"}:
            return self.expected_forecast(c, ids)
        if group == "population":
            boroughs = proposed_area(c).get("boroughs")
            if proposed_area(c).get("ids"):
                total = sum(r["population"] for r in book("census/zones") if r["zone_id"] in ids)
            else:
                total = sum(
                    t["population"] for t in self.tracts if not boroughs or t["borough"] in boroughs
                )
            return {"Residents": total}
        if group == "reviews":
            return self.reviews(p, ids)
        if group == "imagery":
            return self.imagery(p, ids)
        if group == "access":
            return self.access(c)
        if group == "sites":
            places = proposed_area(c).get("boroughs")
            n = sum(
                1 for r in book("osm-nyc/sites/candidates") if not places or r["area"] in places
            )
            return {"Shortlist": min(n, p["limit"]), "Eligible": n}
        if group == "hotspots":
            sign = -1 if p["cold"] else 1
            n = sum(self.zones[k]["gi_q"] <= 0.05 and sign * self.zones[k]["gi_z"] > 0 for k in ids)
            return {"Qualifying": n, "Examined": len(ids)}
        if group == "fleet":
            return {"Assigned": p["vehicles"]}
        if group == "route":
            from benchmarks.copilot.road import solve

            return solve(self.point(ids[0]), self.point(ids[1]), p["route_metric"])
        if group in ("help", "unsupported", "clarify"):
            return {}
        raise ValueError("Unknown target")

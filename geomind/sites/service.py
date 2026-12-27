"""Read-only service for traceable rankings, mapped support and exact additions."""

import gzip
from collections.abc import Sequence
from functools import cached_property
from pathlib import Path

import numpy as np
import orjson

from geomind.io import fingerprint, read_json, verify_bundle
from geomind.sites.contracts import Allocation, Screen
from geomind.sites.location import solve
from geomind.sites.rank import Decision, ahp, analyze, weights
from geomind.sites.types import PROFILES, criteria_for


def compressed(path: Path):
    with gzip.open(path, "rb") as f:
        return orjson.loads(f.read())


def criterion_info(rent: bool = False, business: str = "restaurant") -> dict:
    fields = criteria_for(business)
    if rent:
        fields["rent"] = ("Assumed monthly rent", "USD/month", -1)
    return {
        k: {"label": name, "unit": unit, "benefit": direction > 0}
        for k, (name, unit, direction) in fields.items()
    }


def accessible(times: np.ndarray, people: np.ndarray, minutes: int) -> dict:
    if not np.isfinite(times).all():
        raise ValueError("Unreachable population found in common support")
    covered = float(people[times <= minutes * 60].sum())
    total = float(people.sum())
    return {
        "within": covered,
        "share": covered / total,
        "outside": max(0.0, total - covered),
        "mean_minutes": float(people @ times / total / 60),
    }


def preferences(request: Screen) -> tuple[np.ndarray, float | None]:
    if request.pairwise is not None:
        return ahp(np.array(request.pairwise))
    default = np.array(PROFILES[request.business].weights, dtype=float)
    if not request.weights and not request.monthly_costs:
        return ahp(default[:, None] / default[None, :])
    raw = dict(zip(criteria_for(request.business), default, strict=True))
    if request.monthly_costs:
        raw["rent"] = 5.0
    return weights(np.array(list((raw | request.weights).values()))), None


class Sites:
    def __init__(self, root: Path, census: Path):
        self.root = root
        self.census = census
        self.meta = verify_bundle(root, ("nearby.json.gz", "access.npz", "candidates.json"))
        if "pluto" not in self.meta:
            raise ValueError("Refresh site archive with geomind spatial build-sites")
        self.demographics = verify_bundle(
            census, ("land.geojson.gz", "weights.parquet", "zones.json")
        )
        if self.meta["census"] != self.demographics["id"]:
            raise ValueError("Inconsistent census and network releases")
        self.candidates = read_json(root / "candidates.json")
        self.ids = {r["id"]: i for i, r in enumerate(self.candidates)}
        if len(self.ids) != self.meta["candidates"]:
            raise ValueError("Unexpected site IDs")
        with np.load(root / "access.npz", allow_pickle=False) as data:
            self.valid = data["valid"]
            self.tract = data["tract"]
            self.people = data["population"]
            self.area = data["area_km2"][self.valid]
            self.volume = self.people[self.valid]
            self.times = {
                k: data[k][:, self.valid].astype("f", copy=False) for k in ("inbound", "outbound")
            }
            self.existing = {k: data["existing_" + k][self.valid] for k in PROFILES}
        if (
            any(
                arr.shape != (len(self.ids), len(self.volume)) or not np.isfinite(arr).all()
                for arr in self.times.values()
            )
            or any(not np.isfinite(arr).all() for arr in self.existing.values())
            or len(self.volume) != self.meta["support"]["eligible"]
            or (self.volume <= 0).any()
        ):
            raise ValueError("Unsupported or inconsistent site travel matrix")

    @cached_property
    def nearby(self) -> list[list]:
        return compressed(self.root / "nearby.json.gz")

    def context(self) -> dict:
        return {
            "available": True,
            **self.meta,
            "criteria": criterion_info(),
            "profiles": {
                code: {
                    "label": p.label,
                    "peers": p.peers,
                    "complements": p.complements,
                    "weights": dict(zip(criteria_for(code), p.weights, strict=True)),
                    "criteria": criterion_info(business=code),
                    "eligible": self.eligibility(Screen.model_validate({"business": code})),
                    "inbound": p.inbound,
                    "qualification": p.qualification,
                }
                for code, p in PROFILES.items()
            },
            "sites": [
                {k: row[k] for k in ("id", "name", "area", "point", "zone", "tract")}
                for row in self.candidates
            ],
        }

    def eligibility(self, req: Screen) -> list[int]:
        supplied = set(req.include) | set(req.exclude) | set(req.monthly_costs)
        if supplied - self.ids.keys():
            raise ValueError("Unknown junction")
        ids = [
            key
            for key, j in self.ids.items()
            if (not req.include or key in req.include)
            and (req.business != "warehouse" or self.candidates[j]["land_use"]["storage_lots"] > 0)
            and key not in req.exclude
            and (not req.areas or self.candidates[j]["area"] in req.areas)
        ]
        if not ids:
            raise ValueError("No candidates remain after applying filters")
        if req.monthly_costs and set(ids) - req.monthly_costs.keys():
            raise ValueError(
                "Complete the user-supplied monthly cost scenario for all eligible locations"
            )
        return sorted(ids)

    def matrix(self, business: str) -> np.ndarray:
        if business not in PROFILES:
            raise ValueError("Choose a supported business type")
        return self.times["inbound" if PROFILES[business].inbound else "outbound"]

    def screen(self, request: Screen) -> dict:
        ids = self.eligibility(request)
        profile = PROFILES[request.business]
        w, cr = preferences(request)
        fields = criterion_info(bool(request.monthly_costs), request.business)
        existing = self.existing[request.business]
        times = self.matrix(request.business)
        baseline = accessible(existing, self.volume, request.minutes)
        rows = []
        for key in ids:
            j = self.ids[key]
            c = self.candidates[j]
            t = times[j]
            catch = accessible(t, self.volume, request.minutes)
            change = (existing > request.minutes * 60) & (t <= request.minutes * 60)
            raw = {
                "residents": c["residents"],
                "commerce": c["commerce"],
                "complements": sum(c["tags"].get(k, 0) for k in profile.complements),
                "rivals": sum(c["tags"].get(k, 0) for k in profile.peers),
                "transit": c["transit"],
                "roads": c["roads"],
                "pickups": c["pickups"],
                "catchment": catch["within"],
                "gap": float(self.volume[change].sum()),
                "travel": catch["mean_minutes"],
            }
            if request.business == "warehouse":
                raw.pop("pickups")
                raw["storage"] = c["land_use"]["storage_sqft"]
            if request.monthly_costs:
                raw["rent"] = request.monthly_costs[key]
            rows.append(
                {
                    k: v
                    for k, v in c.items()
                    if k
                    not in ("tags", "node", "transit", "roads", "commerce", "pickups", "residents")
                }
                | {
                    "values": raw,
                    "populated_km2": float(self.area[t <= request.minutes * 60].sum()),
                }
            )
        inputs = np.array([[r["values"][k] for k in fields] for r in rows], dtype=float)
        signs = np.array([1 if field["benefit"] else -1 for field in fields.values()])
        scores = analyze(Decision(inputs, signs), w, request.method, ids)
        for i, r in enumerate(rows):
            # Use exact unrounded scores for rank and tie decisions.
            benefit = scores["benefits"][i]
            effects = scores["ablation"][i]
            order = np.argsort(-effects, kind="stable")
            r.update(
                {
                    "rank": int(scores["rank"][i]),
                    "score": float(scores["score"][i]),
                    "rank_range": [int(scores["rank_low"][i]), int(scores["rank_high"][i])],
                    "win_fraction": float(scores["win"][i]),
                    "top5_fraction": float(scores["top5"][i]),
                    "benefit": dict(zip(fields, benefit.tolist(), strict=True)),
                    "exclusion_delta": dict(zip(fields, effects.tolist(), strict=True)),
                    "strengths": [list(fields)[j] for j in order if effects[j] > 1.0e-8][:3],
                    "limitations": [list(fields)[j] for j in order[::-1] if effects[j] < -1.0e-8][
                        :2
                    ],
                }
            )
        rows.sort(key=lambda r: r["rank"])
        return {
            "id": fingerprint([self.meta["id"], request.model_dump(mode="json")]),
            "archive": self.meta["id"],
            "request": request.model_dump(mode="json"),
            "criteria": fields,
            "weights": dict(zip(fields, w.tolist(), strict=True)),
            "ahp_consistency": cr,
            "sites": rows,
            "existing": baseline,
            "stability": scores["stability"],
            "qualification": profile.qualification,
            "notice": self.meta["notice"],
            "attribution": self.meta["attribution"],
            "license": self.meta["license"],
            "sources": [
                *[self.meta[k] for k in ("acs", "pickups", "as_of")],
                self.meta["pluto"]["attribution"],
            ],
        }

    def allocate(self, request: Allocation) -> dict:
        ids = self.eligibility(request)
        if not set(request.fixed) <= set(ids):
            raise ValueError("A required site is excluded")
        times = self.matrix(request.business)[[self.ids[k] for k in ids]]
        existing = self.existing[request.business]
        baseline = existing if request.include_existing else None
        prices = (
            np.array([request.monthly_costs[k] for k in ids]) if request.monthly_costs else None
        )
        answer = solve(
            times,
            self.volume,
            request.minutes * 60,
            request.p,
            request.objective,
            existing=baseline,
            fixed=tuple(ids.index(k) for k in request.fixed),
            prices=prices,
            budget=request.monthly_budget,
        )
        info = {
            "id": fingerprint([self.meta["id"], request.model_dump(mode="json")]),
            "archive": self.meta["id"],
            "request": request.model_dump(mode="json"),
            "feasible": answer is not None,
            "eligible": len(ids),
            "objective": request.objective,
            "attribution": self.meta["attribution"],
            "license": self.meta["license"],
            "notice": self.meta["notice"],
            "supported_people": float(self.volume.sum()),
        }
        if answer is None:
            return {
                **info,
                "reason": "No set of the requested size satisfies all candidate and budget constraints.",
            }
        chosen = [ids[x] for x in answer.indexes]
        before = (
            accessible(existing, self.volume, request.minutes) if request.include_existing else None
        )

        def assess(picks: list[int]) -> dict:
            elapsed = times[[ids.index(k) for k in picks]].min(axis=0)
            if baseline is not None:
                elapsed = np.minimum(elapsed, baseline)
            cost = sum(request.monthly_costs[k] for k in picks) if prices is not None else None
            out = accessible(elapsed, self.volume, request.minutes)
            return {
                **out,
                "ids": picks,
                "monthly_cost": cost,
                "affordable": request.monthly_budget is None
                or (cost is not None and cost <= request.monthly_budget + 1.0e-8),
                "newly_covered": out["within"] - before["within"] if before else None,
            }

        best = assess(chosen)
        if (
            not best["affordable"]
            or not np.isclose(best["within"], answer.people)
            or not np.isclose(best["mean_minutes"] * 60, answer.mean_seconds)
        ):
            raise ValueError("Independent facility objective verification failed")
        ranking = self.screen(request)["sites"]
        reference = [*request.fixed, *[r["id"] for r in ranking if r["id"] not in request.fixed]][
            : request.p
        ]
        return {
            **info,
            "existing": before,
            "best": best,
            "individual_ranking": assess(reference),
            "sets_evaluated": answer.evaluated,
            "admissible_sets": answer.admitted,
            "optimality": "All eligible subsets of this size checked. The optimum applies to these candidates and road-time assumptions only.",
        }

    def layer(
        self, business: str, ids: Sequence[int], minutes: int, include_existing: bool = False
    ) -> dict:
        if (
            not 1 <= len(ids) <= 3
            or len(set(ids)) != len(ids)
            or set(ids) - self.ids.keys()
            or not 3 <= minutes <= 45
        ):
            raise ValueError("Choose one to three distinct eligible junctions and a valid cutoff")
        if business == "warehouse" and any(
            self.candidates[self.ids[k]]["land_use"]["storage_lots"] <= 0 for k in ids
        ):
            raise ValueError("No nearby industrial storage evidence for the requested site")
        times = self.matrix(business)
        existing = self.existing[business]
        selected = times[[self.ids[k] for k in ids]].min(axis=0)
        reached = selected <= minutes * 60
        current = existing <= minutes * 60
        target = np.minimum(selected, existing) if include_existing else selected
        n = self.demographics["mapped_tracts"]
        tract = self.tract[self.valid]
        support = np.bincount(tract, weights=self.volume, minlength=n)

        def share(values: np.ndarray) -> list:
            num = np.bincount(tract, weights=self.volume * values, minlength=n)
            return [
                round(float(x / y), 5) if y > 0 else None for x, y in zip(num, support, strict=True)
            ]

        dots = []
        seen = set()
        for key in ids:
            profile = PROFILES[business]
            for kind, oid, cat, lon, lat, name in self.nearby[self.ids[key]]:
                if (kind, oid) in seen:
                    continue
                seen.add((kind, oid))
                if cat in profile.peers or cat in profile.complements:
                    dots.append(
                        {
                            "id": f"{kind}/{oid}",
                            "role": "peer" if cat in profile.peers else "complement",
                            "type": cat,
                            "point": [lon, lat],
                            "name": name,
                        }
                    )
        return {
            "archive": self.meta["id"],
            "business": business,
            "ids": list(ids),
            "minutes": minutes,
            "include_existing": include_existing,
            "support": support.round(3).tolist(),
            "coverage": share(target <= minutes * 60),
            "existing": share(current),
            "gain": share(reached & ~current),
            "seconds": share(existing),
            "nearby": dots,
            "access": accessible(target, self.volume, minutes),
            "newly_covered": float(self.volume[reached & ~current].sum()),
            "area_km2": float(self.area[reached].sum()),
            "notice": self.meta["notice"],
            "attribution": self.meta["attribution"],
            "license": self.meta["license"],
        }

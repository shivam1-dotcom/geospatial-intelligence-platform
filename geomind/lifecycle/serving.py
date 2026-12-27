"""Serve a generation consistently across every row in a historical request."""

import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from geomind.forecasting.features import Features
from geomind.forecasting.metrics import Intervals
from geomind.io import checksum, read_json, staged, write_json
from geomind.lifecycle.gates import contract, digest, predict
from geomind.lifecycle.ledger import Ledger
from geomind.lifecycle.package import load_package, location, require_eligible


def catalog(home: Path) -> dict:
    """Resolve the current local journal or a read-only, exported historical copy."""
    if (home / "deployments.sqlite").is_file():
        state = Ledger(home).status()
    else:
        record = read_json(home / "catalog.json")
        state = record["state"]
        if record["sha256"] != digest(state):
            raise ValueError("Catalog integrity failure")
    if not state["active"]:
        raise ValueError("No active model")
    versions = {v["id"]: v for v in state["versions"]}
    previous = None
    if state["generation"] != len(state["history"]) or len(versions) != len(state["versions"]):
        raise ValueError("Invalid release history")
    for i, event in enumerate(state["history"], 1):
        if (
            event["generation"] != i
            or event["previous"] != previous
            or event["active"] not in versions
        ):
            raise ValueError("Release history discontinuity")
        previous = event["active"]
    if previous != state["active"]:
        raise ValueError("Active release outside the journal")
    return state


def monitoring(home: Path, state: dict) -> dict | None:
    """Hide quality reports from superseded releases. A partial export is never accepted."""
    if (home / "deployments.sqlite").is_file():
        path = home / "monitoring" / "monitoring.json"
        if not path.is_file():
            return None
    else:
        key = read_json(home / "catalog.json").get("monitoring_sha256")
        if not key:
            return None
        path = home / "monitoring.json"
        if checksum(path) != key:
            raise ValueError("Monitoring integrity failure")
    result = read_json(path)
    if result["generation"] != state["generation"] or result["id"] != state["active"]:
        return None
    return result


def export_catalog(home: Path, destination: Path) -> dict:
    """Export weights, cards and receipts only. Leave tracking databases and settings private."""
    state = catalog(home)
    if (destination / "deployments.sqlite").exists() or destination.resolve() == home.resolve():
        raise ValueError("Specify an export directory separate from the registry")
    for receipt in state["versions"]:
        identifier = receipt["id"]
        card, _ = load_package(home, identifier)
        if card["sha256"] != receipt["artifact_sha256"]:
            raise ValueError("Catalog references a different native model")
        for name in ("model.txt", "card.json"):
            target = location(destination, identifier) / name
            with staged(target) as tmp:
                shutil.copyfile(location(home, identifier) / name, tmp)
        load_package(destination, identifier)
    envelope: dict[str, Any] = {"sha256": digest(state), "state": state}
    report = monitoring(home, state)
    if report:
        write_json(destination / "monitoring.json", report)
        envelope["monitoring_sha256"] = checksum(destination / "monitoring.json")
    write_json(destination / "catalog.json", envelope)
    return catalog(destination)


class Predictor:
    """A pinned release. Concurrent callers should serialize access to one native Booster."""

    def __init__(self, home: Path, f: Features, state: dict, identifier: str | None = None):
        self.f = f
        self.identifier = identifier or state["active"]
        if self.identifier not in {x["active"] for x in state["history"]}:
            raise ValueError("This release has never been activated")
        receipt = next(x for x in state["versions"] if x["id"] == self.identifier)
        self.version = receipt["version"]
        self.generation = state["generation"]
        self.active = state["active"] == self.identifier
        self.card, self.model = load_package(home, self.identifier)
        if self.card["sha256"] != receipt["artifact_sha256"]:
            raise ValueError("Catalog model hash mismatch")
        self.minutes = self.card["contract"]["horizon"]
        require_eligible(self.card, contract(f, self.minutes))
        self.intervals = Intervals(**self.card["validation"]["intervals"])
        self.first, self.stop = f.bounds("test", self.minutes)
        self.ids = self.card["contract"]["zones"]
        self.lookup = {k: i for i, k in enumerate(self.ids)}

    def infer(
        self, issues: list[int], zones: list[int] | None = None, threads: int = 1
    ) -> dict[str, Any]:
        """Compute points from features available at issuance. No actuals or test residuals."""
        ids = self.ids if zones is None else zones
        if (
            not 1 <= len(issues) <= 96
            or len(set(issues)) != len(issues)
            or min(issues) < self.first
            or max(issues) >= self.stop
        ):
            raise ValueError("Use 1-96 distinct issue indices within the complete test period")
        if not ids or len(set(ids)) != len(ids) or any(k not in self.lookup for k in ids):
            raise ValueError("Unknown, repeated or empty zone selection")
        t = np.repeat(issues, len(ids))
        z = np.tile([self.lookup[k] for k in ids], len(issues))
        x = self.f.design(t, z, self.minutes)
        values = predict(self.model, x, threads).reshape((len(issues), len(ids)))
        lower, upper = self.intervals.apply(values)
        times = self.f.panel.times
        frames = []
        for j, index in enumerate(issues):
            frames.append(
                dict(
                    index=index,
                    issue=times[index].isoformat(),
                    observed_until_exclusive=times[index - self.f.lag].isoformat(),
                    end=(times[index] + pd.Timedelta(minutes=self.minutes)).isoformat(),
                    forecast=values[j].tolist(),
                    lower=lower[j].tolist(),
                    upper=upper[j].tolist(),
                )
            )
        return dict(
            dataset=self.f.panel.dataset,
            id=self.identifier,
            generation=self.generation,
            active=self.active,
            version=self.version,
            horizon=self.minutes,
            level=self.intervals.level,
            zone_ids=ids,
            frames=frames,
            historical=True,
        )

    def batch(self, destination: Path, threads: int = 1) -> dict:
        import pyarrow as pa
        import pyarrow.parquet as pq

        if destination.suffix != ".parquet":
            raise ValueError("Choose a Parquet filename")
        schema = pa.schema(
            [
                ("index", pa.int32()),
                ("zone_id", pa.int32()),
                ("issue", pa.timestamp("us", tz="America/New_York")),
                ("observed_until_exclusive", pa.timestamp("us", tz="America/New_York")),
                ("end", pa.timestamp("us", tz="America/New_York")),
                ("forecast", pa.float32()),
                ("lower", pa.float64()),
                ("upper", pa.float64()),
            ],
            metadata={
                "release": self.identifier,
                "dataset": self.f.panel.dataset,
                "generation": str(self.generation),
                "version": str(self.version),
                "horizon": str(self.minutes),
                "level": str(self.intervals.level),
            },
        )
        n = 0
        with (
            staged(destination) as path,
            pq.ParquetWriter(path, schema, compression="zstd") as writer,
        ):
            for start in range(self.first, self.stop, 96):
                req = list(range(start, min(self.stop, start + 96)))
                result = self.infer(req, threads=threads)
                columns: dict[str, Any] = dict(
                    index=np.repeat(req, len(self.ids)), zone_id=np.tile(self.ids, len(req))
                )
                for col in ("issue", "observed_until_exclusive", "end"):
                    columns[col] = np.repeat(
                        [pd.Timestamp(row[col]).to_datetime64() for row in result["frames"]],
                        len(self.ids),
                    ).astype("datetime64[us]")
                for col in ("forecast", "lower", "upper"):
                    columns[col] = np.concatenate([row[col] for row in result["frames"]])
                block = pa.table(columns, schema=schema)
                writer.write_table(block)
                n += len(block)
        return dict(
            id=self.identifier,
            version=self.version,
            generation=self.generation,
            rows=n,
            horizon=self.minutes,
            first=self.first,
            stop_exclusive=self.stop,
            sha256=checksum(destination),
        )

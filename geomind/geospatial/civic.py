"""Immutable aggregates for dated crash reports, permit starts and three city inventories."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from geomind.config import STUDIES
from geomind.ingestion.civic import ASSETS
from geomind.io import fingerprint, verify_bundle

FILE = "counts.npz"
VERSION = "civic-layers-1"
MONTHS = STUDIES["full"].months
BOROUGHS = ("Bronx", "Brooklyn", "Manhattan", "Queens", "Staten Island")
ZONES = list(range(1, 264))
AREA_LAYERS = {"permits", "blockfaces"}
HISTORY = {"crashes", "permits"}
MEASURES = {
    "crashes": {
        "reports": "Crash reports",
        "with_injuries": "Reports with injuries",
        "injured": "People injured",
        "killed": "People killed",
        "pedestrians": "Pedestrians injured",
        "cyclists": "Cyclists injured",
    },
    "permits": {"permits": "Distinct permit IDs", "starts": "Start records"},
    "facilities": {"records": "Facility records"},
    "meters": {"records": "Meter records"},
    "blockfaces": {"records": "Block faces"},
}
TITLES = {
    "crashes": "Reported collisions",
    "permits": "Event permits",
    "meters": "Parking meters",
    "facilities": "Facilities and programs",
    "blockfaces": "Metered block faces",
}
DEFAULT = "All"
FULL_STREET = "Full street closure permits"


def shape(key: str, n_groups: int) -> tuple[int, int, int, int]:
    return (
        1 + len(MONTHS) if key in HISTORY else 1,
        n_groups,
        len(MEASURES[key]),
        1 + (len(BOROUGHS) if key in AREA_LAYERS else len(ZONES)),
    )


def reconcile(key: str, counts: np.ndarray, info: dict, source: dict) -> None:
    """Index zero is unplaced. The two borough layers must be entirely assigned."""
    groups = info["groups"]
    if (
        not groups
        or groups[0] != DEFAULT
        or len(set(groups)) != len(groups)
        or any(not isinstance(g, str) or not g or len(g) > 100 for g in groups)
        or counts.shape != shape(key, len(groups))
        or counts.dtype != np.int32
        or np.any(counts < 0)
        or info["rows"] != source["total"]
        or (key in AREA_LAYERS and counts[:, :, :, 0].any())
    ):
        raise ValueError("Invalid city archive dimensions or geography")
    records = 1 if key == "permits" else 0
    if counts[0, 0, records].sum() != info["rows"]:
        raise ValueError("Civic records differ from source")
    if key in HISTORY:
        if not np.array_equal(
            counts[1:, 0, records].sum(axis=1),
            [source["parts"][m]["schema"]["rows"] for m in MONTHS],
        ):
            raise ValueError("Monthly city rows differ from inputs")
        if not np.array_equal(counts[1:, :, records:].sum(axis=0), counts[0, :, records:]):
            raise ValueError("Calendar reconciles incorrectly")
    if key == "permits":
        if groups[-1] != FULL_STREET or counts[0, 0, 0].sum() != info["distinct_ids"]:
            raise ValueError("Invalid permit rollup")
        # The full-street subset overlaps the mutually exclusive event types.
        if (
            (counts[:, :, 0] > counts[:, :, 1]).any()
            or (counts[0, :, 0] > counts[1:, :, 0].sum(axis=0)).any()
            or (counts[0, :, 0] < counts[1:, :, 0].max(axis=0)).any()
            or (counts[:, -1] > counts[:, 0]).any()
        ):
            raise ValueError("Invalid distinct permit counts")
    if key != "crashes":
        exclusive = counts[:, 1:-1] if key == "permits" else counts[:, 1:]
        if not np.array_equal(exclusive.sum(axis=1), counts[:, 0]):
            raise ValueError("Categories do not reconcile")
    if key not in AREA_LAYERS:
        omissions = info["unplaced"]
        if (
            sum(omissions.values()) != counts[0, 0, 0, 0]
            or any(n < 0 for n in omissions.values())
            or int(counts[0, 0, 0, 1:].sum()) != info["mapped"]
        ):
            raise ValueError("Invalid coordinate accounting")


def identity(meta: dict, sources: dict, files: dict, layers: dict) -> dict:
    return {
        "version": VERSION,
        "dataset": meta["dataset"],
        "geometry": meta["files"]["analysis.parquet"],
        "months": MONTHS,
        "boroughs": list(BOROUGHS),
        "files": files,
        "sources": {
            k: {
                "updated": s["source_update"],
                "parts": {m: p["sha256"] for m, p in s["parts"].items()},
            }
            for k, s in sources["assets"].items()
        },
        "layers": layers,
    }


class Civic:
    def __init__(self, home: Path, meta: dict):
        rec = verify_bundle(home, (FILE,))
        raw = rec["source_receipt"]
        if (
            raw["id"] != fingerprint({k: v for k, v in raw.items() if k != "id"})
            or meta["zone_ids"] != ZONES
            or [s["month"] for s in meta["sources"]] != MONTHS
            or set(rec["layers"]) != set(MEASURES)
            or set(raw["assets"]) != set(MEASURES)
        ):
            raise ValueError("Incompatible city study")
        keys = identity(meta, raw, rec["files"], rec["layers"])
        if rec["release"] != fingerprint(keys) or any(rec[k] != v for k, v in keys.items()):
            raise ValueError("Changed city geography or inventory")
        with np.load(home / FILE, allow_pickle=False) as data:
            if set(data.files) != set(MEASURES):
                raise ValueError("Unexpected city archive members")
            self.counts = {}
            for asset in ASSETS:
                key = asset.key
                source = raw["assets"][key]
                if source["asset"] != asset.code or source["catalog"]["url"] != asset.catalog.url:
                    raise ValueError("Unexpected city source")
                counts = data[key]
                reconcile(key, counts, rec["layers"][key], source)
                counts.flags.writeable = False
                self.counts[key] = counts
        self.manifest = rec

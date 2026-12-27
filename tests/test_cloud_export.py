"""Check release, spatial and date semantics of the optional Google Cloud artifacts."""

import json
import re
from pathlib import Path

import numpy as np
import pytest
import shapely

from backend.snapshot import Snapshot
from geomind.io import verify_bundle
from scripts.export_cloud import TABLES, boundaries, export, observations

SAMPLE = Path("data/sample/nyc")


def test_export_agrees_with_terraform_calendar_and_shapes(tmp_path):
    root = tmp_path / "bigquery"
    receipt = export(SAMPLE, root)
    s = Snapshot(SAMPLE)
    assert receipt["rows"] == {"zone_days": 182 * len(s.ids), "zone_shapes": len(s.ids)}
    assert receipt["dataset"] == s.meta["dataset"]
    schema = Path("infra/gcp/analytics.tf").read_text()
    for name in TABLES:
        first = json.loads((root / name).read_text(encoding="utf-8").splitlines()[0])
        table = schema.split(Path(name).stem + " = {", 1)[1].split("}", 1)[0]
        fields = dict(re.findall(r'(\w+)\s*=\s*"(\w+)"', table))
        assert first.keys() == fields.keys()
        for field, kind in fields.items():
            assert (
                type(first[field])
                is {"INTEGER": int, "STRING": str, "DATE": str, "FLOAT": float, "BOOLEAN": bool}[
                    kind
                ]
            )
    with (root / TABLES[0]).open(encoding="utf-8") as file:
        days = [json.loads(line) for line in file]
    assert len({(r["zone_id"], r["local_day"]) for r in days}) == len(days)
    assert sum(r["recorded"] or 0 for r in days) == s.meta["total"]
    assert {r["local_day"] for r in days if r["expected_bins"] == 92} == {"2024-03-10"}
    assert all(r["dataset_id"] == s.meta["dataset"] for r in days)
    with (root / TABLES[1]).open(encoding="utf-8") as file:
        shapes = [json.loads(line) for line in file]
    assert [r["zone_id"] for r in shapes] == s.ids
    point = shapely.Point(-73.985, 40.758)
    assert [
        r["zone_id"] for r in shapes if shapely.from_geojson(r["geometry_json"]).covers(point)
    ] == [230]
    with pytest.raises(FileExistsError):
        export(SAMPLE, root)
    (root / TABLES[1]).write_text("{}\n")
    with pytest.raises(ValueError, match="Integrity"):
        verify_bundle(root, TABLES)


def test_missing_counts_and_no_mislabeled_geography():
    s = Snapshot(SAMPLE)
    s.pickups = s.pickups.copy()
    s.pickups[:96, 0] = np.nan
    assert next(observations(s))["recorded"] is None
    with pytest.raises(ValueError, match="totals"):
        list(observations(s))
    s.anchors[0] = [0, 0]
    with pytest.raises(ValueError, match="geography"):
        next(boundaries(s))
    s.precise = False
    with pytest.raises(ValueError, match="Analytical"):
        next(boundaries(s))

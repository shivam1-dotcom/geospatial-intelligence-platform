"""Inventory the published analytical files and validate time/zone alignment offline."""

from __future__ import annotations

import argparse
import gzip
import json
from collections import defaultdict
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow.parquet as pq
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "data" / "sample"
REFERENCE = ROOT / "docs" / "FILES.md"


def json_file(p: Path) -> Any:
    data = p.read_bytes()
    return json.loads(gzip.decompress(data) if p.suffix == ".gz" else data)


def check_windows(values: np.ndarray, rows: int, zones: int, horizon: int, *, padded: bool) -> None:
    """A forward total needs horizon/15 complete observations, including the issue bin."""
    valid = rows - horizon // 15 + 1
    if (
        horizon not in (15, 30, 60)
        or valid < 1
        or values.shape != (rows if padded else valid, zones)
    ):
        raise ValueError("Forecast axes disagree with the declared study")
    if not np.isfinite(values[:valid]).all() or (values[:valid] < 0).any():
        raise ValueError("Invalid prediction in a complete forward window")
    if padded and not np.isnan(values[valid:]).all():
        raise ValueError("Incomplete windows must be missing")


def validate(sample: Path = SAMPLE) -> None:
    local = sample / "nyc"
    spec = json_file(local / "snapshot.json")
    ids = spec["zone_ids"]
    count = len(ids)
    rows = spec["bins"] - spec["test_start"]
    if len(set(ids)) != count or spec["minutes"] != 15:
        raise ValueError("Invalid time or zone support")
    for name in [
        "forecast",
        "challenger",
        "xgboost",
        "civic/manifest",
        "services/manifest",
        "patterns/manifest",
        "register",
    ]:
        version = json_file(local / (name + ".json"))
        if version["dataset"] != spec["dataset"] or version.get("zone_ids", ids) != ids:
            raise ValueError(f"Unexpected dataset or zone order in {name}")
    with np.load(local / "history.npz", allow_pickle=False) as history:
        demand = history["pickups"]
        if (
            demand.shape != (spec["bins"], count)
            or history["arrivals"].shape != demand.shape
            or (demand < 0).any()
            or int(demand.sum()) != spec["total"]
        ):
            raise ValueError("Unexpected coverage or pickup count in the full release")
    for h in (15, 30, 60):
        with np.load(local / f"replay-{h}.npz", allow_pickle=False) as replay:
            if set(replay.files) != {"average", "day", "lightgbm", "poisson", "previous", "week"}:
                raise ValueError("Incomplete model comparison")
            for key in replay.files:
                check_windows(replay[key], rows, count, h, padded=True)
    for model in ["stgcn", "xgboost"]:
        with np.load(local / f"replay-{model}.npz", allow_pickle=False) as archive:
            for h in (15, 30, 60):
                check_windows(
                    archive[str(h)], rows, count, 60 if model == "stgcn" else h, padded=False
                )
    with np.load(local / "services/counts.npz", allow_pickle=False) as services:
        if not np.array_equal(services["pickups"][0], demand.reshape(-1, 4, count).sum(axis=1)):
            raise ValueError("Service counts disagree with the Yellow panel")
    with np.load(local / "patterns/counts.npz", allow_pickle=False) as patterns:
        for field in ("distances", "flows"):
            if not np.array_equal(patterns[field].sum(axis=(0, 2)), demand.sum(axis=0)):
                raise ValueError(f"Unreconciled {field} by origin")


def labels(keys: Any) -> str:
    return ", ".join(f"`{k}`" for k in sorted(keys))


def array_rows(values: Mapping[str, np.ndarray]) -> list[tuple[str, str]]:
    rows: dict[str, list[str]] = defaultdict(list)
    for key, a in values.items():
        size = " × ".join(str(n) for n in a.shape)
        if a.dtype.hasobject:
            raise ValueError("Object arrays are outside the sample format")
        dtype = f"U{a.dtype.itemsize // 4}" if a.dtype.kind == "U" else a.dtype.name
        rows[f"`{dtype}` · {size}"].append(key)
    return [(group, labels(keys)) for group, keys in sorted(rows.items())]


def details(p: Path) -> list[tuple[str, str]]:
    if p.suffix == ".npz":
        with np.load(p, allow_pickle=False) as values:
            return array_rows(values)
    if p.suffix == ".npy":
        return array_rows({p.stem: np.load(p, allow_pickle=False)})
    if p.suffix == ".parquet":
        table = pq.ParquetFile(p)
        return [
            (
                f"{table.metadata.num_rows:,} rows",
                ", ".join(f"`{field.name}` ({field.type})" for field in table.schema_arrow),
            )
        ]
    if p.suffix in {".webp", ".png"}:
        with Image.open(p) as img:
            return [(f"{img.width} × {img.height} pixels", img.mode)]
    if p.name.endswith(".jsonl.gz"):
        with gzip.open(p, "rb") as source:
            count = sum(1 for row in source if row.strip())
        return [(f"{count:,} elements", "[OSM record order](../data/sample/osm-nyc/README.md)")]
    if p.suffix not in {".gz", ".json"}:
        raise ValueError(f"Undocumented sample format in {p.name}")
    body = json_file(p)
    if p.name.endswith(".geojson.gz"):
        features = body["features"]
        return [
            (
                f"{len(features):,} features",
                labels({k for feature in features for k in feature["properties"]}),
            )
        ]
    if isinstance(body, list):
        items = (
            labels({k for row in body for k in row})
            if all(isinstance(r, dict) for r in body)
            else "Ordered array"
        )
        return [(f"{len(body):,} entries", items)]
    if p.name == "buildings.json":
        return [(f"{len(body):,} H3 keys", "Building counts and approximate footprint areas")]
    if p.name == "events.json.gz":
        return [(f"{len(body):,} site keys", "Flood observation histories")]
    return [(f"{len(body):,} fields", labels(body))]


def render(sample: Path = SAMPLE) -> str:
    paths = sorted(
        (
            p
            for p in sample.rglob("*")
            if p.is_file() and p.suffix != ".md" and not p.name.startswith(".")
        ),
        key=lambda p: (p.parent.relative_to(sample).as_posix(), p.name),
    )
    lines = [
        "# Offline file reference",
        "",
        f"These **{len(paths)} files** are the analytical contents of [data/sample](../data/sample). See the [data dictionary](../DATA_DICTIONARY.md) for units, missing values, time axes, spatial support and join rules. The [model cards](../MODEL_CARD.md) document fitting and evaluation.",
        "",
        "Generated with [scripts/dictionary.py](../scripts/dictionary.py). Array shapes follow storage order. Each array group has a common type and shape. Field lists are alphabetical except for Parquet, which uses physical order. JSON objects show top-level keys, record lists show the union of field names, and GeoJSON shows feature properties. Pixel sizes are width by height.",
        "",
    ]
    previous = ""
    for index, p in enumerate(paths):
        rel = p.relative_to(sample)
        directory = rel.parent.as_posix()
        if previous != directory:
            lines.extend(
                [
                    f"## `{directory}`",
                    "",
                    "| File | Size or type | Fields or contents |",
                    "|---|---|---|",
                ]
            )
            previous = directory
        name = f"[`{p.name}`](../data/sample/{rel.as_posix()})"
        for kind, items in details(p):
            lines.append(f"| {name} | {kind} | {items} |")
            name = "↳"
        if index + 1 < len(paths) and p.parent != paths[index + 1].parent:
            lines.append("")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        action="store_true",
        help="Rebuild the reference from the complete packaged sample",
    )
    args = parser.parse_args()
    validate()
    result = render()
    if args.write:
        REFERENCE.write_text(result, encoding="utf8", newline="\n")
    elif result != REFERENCE.read_text(encoding="utf8"):
        raise SystemExit("Stale file reference. Check changes and regenerate with --write.")
    print("Verified release axes, model windows, counts and sample file reference")


if __name__ == "__main__":
    main()

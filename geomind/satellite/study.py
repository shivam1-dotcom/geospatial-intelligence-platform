"""Compare frozen fits, reproduce held-out decisions and create a full regional mosaic."""

import gc
from pathlib import Path
from time import perf_counter

import numpy as np
import rasterio as rio
from pyproj import Transformer
from scipy import ndimage

from geomind.io import checksum, fingerprint, read_json, verify_bundle, write_json
from geomind.satellite.catalog import EPSG, IO, NOTICE
from geomind.satellite.forest import NAME, Portable
from geomind.satellite.grid import NA, OPT_YEARS, H, grid, transform
from geomind.satellite.infer import Predictor, paired_input, score_change
from geomind.satellite.metrics import (
    BINARY,
    confusion,
    metrics,
    segment_scores,
    threshold_on_validation,
)
from geomind.satellite.prepare import CLASSES, encode
from geomind.satellite.split import (
    Normalizer,
    Tile,
    archive,
    change_label,
    load_split,
    split_mask,
    version,
)

COVER = (NAME, "unet", "deeplabv3plus", "segformer")
CHANGE = "siamese"
WEIGHTS = (*COVER, CHANGE)
PREDICTIONS = tuple(
    [f"{p}-{y}.tif" for p in ("classification", "strength") for y in OPT_YEARS]
    + ["transition.tif", "change-score.tif", "split.tif"]
)
REVIEW_MIN_CELLS = 4
DISCLAIMER = (
    "Exploratory regional predictions. Annual reference labels are model-derived. "
    "A difference can reflect season, shadows, surface conditions or model error. "
    "Review clusters do not establish construction or activity at any address."
)


def model_file(models: Path, name: str) -> Path:
    if name not in WEIGHTS:
        raise ValueError("Unrecognized cover or change model")
    return models / (name + (".npz" if name == NAME else ".safetensors"))


def checked(models: Path, reports: Path, archive_id: str) -> dict:
    result = {}
    for name in WEIGHTS:
        report = read_json(reports / (name + ".json"))
        if (
            report["name"] != name
            or report["split"] != archive_id
            or report["sha256"] != checksum(model_file(models, name))
        ):
            raise ValueError("Incompatible report or weights for " + name)
        result[name] = report
    if (
        len({result[n]["test"]["pooled"]["n"] for n in COVER}) != 1
        or len(
            {result[n]["test"]["post_classification_change"]["n"] for n in COVER}
            | {result[CHANGE]["test"]["n"]}
        )
        != 1
    ):
        raise ValueError("Unmatched study populations")
    return result


def restore(models: Path, report: dict, threads: int) -> Predictor:
    name = report["name"]
    norm = Normalizer(**report["normalization"])
    path = model_file(models, name)
    if checksum(path) != report["sha256"]:
        raise ValueError("Corrupt weights")
    if name == NAME:
        return Portable(path, norm).predict
    import torch

    from geomind.satellite.train import load_network

    torch.set_num_threads(threads)
    torch.use_deterministic_algorithms(True)
    return load_network(name, norm, path).predictor()


def select(reports: dict) -> tuple[str, dict[str, float]]:
    scores = {
        k: float(
            reports[k]["validation_iou"]
            if k == NAME
            else reports[k]["validation"]["pooled"]["mean_iou"]
        )
        for k in COVER
    }
    if not np.isfinite(list(scores.values())).all():
        raise ValueError("Missing validation metric")
    return max(COVER, key=lambda k: scores[k]), scores


def spectral(tiles: list[Tile], norm: Normalizer) -> tuple[np.ndarray, np.ndarray]:
    actual = []
    values = []
    for tile in tiles:
        diff = np.abs(np.diff(norm.apply(tile.raw)[:, :6], axis=0)[0]).mean(0)
        values.append(diff / (1 + diff))
        actual.append(change_label(tile.labels))
    return np.stack(actual), np.stack(values)


def components(mask: np.ndarray) -> tuple[np.ndarray, list]:
    """Keep at least four 8-connected cells and report an interior pixel near each centroid."""
    labels, n = ndimage.label(mask, structure=np.ones((3, 3), dtype="uint8"))
    counts = np.bincount(labels.ravel(), minlength=n + 1)
    keep = counts >= REVIEW_MIN_CELLS
    keep[0] = False
    unique = np.flatnonzero(keep)
    ordered = sorted(unique, key=lambda i: (-counts[i], i))
    boxes = ndimage.find_objects(labels)
    gps = Transformer.from_crs(EPSG, 4326, always_xy=True)
    rows = []
    for i in ordered:
        roi = boxes[i - 1]
        y, x = np.where(labels[roi] == i)
        j = int(np.argmin((x - x.mean()) ** 2 + (y - y.mean()) ** 2))
        col = x[j] + roi[1].start
        row = y[j] + roi[0].start
        east, north = rio.transform.xy(transform(), int(row), int(col))
        lon, lat = gps.transform(east, north)
        rows.append(
            {
                "point": [round(lon, 6), round(lat, 6)],
                "cells": int(counts[i]),
                "ha": round(counts[i] * 0.04, 2),
            }
        )
    return keep[labels], rows


def flags(
    pred: np.ndarray, source: np.ndarray, score: np.ndarray, cut: float
) -> tuple[np.ndarray, list]:
    """Code 1 no model signal, 2 maps differ, 3 change model only, 4 both, 5 clustered review."""
    valid = (source > 0).all(axis=0)
    classified = (pred[0] != pred[1]) & valid
    binary = (score >= cut) & valid
    out = np.where(valid, 1 + classified.astype("uint8") + 2 * binary.astype("uint8"), 0).astype(
        "uint8"
    )
    growth = (out == 4) & (pred[0] == 2) & (pred[1] == 3) & (source == 1).all(axis=0)
    keep, rows = components(growth)
    out[keep] = 5
    return out, rows


def holdout(root: Path, seg: Predictor, delta: Predictor, reports: dict, winner: str) -> dict:
    norm = Normalizer(**reports[winner]["normalization"])
    valid = load_split(root, "validation")
    y, v = spectral(valid, norm)
    spectral_cut, _ = threshold_on_validation(y, v)
    del valid, y, v
    tiles = load_split(root, "test")
    truth, spectral_pred = spectral(tiles, norm)
    cutoff = reports[CHANGE]["validation"]["cut"]
    binary = np.zeros((2, 2), dtype="int64")
    coverage = np.zeros((2, 3, 3), dtype="int64")
    expansion = np.zeros((2, 2), dtype="int64")
    consensus = np.zeros((2, 2), dtype="int64")
    primary = np.zeros((2, 2), dtype="int64")
    for t in tiles:
        predicted = np.stack([seg(x).argmax(0) + 1 for x in t.raw])
        coverage += np.stack([confusion(a, b) for a, b in zip(t.labels, predicted, strict=True)])
        score = delta(paired_input(t.raw))[1]
        flag, _ = flags(predicted, t.source, score, cutoff)
        changed = change_label(t.labels)
        binary += confusion(changed, np.where(score >= cutoff, 2, 1), 2)
        consensus += confusion(changed, np.where(flag >= 4, 2, 1), 2)
        original_only = np.where((t.source == 1).all(axis=0), changed, 0)
        primary += confusion(original_only, np.where(score >= cutoff, 2, 1), 2)
        actual = np.where(changed > 0, 1 + ((t.labels[0] == 2) & (t.labels[1] == 3)), 0)
        expansion += confusion(actual, np.where(flag == 5, 2, 1), 2)
    replay = segment_scores(coverage)
    if (
        replay["pooled"]["confusion"] != reports[winner]["test"]["pooled"]["confusion"]
        or binary.tolist() != reports[CHANGE]["test"]["confusion"]
    ):
        raise ValueError("Saved network did not reproduce whole-core evaluation")
    return {
        "replayed": {"land_cover": int(coverage.sum()), "change": int(binary.sum())},
        "change": {
            "always_stable": metrics(confusion(truth, np.ones_like(truth), 2), BINARY),
            "spectral_difference": score_change(truth, spectral_pred, spectral_cut),
            "classification_difference": reports[winner]["test"]["post_classification_change"],
            "siamese": reports[CHANGE]["test"],
            "consensus": metrics(consensus, BINARY),
        },
        "siamese_primaries_only": metrics(primary, BINARY) if primary.any() else None,
        "review_rule": metrics(expansion, ("other", "vegetation_to_built")),
    }


def statistics(labels: np.ndarray) -> dict:
    a, b = labels
    valid = (a > 0) & (b > 0)
    count = np.bincount((3 * (a[valid].astype(np.int64) - 1) + b[valid] - 1), minlength=9).reshape(
        3, 3
    )
    before = count.sum(axis=1)
    after = count.sum(axis=0)
    return {
        "common_cells": int(valid.sum()),
        "classes": list(CLASSES),
        "transition_cells": count.tolist(),
        "before_km2": (before * 0.0004).round(4).tolist(),
        "after_km2": (after * 0.0004).round(4).tolist(),
        "gross_to_built_km2": round(float(count[:2, 2].sum() * 0.0004), 4),
        "gross_from_built_km2": round(float(count[2, :2].sum() * 0.0004), 4),
        "net_built_km2": round(float((after[2] - before[2]) * 0.0004), 4),
    }


def full(
    root: Path, dest: Path, seg: Predictor, delta: Predictor, cutoff: float, winner: str
) -> dict:
    # Keep integer inputs until each inference batch. Each pixel is evaluated, including buffers.
    raw: list[np.ndarray] = []
    sources: list[np.ndarray] = []
    reference: list[np.ndarray] = []
    for year in OPT_YEARS:
        for name, target in (("optical", raw), ("source", sources), ("reference", reference)):
            with rio.open(root / f"{name}-{year}.tif") as ds:
                target.append(ds.read() if name == "optical" else ds.read(1))
    source = np.stack(sources)
    data = np.stack(raw)
    del raw
    pred = np.empty((2, H, H), dtype="uint8")
    summaries = []
    for i, year in enumerate(OPT_YEARS):
        print("Regional", winner, year, flush=True)
        proba = seg(data[i])
        obs = source[i] > 0
        pred[i] = np.where(obs, proba.argmax(axis=0) + 1, 0)
        top = proba.max(axis=0)
        summaries.append(
            {
                "year": year,
                "mean_max_score": float(top[obs].mean()),
                "below_0_6": float((top[obs] < 0.6).mean()),
            }
        )
        with grid(
            dest / f"classification-{year}.tif",
            ["land_cover"],
            categorical=True,
            credit=NOTICE + " / " + IO,
            algorithm=winner,
            legend="1 water, 2 vegetation, 3 built",
        ) as ds:
            ds.write(pred[i], 1)
        with grid(
            dest / f"strength-{year}.tif",
            ["max_class_score"],
            scale=0.0001,
            algorithm=winner,
            credit=NOTICE + " / " + IO,
        ) as ds:
            ds.write(np.where(obs, encode(top), NA).astype("int16"), 1)
        del proba, top
    print("Regional change", flush=True)
    score = delta(paired_input(data))[1]
    del data
    flag, rows = flags(pred, source, score, cutoff)
    with grid(
        dest / "transition.tif",
        ["review"],
        categorical=True,
        credit=NOTICE + " / " + IO,
        legend="1 no signal, 2 maps differ, 3 paired only, 4 both, 5 vegetation to built review",
    ) as ds:
        ds.write(flag, 1)
    with grid(
        dest / "change-score.tif",
        ["change_score"],
        scale=0.0001,
        credit=NOTICE + " / " + IO,
        threshold=str(cutoff),
    ) as ds:
        ds.write(np.where(flag > 0, encode(score), NA).astype("int16"), 1)
    with grid(
        dest / "split.tif",
        ["spatial_split"],
        categorical=True,
        legend="0 buffer, 1 train, 2 validation, 3 test",
    ) as ds:
        ds.write(split_mask(), 1)
    ref = np.stack(reference)
    common = np.asarray((ref > 0).all(0) & (pred > 0).all(0))
    return {
        "class_scores": summaries,
        "predictions": statistics(pred),
        "predicted_on_reference": statistics(np.where(common[None], pred, 0)),
        "reference_on_common": statistics(np.where(common[None], ref, 0)),
        "signals_including_unknown": np.bincount(flag.ravel(), minlength=6).tolist(),
        "review_clusters": len(rows),
        "largest_clusters": rows[:30],
        "review_ha": round(sum(row["ha"] for row in rows), 2),
    }


def run(home: Path, models: Path, reports: Path, threads: int = 2) -> dict:
    begin = perf_counter()
    root, meta = archive(home)
    fits = checked(models, reports, version(meta))
    winner, validation = select(fits)
    print("Validation selected", winner, flush=True)
    seg = restore(models, fits[winner], threads)
    delta = restore(models, fits[CHANGE], threads)
    hold = holdout(root, seg, delta, fits, winner)
    print("Checked", hold["replayed"], flush=True)
    gc.collect()
    dest = home / "gold" / "satellite"
    with rio.Env(GDAL_CACHEMAX=32 * 1024 * 1024):
        region = full(root, dest, seg, delta, fits[CHANGE]["validation"]["cut"], winner)
    report = {
        "archive": meta["id"],
        "split": version(meta),
        "selection": "highest stitched validation mean IoU",
        "selected": winner,
        "validation": validation,
        "test": {k: fits[k]["test"]["pooled"] for k in COVER},
        "weights": {k: v["sha256"] for k, v in fits.items()},
        "holdout": hold,
        "region": region,
        "notice": DISCLAIMER,
        "sources": [NOTICE, IO],
        "files": {k: checksum(dest / k) for k in PREDICTIONS},
    }
    write_json(dest / "manifest.json", {**report, "id": fingerprint(report)})
    return {**verify_bundle(dest, PREDICTIONS), "seconds": perf_counter() - begin}

"""Facility and H3 accessibility from OSM data. Reports use the snapped junction only."""

import shutil
from pathlib import Path

import h3
import numpy as np

from geomind.io import checksum, read_json, staged, write_json
from geomind.transport.matrix import MatrixRouter
from geomind.transport.network import COS_LAT, Network, metres, records
from geomind.transport.search import Costs, NoPath, describe

SNAP_LIMIT = 550.0


def publish(src: Path, dest: Path) -> dict:
    """Keep the observations in an ODbL folder separate from the TLC forecast archive."""
    manifest = read_json(src / "extract.json")
    files = {}
    for name in ("places.jsonl.gz", "buildings.json"):
        with staged(dest / name) as tmp:
            shutil.copyfile(src / name, tmp)
            digest = checksum(tmp)
            if digest != manifest["files"][name]:
                raise ValueError("Inconsistent place observations")
            files[name] = digest
    meta = {
        k: manifest[k] for k in ("source", "as_of", "license", "attribution", "bounds", "places")
    }
    meta.update({"files": files, "building_ways": manifest["counts"]["buildings"]})
    write_json(dest / "observations.json", meta)
    return meta


class Facilities:
    def __init__(self, net: Network, path: Path, category: str):
        meta = read_json(path / "observations.json")
        places = path / "places.jsonl.gz"
        if category not in meta["places"]:
            raise ValueError("Unknown facility category")
        if meta["source"] != net.meta["source"] or checksum(places) != meta["files"][places.name]:
            raise ValueError("Facility data version mismatch")
        self.category = category
        self.items = [item for item in records(places) if item[2] == category]
        if not self.items:
            raise ValueError("No mapped facilities of this category")
        x = np.array([item[3:5] for item in self.items])
        _, id_ = net.tree.query(x * [COS_LAT, 1])
        self.nodes = net.core[id_]
        self.offsets = np.array(
            [metres(pt[0], pt[1], *net.xy(j)) for pt, j in zip(x, self.nodes, strict=True)]
        )

    def nearest(self, router: MatrixRouter, start: int, scenario: Costs, k: int = 1) -> dict:
        if not 1 <= k <= 5:
            raise ValueError("Choose one to five facilities")
        net = router.net
        tree = router.tree(router.graph(scenario), start)
        distance = tree.minimum(net)[self.nodes]
        valid = (self.offsets <= SNAP_LIMIT) & np.isfinite(distance)
        selected = np.flatnonzero(valid)
        if not len(selected):
            raise NoPath("No reachable mapped facilities in this category")
        places = []
        used = set()
        for i in selected[np.argsort(distance[selected], kind="stable")]:
            node = int(self.nodes[i])
            if node in used:
                continue
            used.add(node)
            feature, code, cat, lon, lat, name = self.items[i]
            places.append(
                {
                    "id": f"{feature}/{code}",
                    "name": name or cat.title(),
                    "point": [lon, lat],
                    "snap": net.xy(node),
                    "offset_m": round(float(self.offsets[i]), 1),
                    "route": describe(net, tree.path(net, node), scenario, detail=False),
                }
            )
            if len(places) == k:
                break
        return {
            "category": self.category,
            "mapped": len(self.items),
            "eligible": len(selected),
            "snap_limit_m": SNAP_LIMIT,
            "places": places,
        }


def catchment(
    router: MatrixRouter, start: int, scenario: Costs, minutes: int, resolution: int = 9
) -> dict:
    """Dissolve cells containing at least one reachable junction. Excludes off-network travel."""
    if not 1 <= minutes <= 60 or resolution not in (8, 9, 10) or scenario.metric != "time":
        raise ValueError("Use 1–60 minutes, time costs and resolution 8 to 10")
    net = router.net
    cutoff = minutes * 60
    tree = router.tree(router.graph(scenario), start, cutoff)
    values = tree.minimum(net)
    nodes = np.flatnonzero(values <= cutoff)
    cells = sorted({h3.latlng_to_cell(net.lat[i], net.lon[i], resolution) for i in nodes})
    polygons = h3.h3shape_to_geo(h3.cells_to_h3shape(cells))
    return {
        "minutes": minutes,
        "resolution": resolution,
        "reached_junctions": len(nodes),
        "cells": len(cells),
        "geometry": polygons,
        "method": "H3 cells containing reachable junctions. No off-network access or walking time.",
    }

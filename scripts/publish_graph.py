"""Publish the prespecified seed-42 graph-only challenger separately from the baseline contest."""

import argparse
import shutil
from pathlib import Path

import numpy as np

from geomind.config import HORIZONS, Settings
from geomind.io import checksum, read_json, staged, write_json
from geomind.research.graph import folder, read


def publish(cfg: Settings, run: str, bundle: Path, models: Path) -> dict:
    if len(run) != 16 or not run.isalnum():
        raise ValueError("Choose a graph run ID")
    home = cfg.home / "research" / cfg.profile / run
    record = read_json(home / "run.json")
    opts = record["config"]["options"]
    if opts["model"] != "stgcn" or opts["weather"] or not opts["connected"] or opts["seed"] != 42:
        raise ValueError("Only the prespecified graph-only run can be attached via this command")
    graph, info = read(cfg)
    meta = read_json(bundle / "snapshot.json")
    reference = read_json(bundle / "forecast.json")
    if (
        record["id"] != run
        or meta["dataset"] != record["config"]["dataset"]
        or info["id"] != record["config"]["graph"]
        or meta["zone_ids"] != graph.ids.tolist()
        or record["interval_edges"] != reference["edges"]
    ):
        raise ValueError("Study, graph or interval bins do not match")
    for name, sha in record["files"].items():
        if Path(name).name != name or checksum(home / name) != sha:
            raise ValueError("Damaged experiment")
    archive = bundle / "replay-stgcn.npz"
    with np.load(home / "predictions.npz", allow_pickle=False) as saved:
        t = saved["t"]
        if not np.array_equal(t, np.arange(meta["test_start"], meta["bins"] - 3)):
            raise ValueError("Publication requires contiguous complete issue times")
        p = saved["prediction"]
        if not np.isfinite(p).all() or (p < 0).any() or p.shape != (len(t), len(graph.ids), 3):
            raise ValueError("Bad multi-horizon tensor")
        with staged(archive) as tmp:
            np.savez_compressed(tmp, **{str(h): p[:, :, i] for i, h in enumerate(HORIZONS)})
    models.mkdir(exist_ok=True, parents=True)
    for src in (
        home / "run.json",
        home / "weights.safetensors",
        home / "learning.json",
        folder(cfg) / "graph.json",
        folder(cfg) / "relations.npz",
    ):
        shutil.copyfile(src, models / src.name)
    challenge = {
        "name": "stgcn",
        "id": run,
        "graph": info["id"],
        "dataset": meta["dataset"],
        "file": archive.name,
        "sha256": checksum(archive),
        "start": int(t[0]),
        "stop": int(t[-1] + 1),
        "revision": record["revision"],
        "parameters": record["parameters"],
        "duration_s": record["duration_s"],
        "learning": record["learning"],
        "options": opts,
        "mix": record["edge_mix"],
        "horizons": record["horizons"],
    }
    write_json(bundle / "challenger.json", challenge)
    return challenge


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--bundle", type=Path, default=Path("data/sample/nyc"))
    parser.add_argument("--models", type=Path, default=Path("models/nyc/stgcn"))
    args = parser.parse_args()
    print(publish(Settings(profile="full"), args.run, args.bundle, args.models)["sha256"])

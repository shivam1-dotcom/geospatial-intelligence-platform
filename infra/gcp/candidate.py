"""Train and recheck one non-serving LightGBM candidate on the archived NYC panel."""

import argparse
import json
import os
import re
import tempfile
from pathlib import Path
from uuid import uuid4

from backend.explain import replay_features
from backend.snapshot import Snapshot
from geomind.io import checksum, read_json, write_json
from geomind.lifecycle.package import location, train_candidate, verify


def output_folder(bucket: str) -> Path:
    if not re.fullmatch("[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket):
        raise ValueError("Supply the name of the deployment's model bucket")
    base = Path("/gcs") / bucket
    if not base.is_dir():
        raise ValueError("Expected a mounted model bucket in the training environment")
    return base / "candidates"


def publish(folder: Path, destination: Path, execution: dict) -> dict:
    """Write a completion marker only after all files can be retrieved and verified."""
    job = uuid4().hex
    target = destination / job
    target.mkdir(parents=True, exist_ok=False)
    files = {}
    for name in ("model.txt", "card.json", "execution.json"):
        original = folder / name
        result = target / name
        expected = checksum(original)
        with result.open("xb") as out:
            out.write(original.read_bytes())
        if checksum(result) != expected:
            raise ValueError("Failed read-back on candidate output")
        files[name] = expected
    receipt = dict(job=job, release=execution["id"], files=files, deployed=False)
    with (target / "complete.json").open("x", encoding="utf-8", newline="\n") as out:
        print(json.dumps(receipt, indent=2, sort_keys=True), file=out)
    if read_json(target / "complete.json") != receipt:
        raise ValueError("Failed completion receipt check")
    return receipt


def train(destination: Path, rounds: int, snapshot: Path = Path("data/sample/nyc")) -> dict:
    data = Snapshot(snapshot)
    f = replay_features(data)
    with tempfile.TemporaryDirectory() as work:
        home = Path(work)
        execution = train_candidate(home, f, 60, rounds, threads=2)
        revision = os.getenv("GEOMIND_GIT_REVISION")
        if revision:
            if not re.fullmatch("[0-9a-f]{40}", revision):
                raise ValueError("Invalid image revision")
            execution["revision"] = revision
        execution["snapshot_sha256"] = checksum(snapshot / "snapshot.json")
        card = verify(home, execution["id"], f, 60, threads=2)
        execution["validation"] = card["validation"]["checks"]
        folder = location(home, execution["id"])
        write_json(folder / "execution.json", execution)
        return publish(folder, destination, execution)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    where = parser.add_mutually_exclusive_group(required=True)
    where.add_argument("--local", type=Path)
    where.add_argument("--bucket")
    parser.add_argument("--rounds", type=int, default=120)
    args = parser.parse_args()
    if args.bucket and not os.getenv("GEOMIND_GIT_REVISION"):
        parser.error("Build the training image with its exact revision")
    output = output_folder(args.bucket) if args.bucket else args.local
    print(json.dumps(train(output, args.rounds), indent=2))

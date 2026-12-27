"""Recompute the secondary fleet analysis from published, paired simulation outcomes."""

import argparse
from hashlib import sha256
from pathlib import Path

import pandas as pd

from geomind.fleet.sensitivity import sensitivity
from geomind.io import read_json, write_json

REPORT = Path("reports/fleet-economics.json")


def study() -> dict:
    paths = [
        Path("reports/fleet-paired.csv"),
        Path("reports/fleet-study.json"),
        Path("geomind/fleet/sensitivity.py"),
        Path("scripts/fleet_economics.py"),
    ]
    summary = sensitivity(pd.read_csv(paths[0]), read_json(paths[1]))
    # The simulator's CSV writer uses platform newlines. Match the LF checkout.
    summary["input_sha256_lf"] = {
        p.as_posix(): sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest() for p in paths
    }
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    options = parser.parse_args()
    result = study()
    if options.verify:
        if result != read_json(REPORT):
            raise SystemExit("Published sensitivity differs from paired records")
    else:
        write_json(REPORT, result)
    for name, values in result["comparisons"].items():
        print(name, values["served"], values["crossover_usd"])

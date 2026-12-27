"""Check archived CPU and CUDA evidence, optionally with the original output arrays."""

import argparse
import json
from pathlib import Path

from geomind.io import write_json
from pipelines.accelerator_audit import audit

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("reports/acceleration.json"))
    parser.add_argument(
        "--work", type=Path, help="Also recheck arrays in this private full-run directory"
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = audit(args.source, args.work)
    if args.output:
        write_json(args.output, result)
    print(json.dumps(result, indent=2))

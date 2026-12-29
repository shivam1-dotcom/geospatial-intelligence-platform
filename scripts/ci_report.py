"""Require a nonempty, complete JUnit report and summarize it on the Actions run."""

import argparse
import os
from collections import Counter
from pathlib import Path

from scripts.test_evidence import suite


def check(path: Path, minimum: int) -> str:
    cases, seconds = suite(path)
    counts = Counter(cases.values())
    if len(cases) < minimum or counts["passed"] != len(cases):
        raise ValueError(
            f"Incomplete {path.name}: {len(cases)} cases, expected at least {minimum}, "
            f"outcomes {dict(counts)}"
        )
    return f"**{path.stem.title()}** · {len(cases)} passed · 0 skipped · {seconds:g} seconds"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--minimum", type=int, required=True)
    args = parser.parse_args()
    line = check(args.report, args.minimum)
    print(line)
    if dest := os.getenv("GITHUB_STEP_SUMMARY"):
        with Path(dest).open("a", encoding="utf8") as output:
            print(line, file=output)


if __name__ == "__main__":
    main()

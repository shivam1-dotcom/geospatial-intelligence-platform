"""Aggregate JUnit cases and union measured lines across isolated GeoMind test jobs."""

from __future__ import annotations

import argparse
import platform
import re
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree

from geomind.io import checksum, fingerprint, read_json, write_json

PACKAGES = ("backend", "geomind")


def suite(path: Path) -> tuple[dict[str, str], float]:
    root = ElementTree.parse(path)
    cases = {}
    for row in root.iter("testcase"):
        identifier = row.attrib["classname"] + "::" + row.attrib["name"]
        if identifier in cases:
            raise ValueError("Duplicate test in the same job")
        state = next(
            (tag for tag in ("error", "failure", "skipped") if row.find(tag) is not None), "passed"
        )
        cases[identifier] = state
    seconds = sum(float(x.attrib["time"]) for x in root.iter("testsuite"))
    if not cases or seconds < 0:
        raise ValueError("Empty or invalid test report")
    return cases, round(seconds, 3)


def lines(path: Path) -> tuple[dict[str, set[int]], dict[str, set[int]]]:
    files = read_json(path)["files"]
    included = {}
    executed = {}
    for raw, entry in files.items():
        p = raw.replace("\\", "/")
        if p.split("/", 1)[0] not in PACKAGES or ".." in p.split("/"):
            raise ValueError("Expected only relative GeoMind or backend source paths")
        hits = set(entry["executed_lines"])
        misses = set(entry["missing_lines"])
        if hits & misses or len(hits | misses) != entry["summary"]["num_statements"]:
            raise ValueError("Inconsistent statement totals")
        included[p] = hits | misses
        executed[p] = hits
    if not included:
        raise ValueError("No measured source files")
    return included, executed


def summarize(included: dict[str, set[int]], executed: dict[str, set[int]]) -> dict:
    result = {}
    for name in [*PACKAGES, "combined"]:
        paths = [p for p in included if name == "combined" or p.startswith(name + "/")]
        n = sum(len(included[p]) for p in paths)
        hits = sum(len(executed[p]) for p in paths)
        if n == 0:
            raise ValueError("Empty code group")
        result[name] = {"statements": n, "covered": hits, "line_percent": round(hits * 100 / n, 3)}
    return result


def evidence(folder: Path, jobs: list[str], revision: str) -> dict:
    """Inputs come from the same checkout. Cross-job retries never erase a failure."""
    if not jobs or len(set(jobs)) != len(jobs) or not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Supply unique job names and the tested revision")
    reference = None
    union: dict[str, set[int]] = {}
    states: dict[str, set[str]] = {}
    checks = {}
    first_skips: set[str] = set()
    for i, key in enumerate(jobs):
        if not re.fullmatch("[a-z][a-z0-9-]*", key):
            raise ValueError("Invalid job name")
        tests = folder / (key + ".xml")
        coverage = folder / (key + ".json")
        items, seconds = suite(tests)
        included, executed = lines(coverage)
        if reference is None:
            reference = included
            union = {p: set() for p in reference}
            first_skips = {test for test, result in items.items() if result == "skipped"}
        if reference != included:
            raise ValueError(
                "Jobs measured different statements. Re-run against the same checkout."
            )
        for path, hits in executed.items():
            union[path].update(hits)
        for test, outcome in items.items():
            states.setdefault(test, set()).add(outcome)
        counts = Counter(items.values())
        checks[key] = {
            "order": i + 1,
            "counts": dict(counts),
            "seconds": seconds,
            "junit_sha256": checksum(tests),
            "coverage_sha256": checksum(coverage),
            "case_names": fingerprint(sorted(items)),
            "coverage": summarize(included, executed),
            "supplementary_cases": sorted(
                k for k, v in items.items() if v == "passed" and k in first_skips
            ),
        }
    failed = sorted(test for test, results in states.items() if results & {"error", "failure"})
    unrun = sorted(test for test, results in states.items() if results == {"skipped"})
    passed = len(states) - len(failed) - len(unrun)
    if reference is None:
        raise ValueError("No baseline")
    result = {
        "revision": revision,
        "python": platform.python_version(),
        "system": platform.system(),
        "method": "Union executed line numbers by source. Unique JUnit class and name. Any failure prevails. A skip counts as unrun only without another execution.",
        "jobs": checks,
        "cases": len(states),
        "passed": passed,
        "failed": failed,
        "unrun": unrun,
        "coverage": summarize(reference, union),
    }
    return {**result, "id": fingerprint(result)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--jobs", nargs="+", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--require-all", action="store_true")
    options = parser.parse_args()
    result = evidence(options.folder, options.jobs, options.revision)
    write_json(options.output, result)
    print({key: result[key] for key in ("cases", "passed", "failed", "unrun", "coverage")})
    if result["failed"] or (options.require_all and result["unrun"]):
        raise SystemExit(1)

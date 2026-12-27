"""Check how supplementary test jobs are combined into release evidence."""

import pytest

from geomind.io import write_json
from scripts.test_evidence import evidence, lines, suite

REVISION = "7" * 40


def job(folder, name, states, lines):
    rows = "".join(
        f'<testcase classname="local" name="test_{i}">'
        + (f"<{value}/>" if value else "")
        + "</testcase>"
        for i, value in enumerate(states)
    )
    (folder / (name + ".xml")).write_text(f'<testsuite time="3.07">{rows}</testsuite>')
    write_json(
        folder / (name + ".json"),
        {
            "files": {
                prefix + "/example.py": {
                    "executed_lines": list(lines),
                    "missing_lines": sorted({1, 2, 3, 4} - set(lines)),
                    "summary": {"num_statements": 4},
                }
                for prefix in ("backend", "geomind")
            }
        },
    )


def test_coverage_union_and_supplementary_cases(tmp_path):
    job(tmp_path, "core", ["", "skipped", "skipped"], [1, 2])
    job(tmp_path, "extra", ["", "", "skipped"], [2, 3])
    r = evidence(tmp_path, ["core", "extra"], REVISION)
    assert r["cases"] == 3 and r["passed"] == 2
    assert r["unrun"] == ["local::test_2"] and not r["failed"]
    assert r["coverage"]["combined"] == {"statements": 8, "covered": 6, "line_percent": 75}
    assert r["jobs"]["extra"]["supplementary_cases"] == ["local::test_1"]
    job(tmp_path, "failed", ["error", "failure", ""], [4])
    r = evidence(tmp_path, ["failed", "core", "extra"], REVISION)
    assert r["passed"] == 1 and r["failed"] == ["local::test_0", "local::test_1"]
    assert r["coverage"]["combined"]["line_percent"] == 100


def test_evidence_rejects_mismatched_sources(tmp_path):
    job(tmp_path, "a", [""], [1])
    job(tmp_path, "b", [""], [1])
    write_json(
        tmp_path / "b.json",
        {
            "files": {
                "geomind/extra.py": {
                    "executed_lines": [1],
                    "missing_lines": [],
                    "summary": {"num_statements": 1},
                }
            }
        },
    )
    with pytest.raises(ValueError, match="different statements"):
        evidence(tmp_path, ["a", "b"], REVISION)
    with pytest.raises(ValueError, match="unique"):
        evidence(tmp_path, ["a", "a"], REVISION)
    with pytest.raises(ValueError, match="Invalid job"):
        evidence(tmp_path, ["../a"], REVISION)
    write_json(
        tmp_path / "b.json",
        {
            "files": {
                "backend/file.py": {
                    "executed_lines": [1],
                    "missing_lines": [1],
                    "summary": {"num_statements": 1},
                }
            }
        },
    )
    with pytest.raises(ValueError, match="Inconsistent"):
        lines(tmp_path / "b.json")
    rows = '<testcase name="x" classname="example" />' * 2
    (tmp_path / "b.xml").write_text('<testsuite time="0.5">' + rows + "</testsuite>")
    with pytest.raises(ValueError, match="Duplicate"):
        suite(tmp_path / "b.xml")

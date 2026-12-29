from pathlib import Path
from zipfile import ZipFile

import pytest

from scripts.ci_report import check
from scripts.ci_study import MAX_SIZE, check_members


def test_junit_cannot_silently_lose_cases(tmp_path):
    report = tmp_path / "browser.xml"
    case = '<testcase classname="tests" name="first">{}</testcase>'

    def write(status):
        report.write_text(
            '<testsuite time="1.0">' + case.format(status) + "</testsuite>", encoding="utf8"
        )

    write("")
    assert "1 passed" in check(report, 1)
    with pytest.raises(ValueError, match="Incomplete"):
        check(report, 2)
    for outcome in ("skipped", "failure", "error"):
        write(f"<{outcome}/>")
        with pytest.raises(ValueError, match="Incomplete"):
            check(report, 1)


def test_reject_unknown_or_oversized_archive_members(tmp_path: Path):
    path = tmp_path / "study.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr("source", b"data")
    with ZipFile(path) as archive:
        check_members(archive, {"source"})
        with pytest.raises(ValueError, match="Unexpected"):
            check_members(archive, {"other"})
        archive.infolist()[0].file_size = MAX_SIZE + 1
        with pytest.raises(ValueError, match="oversized"):
            check_members(archive, {"source"})

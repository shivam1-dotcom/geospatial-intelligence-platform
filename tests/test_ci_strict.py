"""Use a standalone pytest process so the outer verification remains complete."""

import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("case", "selection", "reason"),
    [
        ("def test_example(): pass", [], ""),
        ("def test_example(): pytest.skip('dependency missing')", [], "skipped test_case.py"),
        ("pytest.skip('missing', allow_module_level=True)", [], "skipped module test_case.py"),
        ("def test_example(): pass", ["-k", "control"], "deselected test_case.py"),
    ],
)
def test_strict_mode_reports_omissions(tmp_path, case, selection, reason):
    (tmp_path / "test_control.py").write_text("def test_control(): pass\n", encoding="utf8")
    (tmp_path / "test_case.py").write_text("import pytest\n" + case + "\n", encoding="utf8")
    env = dict(
        os.environ,
        PYTHONPATH=str(Path(__file__).resolve().parents[1]),
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
        PYTEST_ADDOPTS="",
    )
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "scripts.ci_strict", "-q", *selection],
        cwd=tmp_path,
        env=env,
        text=True,
        capture_output=True,
        timeout=45,
    )
    assert run.returncode == (1 if reason else 0), run.stdout + run.stderr
    if reason:
        assert "Incomplete verification" in run.stdout and reason in run.stdout

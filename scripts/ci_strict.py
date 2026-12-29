"""Opt-in pytest plugin. A verification run must exercise every collected case."""

from __future__ import annotations

import pytest


class Completeness:
    def __init__(self):
        self.missing: set[str] = set()

    def pytest_collectreport(self, report):
        if report.skipped:
            self.missing.add("skipped module " + report.nodeid)

    def pytest_runtest_logreport(self, report):
        if report.skipped:
            self.missing.add("skipped " + report.nodeid)

    def pytest_deselected(self, items):
        self.missing.update("deselected " + item.nodeid for item in items)

    def pytest_sessionfinish(self, session, exitstatus):
        if self.missing and exitstatus == pytest.ExitCode.OK:
            session.exitstatus = pytest.ExitCode.TESTS_FAILED

    def pytest_terminal_summary(self, terminalreporter):
        if self.missing:
            terminalreporter.write_sep("=", "Incomplete verification", red=True)
            for detail in sorted(self.missing):
                terminalreporter.write_line(detail)


def pytest_configure(config):
    config.pluginmanager.register(Completeness(), "geomind-completeness")

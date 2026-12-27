# Verification

Preflight only. Record executed checks, counts, skips and dependencies with each release.

Phase 1 ran `pytest -q` (3 passed), `ruff check .` and `mypy geomind` with Python 3.13.4 on Windows. A permissions issue in the host's existing pytest temp directory was isolated using a fresh project-specific base temp.

Phase 5 checked the API, a separate live PostgreSQL 17.12 + PostGIS 3.7 integration test, Next production compilation and two Playwright cases on Chrome. The one-hour zone query on the warehouse with both datasets used pickups_202401_ts_zone_id_idx. EXPLAIN ANALYZE recorded 3.328 ms execution for eight input rows, excluding 8.876 ms planning.

Phase 10 exercised common random numbers, vehicle accounting, inventory delays, issue-time leakage boundaries, solver feasibility and role checks. The report suite compares HTTP and CLI content after regeneration, verifies ID rejection, validates selection sums and checks that historical windows omit forecasts. Four browser tests on the production export passed before adding the report download case.

The expanded five-test Playwright suite passed on installed Chrome with the production build, including mobile, model selection, simulating 850 cars, invalid constraints and download of both HTML and JSON for a 20% fleet reduction. The first run of the expanded suite matched the framework route announcer too. The corrected test targets the application sidebar and checks the infeasibility message explicitly.

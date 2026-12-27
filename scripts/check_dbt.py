"""Publish only non-sensitive outcomes of two database transformations."""

import argparse
import os
from collections import Counter
from pathlib import Path

from geomind.io import checksum, read_json, write_json


def audit(path: Path) -> dict:
    raw = read_json(path)
    by_id = {record["unique_id"]: record for record in raw["results"]}
    kinds = Counter(k.split(".")[0] for k in by_id)
    if (
        kinds["model"] != 4
        or kinds["test"] < 16
        or len(by_id) != len(raw["results"])
        or any(row["status"] not in ("pass", "success") for row in by_id.values())
    ):
        raise ValueError("Expect four successful models and at least sixteen passing data tests")
    stage = by_id["model.geomind.zone_days"]["adapter_response"]
    return dict(
        dbt=raw["metadata"]["dbt_version"],
        finished=raw["metadata"]["generated_at"],
        elapsed_s=raw["elapsed_time"],
        models=kinds["model"],
        checks=kinds["test"],
        operation=stage["code"],
        zone_days_changed=stage["rows_affected"],
        passed=sorted(k for k in by_id if k.startswith("test.")),
    )


def verify(first: Path, second: Path) -> dict:
    import psycopg
    from psycopg.rows import dict_row

    before, after = audit(first), audit(second)
    if (
        after["finished"] <= before["finished"]
        or after["operation"] != "INSERT"
        or after["zone_days_changed"] != 0
        or after["passed"] != before["passed"]
    ):
        raise ValueError("The second build must be a subsequent, unchanged incremental run")
    with psycopg.connect(
        user=os.getenv("DBT_USER", "geomind_transform"),
        password=os.environ["DBT_ENV_SECRET_PG_PASSWORD"],
        row_factory=dict_row,
        options="-c default_transaction_read_only=on",
    ) as db:
        role = db.execute("""
          SELECT has_table_privilege(current_user,'geo.fact_trips','SELECT') AS raw_select,
            has_table_privilege(current_user,'geo.analytics_days','UPDATE') AS source_update,
            has_schema_privilege(current_user,'geo','CREATE') AS source_create,
            has_schema_privilege(current_user,'geomind_mart','CREATE') AS mart_create,
            current_setting('server_version') AS postgres, postgis_lib_version() AS postgis
        """).fetchone()
        if (
            not role
            or any(role[k] for k in ("raw_select", "source_update", "source_create"))
            or not role["mart_create"]
        ):
            raise ValueError("Use a separate builder restricted to the reporting schema")
        rows = db.execute("""
            SELECT dataset_id, count(*) AS days, sum(zones)::bigint AS zone_days,
               sum(recorded)::bigint AS pickups,sum(covered_bins)::bigint AS covered_bins,
               sum(expected_bins)::bigint AS expected_bins,
               count(*) filter (where complete_pickups is null) AS incomplete_days,
               min(expected_bins / zones)::int AS shortest_day_bins,
               max(expected_bins / zones)::int AS longest_day_bins
            FROM geomind_mart.area_days WHERE level_name='study'
            GROUP BY dataset_id ORDER BY dataset_id
        """).fetchall()
    snapshot = read_json(Path("data/sample/nyc/snapshot.json"))
    match = next((r for r in rows if r["dataset_id"] == snapshot["dataset"]), None)
    if (
        not match
        or match["pickups"] != snapshot["total"]
        or match["covered_bins"]
        != (snapshot["bins"] * len(snapshot["zone_ids"]) - snapshot["missing_cells"])
    ):
        raise RuntimeError("Published totals disagree with the mart")
    root = Path("pipelines/dbt")
    project = {
        p.relative_to(root).as_posix(): checksum(p)
        for p in sorted(root.rglob("*"))
        if p.suffix in (".sql", ".yml", ".lock")
        and p.name != ".user.yml"
        and not {"target", "logs", "dbt_packages", ".venv"}.intersection(p.parts)
    }
    return dict(
        initial=before,
        repeat=after,
        warehouse=role,
        datasets=rows,
        project=project,
        code=checksum(Path(__file__)),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--first", type=Path, default=Path("runs/dbt-first.json"))
    p.add_argument("--second", type=Path, default=Path("runs/dbt/run_results.json"))
    p.add_argument("--output", type=Path, default=Path("runs/dbt-results.json"))
    args = p.parse_args()
    report = verify(args.first, args.second)
    write_json(args.output, report)
    print(report["datasets"])

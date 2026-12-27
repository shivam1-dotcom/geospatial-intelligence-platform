"""Read the applied PostgreSQL schema without inspecting data, credentials or ownership."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATABASE = ROOT / "database"
CATALOG = DATABASE / "catalog.json"
SCHEMA = DATABASE / "SCHEMA.md"
KINDS = {"r": "table", "p": "partitioned table", "m": "materialized view", "v": "view"}

# A foreign key on a partitioned parent can have additional internal constraints for
# child partitions. Use root constraints and omit the monthly child tables.
COLUMNS = """
SELECT c.relname,c.relkind,a.attname,format_type(a.atttypid,a.atttypmod),a.attnotnull
FROM pg_class c
JOIN pg_namespace n ON c.relnamespace=n.oid
JOIN pg_attribute a ON a.attrelid=c.oid
WHERE n.nspname='geo' AND c.relkind IN ('r','p','m','v')
AND NOT c.relispartition AND a.attnum>0 AND NOT a.attisdropped
ORDER BY c.oid,a.attnum
"""
KEYS = """
SELECT c.relname,k.contype,
  ARRAY(SELECT attname FROM unnest(k.conkey) WITH ORDINALITY AS f(num,pos)
        JOIN pg_attribute a ON a.attrelid=c.oid AND a.attnum=f.num ORDER BY f.pos),
  p.relname,
  ARRAY(SELECT attname FROM unnest(k.confkey) WITH ORDINALITY AS f(num,pos)
        JOIN pg_attribute a ON a.attrelid=p.oid AND a.attnum=f.num ORDER BY f.pos)
FROM pg_constraint k JOIN pg_class c ON k.conrelid=c.oid
JOIN pg_namespace n ON c.relnamespace=n.oid
LEFT JOIN pg_class p ON p.oid=k.confrelid
WHERE n.nspname='geo' AND NOT c.relispartition AND k.contype IN ('f','p') AND k.conparentid=0
"""


def migrations() -> dict[str, str]:
    return {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted((DATABASE / "migrations").glob("*.sql"))
    }


def extract() -> dict[str, Any]:
    from geomind.lake.warehouse import connect

    tables: dict[str, Any] = {}
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        db.execute("SET LOCAL search_path TO pg_catalog, public")
        ledger = dict(db.execute("SELECT version,digest FROM public.geomind_migrations"))
        if ledger != migrations():
            raise ValueError("Migration ledger differs from this checkout")
        for table, kind, name, dtype, required in db.execute(COLUMNS):
            entry = tables.setdefault(
                table, {"kind": KINDS[kind], "columns": [], "pk": [], "fk": []}
            )
            entry["columns"].append({"name": name, "type": dtype, "required": required})
        for table, kind, fields, parent, targets in db.execute(KEYS):
            if kind == "p":
                tables[table]["pk"] = fields
            else:
                tables[table]["fk"].append({"fields": fields, "parent": parent, "targets": targets})
    for table in tables.values():
        table["fk"].sort(key=lambda k: (k["parent"], k["fields"]))
    return {"schema": "geo", "migrations": ledger, "relations": tables}


# Each real FK appears once, in its child's section. A repeated parent is a
# cross-reference, not a second copy of that entity.
SECTIONS = {
    "Geography and calendar": {
        "dim_city": "One supported city and its local clock and metric CRS.",
        "dim_date": "One civil date. ISO Monday is 1. Holidays are nullable.",
        "dim_time": "One local quarter-hour label. Reuse is valid across dates.",
        "dim_zone": "One polygonal taxi zone with square kilometres and an interior label point.",
        "city_boundaries": "One multi-part city footprint.",
        "census_tracts": "One tract and geography vintage. Preserve leading GEOID zeroes.",
        "fact_population": "Tract estimates by vintage. Median income is in source-year USD.",
        "h3_cells": "One H3 index at the stated resolution.",
        "building_footprints": "One source building geometry.",
        "satellite_imagery_metadata": "One scene footprint. Asset resolution is in metres and cloud cover is a percentage.",
    },
    "Trip observations": {
        "dataset": "One full warehouse publication. Its manifest identifies the input versions.",
        "dim_transport_mode": "One service code. 1 is Yellow, 2 is Green and 3 is high-volume FHV.",
        "fact_trips": "One accepted source row, partitioned on UTC pickup. Optional bulk load.",
    },
    "Zone time series": {
        "fact_zone_demand": "One dataset, zone and elapsed quarter. Null pickups mean unavailable.",
        "fact_zone_arrivals": "One matching demand cell with known-zone trip completions.",
    },
    "Trip pairs": {
        "origin_destination_matrix": "All valid destinations over the profile, with mean kilometres and minutes.",
    },
    "Compact publication": {
        "snapshot": "One compact release with its manifest SHA-256.",
        "snapshot_days": "One local day by dataset and zone. Coverage is in elapsed quarters.",
    },
    "Model registry and forecasts": {
        "dim_model_version": "One versioned model, training cutoff and artifact digest.",
        "fact_demand_forecast": "Pickup count and interval for one issue, zone, model and horizon in minutes.",
    },
    "Other predictions": {
        "fact_model_predictions": "A task-specific prediction with optional later truth.",
    },
    "Allocation": {
        "fact_simulation_results": "One simulated scenario with assumptions and outputs in JSON.",
        "fact_vehicle_allocation": "One non-empty simulated move by strategy and ordered zone pair.",
    },
    "Network and sensors": {
        "road_network": "One network vintage and source.",
        "road_network_nodes": "An intersection within a particular network.",
        "dim_road_segment": "One directed edge. Metres measure the path along the edge.",
        "fact_traffic": "One source record per edge and instant. Speed is km/h and volume is a count.",
        "dim_weather_condition": "One weather code and readable label.",
        "fact_weather": "A product at a place and valid instant indexed by when it became available. Units are degrees Celsius, mm of rain, percent humidity, cm of snow and km/h of wind.",
    },
    "Places and suitability": {
        "dim_location": "An observed point in a city, optionally assigned to a taxi zone.",
        "dim_poi_category": "A distinct category label.",
        "fact_points_of_interest": "One dated association of a point and category.",
    },
    "Access and ranking": {
        "fact_accessibility": "Travel minutes by point, category, transport mode and vintage.",
        "fact_location_scores": "One scenario score from 0 to 1 and the weights used.",
    },
    "Derived relations": {
        "daily_zone": "Materialized per dataset, zone and local day. A unique index enforces this grain.",
        "analytics_days": "Reader view. Full daily rows take precedence over the same compact dataset ID.",
        "analytics_zones": "Reader view. Location, borough, name, boundary and anchor for NYC zones.",
        "taxi_zones": "All NYC columns from the zone dimension.",
        "road_network_edges": "Directed segments exposed as edges.",
    },
}


def names(keys: Iterable[str]) -> str:
    return ", ".join(keys)


def diagram(relations: dict[str, Any], children: Iterable[str]) -> list[str]:
    edges = []
    for child in children:
        spec = relations[child]
        required = {c["name"] for c in spec["columns"] if c["required"]}
        for key in spec["fk"]:
            fields = set(key["fields"])
            parent = key["parent"]
            targets = key["targets"]
            source_names = {c["name"] for c in spec["columns"]}
            if (
                not fields <= source_names
                or targets != relations[parent]["pk"]
                or len(fields) != len(targets)
            ):
                raise ValueError(f"Check the relationship from {child} to {parent}")
            left = "||" if fields <= required else "|o"
            line = "--" if fields <= set(spec["pk"]) else ".."
            right = "o|" if set(spec["pk"]) and set(spec["pk"]) <= fields else "o{"
            edges.append(f'  {parent} {left}{line}{right} {child} : "{names(key["fields"])}"')
    if not edges:
        return []
    return ["```mermaid", "erDiagram", *edges, "```", ""]


def render(doc: dict[str, Any]) -> str:
    if doc["migrations"] != migrations():
        raise ValueError("Migrations changed. Refresh the catalog on a migrated database.")
    rel = doc["relations"]
    assigned = [t for tables in SECTIONS.values() for t in tables]
    if sorted(assigned) != sorted(rel):
        raise ValueError("Document every schema object in exactly one domain")
    n_links = sum(len(t["fk"]) for t in rel.values())
    output = [
        "# Physical data model",
        "",
        f"The `geo` schema contains **{len(rel)} relations** and **{n_links} foreign keys** at the parent level. Monthly and default partitions inherit the layout of their parents. The diagrams show declared constraints. Application joins and views do not imply additional keys.",
        "",
        "Generated from the [database catalog](catalog.json) by [the schema exporter](../scripts/catalog.py). See the [data dictionary](../DATA_DICTIONARY.md) for data actually shipped, source timing and caveats. The [migration files](migrations) define indexes, defaults and checks.",
        "",
        "Solid lines carry the parent key into the child's primary key. Dotted lines mark other references. The circle denotes zero, a bar denotes one and a fork denotes many. A filled dot under **Required** comes from PostgreSQL column metadata. Views often carry no nullability declaration.",
        "",
        *[f"- [{s}](#{s.lower().replace(' ', '-')})" for s in SECTIONS],
        "",
    ]
    for section, tables in SECTIONS.items():
        output.extend([f"## {section}", "", *diagram(rel, tables)])
        for table, note in tables.items():
            spec = rel[table]
            output.extend([f"### `{table}`", "", f"**{spec['kind'].capitalize()}** · {note}", ""])
            if spec["pk"]:
                output.extend([f"Primary key `{names(spec['pk'])}`", ""])
            for key in spec["fk"]:
                parent = key["parent"]
                output.append(
                    f"- `{names(key['fields'])}` → [`{parent}`](#{parent}) (`{names(key['targets'])}`)"
                )
            if spec["fk"]:
                output.append("")
            output.extend(["| Column | PostgreSQL type | Required |", "|---|---|:---:|"])
            for c in spec["columns"]:
                output.append(f"| `{c['name']}` | `{c['type']}` | {'●' if c['required'] else ''} |")
            output.append("")
    return "\n".join(output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--refresh",
        action="store_true",
        help="Regenerate both files from a migrated PostGIS instance",
    )
    action.add_argument(
        "--verify-live",
        action="store_true",
        help="Compare live metadata to the published inventory",
    )
    args = parser.parse_args()
    if args.refresh:
        doc = extract()
        report = render(doc)
        CATALOG.write_text(
            json.dumps(doc, sort_keys=True, indent=2) + "\n", encoding="utf8", newline="\n"
        )
        SCHEMA.write_text(report, encoding="utf8", newline="\n")
    else:
        doc = json.loads(CATALOG.read_text(encoding="utf8"))
        if args.verify_live and doc != extract():
            raise SystemExit("Live database differs from the published catalog")
        if render(doc) != SCHEMA.read_text(encoding="utf8"):
            raise SystemExit("Regenerate the physical data model")
    print("Verified", len(doc["relations"]), "warehouse relations")


if __name__ == "__main__":
    main()

"""Run after 'geomind data process --profile full' from the project root."""

from pathlib import Path

from geomind.config import Settings
from geomind.io import read_json, write_json


def render() -> str:
    cfg = Settings(profile="full")
    report = read_json(cfg.gold / "manifest.json")
    rows = report["partitions"]
    out = Path("reports")
    out.mkdir(exist_ok=True)
    write_json(out / "panel-full.json", report)
    total = sum(p["raw"] for p in rows)
    lines = [
        "# Yellow Taxi quality report",
        "",
        f"Dataset `{report['dataset']}` covers January–June 2024. Source [receipts](reports/tlc-receipts.json) and [partition checksums](reports/panel-full.json) accompany this report.",
        "",
        f"Of {total:,} source rows, **{report['pickups']:,}** have a mapped, in-period pickup time and location. The quarantine contains {total - report['pickups']:,} rows. One reason per rejected row is assigned in priority order.",
        "",
        "| Month | Raw | Kept | Outside month | Unmapped origin | Other rejected | Duplicate candidates | Unusable end time | Unmapped destination | Invalid distance | Negative fares |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in rows:
        reasons = row["rejected"]
        outside = reasons.get("outside_partition", 0)
        unmapped = reasons.get("unmapped_pickup", 0)
        counts = [
            row["raw"],
            row["accepted"],
            outside,
            unmapped,
            sum(reasons.values()) - outside - unmapped,
            row["possible_duplicate_excess"],
            row["unusable_end"],
            row["unmapped_destination"],
            row["invalid_distance"],
            row["negative_fare"],
        ]
        lines.append("| " + row["month"] + " | " + " | ".join(f"{n:,}" for n in counts) + " |")
    lines += [
        "",
        "## Interpretation",
        "",
        f"The complete grid has {report['bins']:,} UTC quarter-hours × {len(report['zone_ids'])} TLC zones. Of {report['cells']:,} cells, {report['zero_cells']:,} were observed zeros and {report['missing_cells']:,} were marked missing. Each covered interval requires at least one mapped citywide pickup. This test cannot establish complete vendor reporting.",
        "",
        "- Read wall time in America/New_York. The spring gap is absent in UTC. Quarantine nonexistent and unresolved fall-back pickups. Mask both repeated hours for a vintage with naive clocks.",
        "- Detect candidate duplicates by hashing all source fields. Retain them because TLC supplies no unique trip ID. row_id is a zero-based physical row in the specific monthly input.",
        "- Keep mapped pickups with unusable trip end, destination, fare or distance. Null invalid fields independently. Duration must be positive and at most 24 hours. Convert 0–150 reported miles to km and flag other values. The upper threshold is a study rule. Retain negative fares, which may include corrections.",
        "- Arrival counts miss trips originating outside mapped zones and those beginning before the dataset. Zero arrivals are conditional on pickup coverage. End-time and destination flags can overlap.",
        "- The training flow graph only includes trips with a valid mapped destination and end time before validation. Full-period statistics are retrospective.",
        "",
        "Reproduce with `geomind data process --profile full` then `python scripts/quality_report.py`. Inspect rejection records under `data/quarantine/yellow`.",
    ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    Path("DATA_QUALITY_REPORT.md").write_text(render(), encoding="utf-8")

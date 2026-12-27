"""Reproduce the recorded fleet case and assemble the portable review without a web server."""

import argparse
import io
import json
from hashlib import sha256
from html import escape
from pathlib import Path
from typing import Any
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from backend.reports import Analysis, build, render
from backend.snapshot import Snapshot
from geomind.io import staged

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "docs" / "demo"
PAPERS = ROOT / "docs" / "reports"
LABELS = {
    "stay": "Stay put",
    "uniform": "Uniform target",
    "historical": "Zone-time mean",
    "forecast": "Point forecast",
    "robust": "Risk adjusted",
}


def verified_inputs() -> tuple[dict[str, Any], dict[str, Any]]:
    """Reject a stale browser export, incompatible recording or partial set of policies."""
    tour = json.loads((DEMO / "tour.json").read_bytes())
    report = json.loads((DEMO / "GeoMind-Scenario.json").read_bytes())
    spec = Analysis.model_validate(report["request"])
    current = build(Snapshot(ROOT / "data/sample/nyc"), spec)
    if current != report:
        raise ValueError("The saved JSON no longer matches the replay. Review the study version.")
    if render(current).encode("utf-8") != (DEMO / "GeoMind-Scenario.html").read_bytes():
        raise ValueError("The recorded HTML differs from the replay.")
    fleet = report["citywide_fleet"]
    if (tour["report"], tour["scenario"], tour["issue"]) != (
        report["id"],
        fleet["id"],
        report["issue"],
    ):
        raise ValueError("Recording and report refer to different runs.")
    comparison = fleet["comparison"]
    ref = comparison["reference"]
    results = comparison["results"]
    if len(results) != len(LABELS) or {r["policy"] for r in results} != LABELS.keys():
        raise ValueError("The comparison requires exactly one result per policy.")
    if any(
        r["requests"] != ref["requests"] or r["vehicles"] != fleet["parameters"]["vehicles"]
        for r in results
    ):
        raise ValueError("All policies must share the same scenario.")
    # The video and its narrative describe this particular stress test.
    if (
        report["issue"] != "2024-06-01T18:00:00-04:00"
        or spec.horizon != 60
        or ref["policy"] != "robust"
        or fleet["parameters"]["vehicles"] * 5 != ref["vehicles"] * 4
    ):
        raise ValueError("A different replay needs its own recording, captions and narrative.")
    return tour, comparison


def review(tour: dict[str, Any], comparison: dict[str, Any]) -> str:
    ref = comparison["reference"]
    results = comparison["results"]
    selected = next(r for r in results if r["policy"] == ref["policy"])
    stay = next(r for r in results if r["policy"] == "stay")
    if any(r["served"] >= ref["served"] for r in results):
        raise ValueError("Revisit the interpretation of the reference comparison.")
    data = [
        dict(
            label=LABELS[p["policy"]],
            served=p["served"],
            cost=p["cost"],
            km=p["empty_km"],
            moved=p["moved"],
            vs=p["served"] - stay["served"],
        )
        for p in results
    ]
    transcript = "".join(
        f"<dt>{escape(ch['step'])}</dt><dd>{escape(ch['description'])}</dd>"
        for ch in tour["chapters"]
    )
    mark = (
        (ROOT / "frontend/public/mark.svg")
        .read_text(encoding="utf8")
        .replace("<svg ", '<svg aria-hidden="true" width="34" height="34" ')
    )
    rows = "".join(
        f'<tr><th scope="row">{p["label"]}</th><td>{p["served"]:,}</td><td>{p["km"]:,.1f}</td><td>${p["cost"]:,.2f}</td></tr>'
        for p in data
    )
    buttons = "".join(
        f'<button type="button" aria-pressed="{str(p["label"] == LABELS[ref["policy"]]).lower()}">{p["label"]}</button>'
        for p in data
    )
    values = {
        "mark": mark,
        "duration": f"{tour['seconds'] // 60:.0f}:{int(tour['seconds'] % 60):02}",
        "drop": f"{ref['served'] - selected['served']:,}",
        "cars": f"{selected['vehicles']:,}",
        "base": f"{ref['vehicles']:,}",
        "gap": f"{ref['vehicles'] - selected['vehicles']:,}",
        "before": f"{ref['served']:,}",
        "requests": f"{ref['requests']:,}",
        "id": tour["report"],
        "rows": rows,
        "buttons": buttons,
        "transcript": transcript,
        "series": json.dumps(data, allow_nan=False),
        "baseServed": str(ref["served"]),
    }
    html = Path(__file__).with_name("demo_template.html").read_text(encoding="utf8")
    for key, value in values.items():
        html = html.replace(f"@@{key}@@", value)
    if "@@" in html:
        raise ValueError("Unresolved page placeholder.")
    return html


def archive(page: str, port: int) -> bytes:
    """Use fixed ZIP metadata so identical inputs yield identical bytes on every host."""
    start = page.replace("../reports/", "./").replace("127.0.0.1:8000", f"127.0.0.1:{port}")
    files = {"GeoMind-Start.html": start.encode("utf-8")}
    for folder, name in [
        (DEMO, "Walkthrough.mp4"),
        (PAPERS, "Executive.pdf"),
        (PAPERS, "Technical.pdf"),
        (DEMO, "Scenario.html"),
        (DEMO, "Scenario.json"),
    ]:
        key = f"GeoMind-{name}"
        if key not in start:
            raise ValueError(f"Page lacks a link to {key}")
        files[key] = (folder / key).read_bytes()
    if files["GeoMind-Walkthrough.mp4"][4:8] != b"ftyp" or any(
        not val.startswith(b"%PDF-") for key, val in files.items() if key.endswith(".pdf")
    ):
        raise ValueError("Missing a video or paper. Use a full checkout.")
    stream = io.BytesIO()
    with ZipFile(stream, "w", compression=ZIP_STORED) as package:
        for name, content in files.items():
            item = ZipInfo(name)
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            package.writestr(item, content)
    with ZipFile(stream) as check:
        if check.testzip() is not None or any(
            check.read(name) != expected for name, expected in files.items()
        ):
            raise ValueError("Archive verification failed.")
    return stream.getvalue()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("runs/GeoMind-Demo.zip"))
    parser.add_argument(
        "--port", type=int, default=8000, help="Local dashboard port linked by the ZIP."
    )
    parser.add_argument(
        "--update-index",
        action="store_true",
        help="Regenerate the tracked review page after a deliberate update.",
    )
    args = parser.parse_args()
    if args.output.suffix.lower() != ".zip" or not 1 <= args.port <= 65535:
        parser.error("Choose a .zip destination and a port between 1 and 65535.")
    tour, comparison = verified_inputs()
    page = review(tour, comparison)
    data = archive(page, args.port)
    index = DEMO / "index.html"
    if args.update_index:
        with staged(index) as temp:
            temp.write_text(page, encoding="utf8", newline="\n")
    elif index.read_text(encoding="utf8") != page:
        raise ValueError(
            "The checked-in review differs. Inspect changes before using --update-index."
        )
    with staged(args.output) as temp:
        temp.write_bytes(data)
    print(f"{args.output} | report {tour['report']} | 6 files | SHA-256 {sha256(data).hexdigest()}")


if __name__ == "__main__":
    main()

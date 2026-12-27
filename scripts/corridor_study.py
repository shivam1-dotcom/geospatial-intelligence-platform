"""Route sensitivity on selected directional corridors. Run with python -m scripts.corridor_study."""

from pathlib import Path

from geomind.io import write_json
from geomind.transport.contracts import Directions
from geomind.transport.service import Streets

# Sensor endpoints, with an independent downtown case to exercise the no-match behaviour.
CASES = {
    "BQE north": ([-73.99911, 40.69153], [-73.94829, 40.71759]),
    "BQE south": ([-73.94829, 40.71773], [-73.99929, 40.69158]),
    "FDR north": ([-73.99590, 40.70908], [-73.97466, 40.73691]),
    "FDR south": ([-73.97477, 40.73697], [-73.99593, 40.70914]),
    "Van Wyck south": ([-73.83298, 40.72792], [-73.80181, 40.67445]),
    "Cross Island north": ([-73.72839, 40.71167], [-73.74885, 40.75855]),
    "Midtown": ([-73.98570, 40.74840], [-73.97720, 40.75270]),
}
TIMES = [3 * 96 + q for q in [13, 33, 69, 87]]


def run() -> dict:
    service = Streets(Path("data/sample/osm-nyc"))
    output = []
    for label, (a, b) in CASES.items():
        for t in TIMES:
            request = Directions.model_validate(
                {"start": a, "end": b, "traffic_interval": t, "algorithm": "bidirectional"}
            )
            result = service.execute(request)
            profile = result["traffic"]
            old = profile["unadjusted_choice"]
            route = result["routes"][0]
            new = route["traffic"]
            if (
                old["same_path_adjusted_seconds"] + 0.002 < route["seconds"]
                or route["seconds"] + 0.002 < old["same_path_base_seconds"]
            ):
                raise AssertionError("New optimum outside cost bounds")
            cross = service.execute(request.model_copy(update={"algorithm": "astar"}))
            if abs(cross["routes"][0]["seconds"] - route["seconds"]) > 0.002:
                raise AssertionError("Search disagreement")
            output.append(
                {
                    "case": label,
                    "request": request.model_dump(mode="json"),
                    "departure": profile["departure"],
                    "start_offset_m": result["start"]["offset_m"],
                    "end_offset_m": result["end"]["offset_m"],
                    "original": old,
                    "reoptimized": new,
                    "reduction_seconds": round(
                        old["same_path_adjusted_seconds"] - route["seconds"], 3
                    ),
                }
            )
    return {
        "study": "Fixed-path sensitivities to the last completed DOT quarter. All travel times are modeled costs.",
        "network": service.net.meta["id"],
        "crosswalk": service.crosswalk.id,
        "attribution": service.net.meta["attribution"],
        "license": service.net.meta["license"],
        "credit": service.crosswalk.replay.meta["credit"],
        "cases": output,
        "pairs": len(output),
        "algorithms": ["bidirectional", "astar"],
        "improved": sum(row["reduction_seconds"] > 0.002 for row in output),
        "original_with_observations": sum(row["original"]["matched_metres"] > 0 for row in output),
    }


if __name__ == "__main__":
    report = run()
    write_json(Path("reports/corridor-study.json"), report)
    print({k: v for k, v in report.items() if k != "cases"})

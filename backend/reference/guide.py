"""Human-readable operation names and reproducible inputs for the full NYC release."""

from collections.abc import Callable
from typing import Any

PREFIX = "/api/v1/"
# These are inputs to real handlers. No precomputed API responses or secrets belong here.
ISSUE = 14660
BASE = {"index": ISSUE, "horizon": 60}
SCENARIO = {**BASE, "policy": "robust", "vehicles": 1500, "seed": 42}
POINT = [-73.9855, 40.758]
END = [-73.9772, 40.7527]
CHAT = {
    "message": "How many pickups were there at JFK in June?",
    "index": ISSUE,
    "use_model": False,
}
BATCH = {"issues": [14588, 14589], "zone_ids": [132, 138]}

BODIES: dict[str, dict[str, Any]] = {
    "spatial/query": {
        "ring": [
            [-74.01, 40.72],
            [-73.97, 40.72],
            [-73.97, 40.76],
            [-74.01, 40.76],
            [-74.01, 40.72],
        ]
    },
    "fleet/allocate": SCENARIO,
    "simulation/run": SCENARIO,
    "simulation/compare": {**SCENARIO, "volume_multiplier": 1.15},
    "copilot/chat": CHAT,
    "copilot/report": CHAT,
    "forecast/batch": BATCH,
    "jobs": {"kind": "forecast", **BATCH},
    "reports/generate": {**BASE, "ids": [132, 230]},
    "routes/directions": {"start": POINT, "end": END},
    "routes/nearest": {"start": POINT, "category": "hospital"},
    "routes/isochrone": {"start": POINT, "minutes": 10},
    "routes/tour": {
        "stops": [{"id": "A", "point": END}],
        "vehicles": [{"id": "van", "start": POINT}],
    },
    "environment/study": {"layer": "heat", "year": 2023},
    "sites/screen": {"business": "restaurant", "minutes": 10},
    "sites/layer": {"business": "restaurant", "ids": [2327276555]},
    "sites/allocate": {"business": "restaurant", "p": 2},
    "simulation/facilities": {"business": "hospital", "p": 2, "minutes": 10},
}
PARAMS: dict[str, dict[str, Any]] = {
    "spatial/nearest": {"lon": POINT[0], "lat": POINT[1]},
    "mobility/statistics": BASE,
    "mobility/trend": {**BASE, "ids": [132, 230]},
    "forecast/uncertainty": BASE,
    "forecast/demand": BASE,
    "reports/zones.csv": BASE,
    "forecast/explain": {**BASE, "zone_id": 230},
    "forecast/online": {"index": ISSUE},
    "routes/labels": {"lon": POINT[0], "lat": POINT[1], "zoom": 14},
    "map/window": {"start": 0, "end": 96, "ids": [132, 138]},
    "map/places/{cell}": {"cell": "882a100d23fffff", "category": "hospital"},
    "replay/frame": {"index": ISSUE},
    "anomalies/recent": {"issue": ISSUE},
    "anomalies": {"layer": "june"},
    "anomalies/detail": {"layer": "june", "site": "230", "index": 72},
    "environment/series": {"layer": "air", "station": "340030010", "day": "2024-08-01"},
    "environment/episodes": {"sensor": "BK-10th-ave-76th-st-1umos0"},
    "traffic/snapshot": {"t": 120},
    "traffic/shock": {"t": 120, "link": 4329472},
    "satellite/layer/{name}": {"name": "change.png"},
    "satellite/inspect": {"lon": POINT[0], "lat": POINT[1]},
}

TITLES = {
    "health": "Check service readiness",
    "cities": "List supported cities",
    "context": "Read release dates and issue indices",
    "datasets": "Identify active data releases",
    "zones": "Inspect taxi zone attributes",
    "geometries": "Get taxi zone display polygons",
    "map/layers": "List map layers",
    "spatial/query": "Intersect a polygon with taxi zones",
    "spatial/nearest": "Find containing zones and nearby anchors",
    "mobility/statistics": "Inspect a historical pickup window",
    "mobility/trend": "Plot historical and forecast values",
    "experiments": "Review the demand experiments",
    "models": "Compare trained and baseline forecasts",
    "forecast/uncertainty": "Read empirical prediction intervals",
    "forecast/demand": "Forecast pickups by taxi zone",
    "mobility/flows": "Find frequent destinations",
    "mobility/hotspots": "Inspect local pickup clusters",
    "reports/zones.csv": "Download a zone comparison",
    "fleet/allocate": "Plan a constrained vehicle allocation",
    "simulation/compare": "Compare dispatch strategies",
    "simulation/run": "Replay an allocation scenario",
    "mobility/patterns": "Analyze origin and destination patterns",
    "mobility/od.csv": "Download the full movement matrix",
    "mobility/services": "Compare recorded TLC services",
    "mobility/services/manifest": "Inspect service coverage and source versions",
    "mobility/services.csv": "Download service counts",
    "datasets/registry": "Filter source evidence",
    "datasets/registry.json": "Download source evidence",
    "experiments/acceleration": "Compare CPU and GPU workloads",
    "experiments/acceleration/receipt": "Download acceleration measurements",
    "copilot/context": "Inspect available analytical tools",
    "copilot/chat": "Ask a question against the active study",
    "copilot/report": "Build a grounded analytical brief",
    "forecast/explain": "Explain a zone prediction",
    "models/registry": "Inspect model versions and deployment history",
    "models/monitoring": "Review matured forecast errors and drift",
    "forecast/online": "Score an issue with a registered model",
    "forecast/batch": "Score several held-out issues",
    "pipelines": "Check queue and storage configuration",
    "jobs": "List recent work",
    "jobs/{key}": "Get job status",
    "jobs/{key}/{action}": "Cancel or retry a job",
    "jobs/{key}/result": "Download a completed job",
    "reports/generate": "Generate a reproducible analysis",
    "routes/context": "Read network coverage and restrictions",
    "routes/directions": "Calculate a directed driving route",
    "routes/labels": "Find labels in the current viewport",
    "routes/nearest": "Route to nearby mapped facilities",
    "routes/isochrone": "Compute a reachable area",
    "routes/tour": "Optimize a multi-stop tour",
    "map/window": "Aggregate a custom time range",
    "map/places": "Explore mapped places by hexagon",
    "map/intensity": "Inspect smoothed place density",
    "map/places/{cell}": "List mapped features in a hexagon",
    "map/civic": "Compare public records and inventories",
    "map/civic/manifest": "Read the civic release manifest",
    "map/civic/scale-study": "Compare collision location resolutions",
    "replay/context": "Read event sources and availability assumptions",
    "replay/frame": "Reconstruct one event frame",
    "anomalies/recent": "Review recent pickup changes",
    "anomalies/context": "List anomaly detectors and study periods",
    "anomalies": "Filter the historical review queue",
    "anomalies/detail": "Examine a change at one site",
    "environment/context": "Check environmental studies and coverage",
    "environment/study": "Analyze an environmental layer",
    "environment/series": "Read a station time series",
    "environment/episodes": "Inspect recorded flood events",
    "environment/parks": "Get mapped park boundaries",
    "traffic/context": "Read monitored road links and coverage",
    "traffic/recorders": "Inspect traffic volume samples",
    "traffic/snapshot": "Compare measured and estimated link travel",
    "traffic/shock": "Simulate a link delay",
    "satellite/context": "Inspect image dates and layers",
    "satellite/layer/{name}": "Read a registered display image",
    "satellite/inspect": "Inspect a mapped image cell",
    "census/context": "Read population sources and geographies",
    "census/zones": "Get interpolated zone estimates",
    "census/tracts": "Read Census land tracts",
    "sites/context": "List candidate sites and business profiles",
    "sites/screen": "Rank candidate locations",
    "sites/layer": "Map access for selected candidates",
    "sites/allocate": "Optimize a set of locations",
    "simulation/facilities": "Simulate facility access changes",
}

GUIDE = {
    "cities": "Read the available city profile and its local time zone before selecting dates.",
    "datasets": "Inspect the active historical sources, file identifiers and missing cell count.",
    "map/layers": "Use the available layer names with the matching historical frames and geography.",
    "health": "The health check is public. Use context for the study version and coverage.",
    "context": "Use test_start for the first June issue. The start_utc timestamp and 15-minute bins define the absolute time axis. Use zone IDs from the active bundle.",
    "zones": "Zone IDs identify TLC polygons. Coordinates in this service use longitude followed by latitude in WGS84.",
    "geometries": "Simplified geographical features for rendering. Use the spatial query for full-resolution intersections.",
    "spatial/query": "Supply a single WGS84 ring as longitude, latitude pairs. The full release tests intersections against repaired source boundaries.",
    "spatial/nearest": "Distances are in metres to zone anchors. The closest anchor is not necessarily in the containing polygon.",
    "mobility/statistics": "Index is the absolute start of a 15-minute bin. The horizon is a forward window in minutes. Unavailable measurements and forecasts use null.",
    "mobility/trend": "Repeat the ids parameter for several zones. Use the same issue and horizon for comparisons.",
    "experiments": "Development settings and forecast scores for the study. Model selection used pre-test dates.",
    "models": "Read horizon-specific methods, evaluation and calibration summaries before choosing a forecast.",
    "forecast/demand": "Supply an issue index in the test period and 15, 30 or 60 minutes. The response aligns arrays to the study's zone order. Actual counts come from the completed historical period.",
    "forecast/uncertainty": "Lower and upper values are empirical zone-level bounds for the chosen horizon. Adding bounds does not produce a citywide prediction interval.",
    "mobility/hotspots": "Historical statistics are sensitive to neighborhood definitions. Review corrected probabilities alongside local effects.",
    "reports/zones.csv": "Export counts and predictions for the chosen time window and geography as a CSV file.",
    "fleet/allocate": "Use vehicles for the available fleet. The current inventory is optional and must sum to that fleet. Empty movement costs and shortages are modeled quantities.",
    "simulation/run": "Generate a seeded request stream from historical observations, then compare policies with matching random draws. Service outcomes are simulated.",
    "simulation/compare": "Change a stress parameter such as volume_multiplier. Movement and driver supply are scenario assumptions.",
    "reports/generate": "Specify an index. Including a fleet scenario requires operator access. Save the returned inputs and identifiers to reproduce the brief.",
    "jobs": "Read job IDs, state and attempts. A result becomes available after successful completion.",
    "jobs/{key}": "Use an ID returned by submitting or listing jobs. An expired lease may result in another attempt.",
    "jobs/{key}/result": "A completed result has a content digest. Keep its job ID and the original request to reproduce the analysis.",
}


def annotate(spec: dict, requires_operator: Callable[[str, str], bool]) -> None:
    for path, methods in spec["paths"].items():
        if not path.startswith(PREFIX):
            continue
        key = path.removeprefix(PREFIX)
        for method, op in methods.items():
            if method not in {"get", "post"}:
                continue
            name = TITLES.get(key)
            if name:
                op["summary"] = name
            if key in GUIDE:
                op.setdefault("description", GUIDE[key])
            if path == PREFIX + "health":
                role = "public"
            elif requires_operator(path, method.upper()):
                role = "operator"
            else:
                role = "viewer"
            op["x-minimum-role"] = role
            if method == "post" and key in BODIES:
                op["requestBody"]["content"]["application/json"]["example"] = BODIES[key]
                if key == "jobs":
                    op["summary"] = "Submit a background job"
            for param in op.get("parameters", []):
                if param["name"] in PARAMS.get(key, {}):
                    param["example"] = PARAMS[key][param["name"]]

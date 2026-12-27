"""Small, versioned method library. Text has no authority to drive tool execution."""

from dataclasses import dataclass

from geomind.copilot.contracts import Intent

DOCS = "https://github.com/shivam1-dotcom/geospatial-intelligence-platform/blob/main/"
ZONES = "https://data.cityofnewyork.us/Transportation/NYC-Taxi-Zones/d3c5-ddgc"


@dataclass(frozen=True)
class Passage:
    key: str
    topic: Intent
    title: str
    text: str
    keywords: str
    document: str
    zone_id: int | None = None


def guide(
    key: str, intent: Intent, title: str, text: str, keywords: str, source: str = "docs/COPILOT.md"
) -> Passage:
    return Passage(key, intent, title, text, keywords, DOCS + source)


LIBRARY = (
    guide(
        "overview",
        Intent.HELP,
        "What GeoMind can answer",
        "The console joins historical Yellow Taxi counts, archived demand predictions, simulated dispatch, street routes, location studies and satellite comparisons. A replay time is a historical issue.",
        "help overview capabilities coverage supported information data sources examples available tools datasets",
        "README.md",
    ),
    guide(
        "observations",
        Intent.STATS,
        "What counts as a pickup",
        "The origin is the taxi pickup zone. Each retained Yellow Taxi record adds one pickup to its local time interval. One trip can serve several people. Unserved requests are absent.",
        "how many trips rides cabs boardings journeys passengers busiest activity recorded count demand history highest volume total",
        "DATA_QUALITY_REPORT.md",
    ),
    guide(
        "calendar",
        Intent.STATS,
        "Local calendar and coverage",
        "Quarter-hour records are stored on a continuous time axis. Daily totals follow New York midnights. A spring clock change can shorten a day. Incomplete coverage prevents a complete total.",
        "time date day month daily trend count periods bins missing clock daylight saving observed",
    ),
    guide(
        "location",
        Intent.COMPARE,
        "Comparing locations",
        "Location comparisons hold the period constant. Counts depend on area size and activity. Differences cannot establish the reasons for a gap between locations.",
        "compare boroughs zones transport patterns contrast versus vs differences rides taxi trips traffic neighbourhood",
    ),
    guide(
        "weekend",
        Intent.COMPARE,
        "Day types and daily means",
        "Saturday and Sunday form the weekend. Each group total is divided by the number of included local dates in that group. Weekdays can include holidays.",
        "compare weekday weekends daily averages day type patterns",
    ),
    guide(
        "map",
        Intent.MAP,
        "Mapping reporting areas",
        "Full reporting polygons determine analytical membership. The display uses lighter boundaries. A coloured polygon represents an area aggregate with no precise within-zone event locations.",
        "map layer show shade heatmap color overlay count selected polygon zones pickup",
        "ARCHITECTURE.md",
    ),
    guide(
        "point",
        Intent.SPATIAL,
        "Containing taxi zone",
        "A polygon covers its boundary. Multiple zones can therefore contain a point on a shared edge. The service tests the original analytical geometry when available.",
        "where coordinates latitude longitude contains inside taxi zone point geospatial PostGIS ST Covers",
    ),
    guide(
        "distance",
        Intent.SPATIAL,
        "Nearby anchors",
        "Distances to taxi zone anchors follow the WGS84 ellipsoid. An anchor is an interior representative point. Nearby search measures straight-line proximity regardless of street connectivity.",
        "near around closest nearest within miles radius km metres geodesic spatial location postgis",
    ),
    guide(
        "forecast",
        Intent.FORECAST,
        "Forecast issue and lead time",
        "A pickup forecast estimates the count over a window starting at the chosen historical issue. Inputs include a reporting delay. Longer horizons combine more quarters.",
        "projection anticipated expected outlook foreseen predicted demand forecast future next hour lead time taxis pickups high rank",
        "MODEL_CARD.md",
    ),
    guide(
        "uncertainty",
        Intent.FORECAST,
        "Forecast intervals",
        "A separate historical calibration block sets residual widths within forecast bands. Coverage can vary by place and time. Adding zone bounds does not produce a calibrated total interval.",
        "uncertainty confidence calibration coverage quantile lower upper bounds prediction interval",
        "MODEL_CARD.md",
    ),
    guide(
        "contributions",
        Intent.EXPLAIN,
        "Local model contributions",
        "Signed terms on the log scale plus the model baseline reconstruct the predicted log mean. Exponentiating recovers the estimate. Shared information can distribute attribution across correlated inputs.",
        "explain shap why feature importance drivers XGBoost LightGBM poisson predicted spike surge reasons",
        "MODEL_CARD.md#local-forecast-explanations",
    ),
    guide(
        "route",
        Intent.ROUTE,
        "Time on the street graph",
        "Each route follows a directed road graph with simple turn restrictions. The time objective uses assigned speeds. The distance objective minimizes road length. Access to the snapped points is excluded.",
        "driving time how long road directions distance route journey minutes get from drive travel between fastest shortest",
        "docs/ROUTING.md",
    ),
    guide(
        "spatial",
        Intent.HOTSPOTS,
        "Getis-Ord Gi* neighbourhoods",
        "A hotspot test compares a zone and its neighbours to a spatial randomization. Local probabilities are adjusted for multiple tests. Area selections filter the resulting citywide scores.",
        "demand hot spots hotspots cold spots gi star clusters spatial statistic selected high activity",
        "ARCHITECTURE.md",
    ),
    guide(
        "fleet",
        Intent.FLEET,
        "Vehicle allocation",
        "The solver trades modeled shortage penalties against the cost of moving vehicles. Starts are apportioned using lagged arrivals unless explicitly supplied in the simulator. The inferred stock is hypothetical.",
        "allocate taxi fleet position rebalance deploy dispatch spread shift assign distribute vehicles cars drivers",
    ),
    guide(
        "increment",
        Intent.FLEET,
        "Additional vehicles",
        "For an increment the reference placement remains fixed. The next optimization considers only capacity still needed after the first placement. Its movement cost applies to the increment alone.",
        "additional extra more spare cars cabs batch base scenario frozen stock",
    ),
    guide(
        "sites",
        Intent.SITE,
        "Location suitability",
        "The shortlist compares eligible road junctions using an explicit profile and priority weights. Rank sensitivity measures dependence on those choices. No lease, available parcel or business outcome is verified.",
        "candidate site start useful best suitable locations restaurant cafe coffee shop warehouse hub charging retail hospital pharmacy TOPSIS AHP",
        "docs/SITES.md",
    ),
    guide(
        "access",
        Intent.ACCESS,
        "Access to existing facilities",
        "People are allocated across tract land and attached to nearby road junctions. Only connected locations enter the drive-time analysis. A mapped hospital does not establish clinical capacity.",
        "accessibility coverage reach need gaps drive no insufficient hospitals pharmacy underserved minutes catchment service poorly served",
        "docs/SITES.md",
    ),
    guide(
        "people",
        Intent.POPULATION,
        "Population estimates",
        "American Community Survey estimates span several years. Boroughs aggregate tracts. Zone estimates allocate tract counts using land overlap and a uniform-density assumption.",
        "population residents inhabitants people live census demographics margin of error tract survey ACS",
        "DATA_QUALITY_REPORT.md",
    ),
    guide(
        "cover",
        Intent.IMAGERY,
        "Paired land-cover estimates",
        "Land-cover areas use the intersection of valid labels at both dates in the selected classifier and annual reference. Shared satellite inputs limit independent validation.",
        "vegetation changes land cover urban growth built satellite imagery forest year evidence segformer maps",
        "docs/IMAGERY.md#what-changed-inside-the-taxi-zones",
    ),
    guide(
        "ndvi",
        Intent.IMAGERY,
        "Spectral greenness",
        "NDVI compares near-infrared and red reflectance. Its mean over matched pixels can move differently from the area classified as vegetation. Surface conditions can change without a change of class.",
        "ndvi greenness green vegetation index spectral green cover greenery compare change",
        "docs/IMAGERY.md",
    ),
    guide(
        "reviews",
        Intent.REVIEWS,
        "Anomaly review",
        "These detectors evaluate closed intervals. A forecast would not know the observed count in its target window. A flagged quarter requires investigation and can be part of a longer episode.",
        "anomalies anomaly unusual spike drop dip flags signal outliers detector increase decrease",
        "docs/ANOMALIES.md",
    ),
    guide(
        "brief",
        Intent.REPORT,
        "Neighbourhood mobility brief",
        "A brief reconciles recorded totals, daily patterns, local calendar groups and geography. The downloadable evidence identifies the period, query, scope and data version.",
        "selected area report generate summary neighborhood neighbourhood selected briefing analysis export",
    ),
    guide(
        "sql",
        Intent.HELP,
        "Read-only analytics",
        "The compiler selects a fixed operation. The analytical engine checks the statement against the validated request and binds values separately. Generated text has no executable SQL path.",
        "database data sql read only safety privacy postgis protected engine credentials",
        "docs/COPILOT.md#analytical-execution-boundary",
    ),
)


def corpus(zones: list[dict]) -> tuple[Passage, ...]:
    records = tuple(
        Passage(
            key="tlc-" + str(r["zone_id"]),
            topic=Intent.SPATIAL,
            title=r["name"],
            text=f"TLC zone {r['zone_id']} · {r['borough']} · {r['name']}.",
            keywords=r["name"] + " " + r["borough"],
            document=ZONES,
            zone_id=r["zone_id"],
        )
        for r in zones
    )
    return LIBRARY + records

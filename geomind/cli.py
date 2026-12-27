"""Command-line workflows. Load analytical libraries only when needed."""

import json
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any

import psutil
import typer

from geomind.config import Settings
from geomind.lifecycle.cli import app as lifecycle_app
from geomind.streaming.cli import app as streaming_app

app = typer.Typer(
    no_args_is_help=True,
    help="GeoMind AI · New York mobility and spatial analytics",
    pretty_exceptions_show_locals=False,
)


def emit(data: Any) -> None:
    typer.echo(json.dumps(data, indent=2, default=str, allow_nan=False))


def runtime() -> dict[str, Any]:
    gpu = None
    if gpu_tool := shutil.which("nvidia-smi"):
        try:
            gpu = subprocess.check_output(
                [
                    gpu_tool,
                    "--query-gpu=name,memory.total,memory.free,driver_version",
                    "--format=csv",
                ],
                timeout=5,
                text=True,
            ).strip()
        except (OSError, subprocess.SubprocessError):
            gpu = "Driver query unavailable"
    return {
        "python": platform.python_version(),
        "system": platform.system(),
        "machine": platform.machine(),
        "cpu": platform.processor(),
        "logical_cores": psutil.cpu_count(),
        "ram_bytes": psutil.virtual_memory().total,
        "disk_free_bytes": shutil.disk_usage(Path.cwd()).free,
        "nvidia": gpu,
        "tools": {tool: bool(shutil.which(tool)) for tool in ("git", "node", "docker", "psql")},
    }


@app.command()
def doctor() -> None:
    """Check local capabilities without installing or changing system software."""
    cfg = Settings()
    emit({**runtime(), "profile": cfg.profile, "months": cfg.study.months, "home": cfg.home})


@app.command()
def init() -> None:
    """Validate settings and initialize local data directories."""
    cfg = Settings()
    cfg.init()
    emit({"home": cfg.home, "profile": cfg.profile, "study": cfg.study.model_dump()})


data_app = typer.Typer(help="Acquire, validate and process official data.", no_args_is_help=True)
app.add_typer(data_app, name="data")
spatial_app = typer.Typer(help="Build and inspect geographic dimensions.", no_args_is_help=True)
app.add_typer(spatial_app, name="spatial")
satellite_app = typer.Typer(
    help="Georeferenced optical and thermal imagery studies.", no_args_is_help=True
)
app.add_typer(satellite_app, name="satellite")
environment_app = typer.Typer(
    help="Historical air, rain, terrain and exposure studies.", no_args_is_help=True
)
app.add_typer(environment_app, name="environment")
anomalies_app = typer.Typer(help="Calibrated retrospective anomaly analysis.", no_args_is_help=True)
app.add_typer(anomalies_app, name="anomalies")
app.add_typer(streaming_app, name="stream")
app.add_typer(lifecycle_app, name="ops")


@anomalies_app.command("fit")
def anomalies_fit(
    model_dir: Path = Path("models/anomalies"),
    output: Path = Path("reports/anomaly-fit.json"),
) -> None:
    """Fit nine retrospective detectors and score the May and June quarters."""
    from geomind.anomalies.fit import fit

    emit(fit(settings("full"), model_dir, output))


@anomalies_app.command("publish")
def anomalies_publish(
    model_dir: Path = Path("models/anomalies"),
    target: Path = Path("data/sample/anomalies/demand"),
    output: Path = Path("reports/anomaly-evaluation.json"),
) -> None:
    """Calibrate on two May periods and evaluate unchanged observations and isolated challenges separately."""
    from geomind.anomalies.publish import publish

    emit(publish(settings("full"), model_dir, target, output))


@anomalies_app.command("conditional")
def anomalies_conditional(
    model_dir: Path = Path("models/anomalies-conditional"),
    output: Path = Path("reports/anomaly-conditional.json"),
) -> None:
    """Build recent weekday and other-zone benchmarks for the independent July test."""
    from geomind.anomalies.conditional import run
    from geomind.ingestion.tlc import download

    cfg = settings("full")
    download(cfg, months=["2024-07"])
    emit(run(cfg, model_dir, output))


@anomalies_app.command("july")
def anomalies_july(
    model_dir: Path = Path("models/anomalies"),
    reference: Path = Path("data/sample/anomalies/demand"),
    conditional: Path = Path("models/anomalies-conditional"),
    target: Path = Path("data/sample/anomalies/later"),
    output: Path = Path("reports/anomaly-july.json"),
) -> None:
    """Freeze second-half June review budgets and evaluate July unchanged and perturbed cases."""
    from geomind.anomalies.july import run

    emit(run(settings("full"), model_dir, reference, conditional, target, output))


@anomalies_app.command("sensors")
def anomalies_sensors(
    roads: Path = Path("data/sample/traffic"),
    environment: Path = Path("data/sample/environment"),
    target: Path = Path("data/sample/anomalies/sensors"),
    report: Path = Path("reports/anomaly-sensors.json"),
) -> None:
    """Distinguish rare site readings from missing or questionable telemetry."""
    from geomind.anomalies.sensors import publish

    emit(publish(Settings().home, roads, environment, target, report))


@environment_app.command("download")
def environment_data(
    refresh: bool = False,
    mirror: Path | None = None,
    output: Path = Path("reports/environment-sources.json"),
) -> None:
    """Verify and store EPA, NOAA, USGS and FloodNet study files."""
    from geomind.environment.sources import download

    emit(download(Settings(), output, refresh, mirror))


@environment_app.command("prepare")
def environment_prepare(output: Path = Path("reports/environment-qa.json")) -> None:
    """Normalize monitor observations, precipitation gauges and street flooding summaries."""
    from geomind.environment.observations import build
    from geomind.io import write_json

    result = build(Settings().home)
    write_json(output, result)
    emit(result["qa"])


@environment_app.command("interpolate")
def environment_interpolate(
    model_dir: Path = Path("models/environment"),
    output: Path = Path("reports/interpolation.json"),
) -> None:
    """Hold out whole monitor neighbourhoods and compare daily spatial estimates."""
    from geomind.environment.interpolation import run

    emit(run(Settings().home, model_dir, output))


@environment_app.command("forecast")
def environment_forecast(
    model_dir: Path = Path("models/environment"),
    output: Path = Path("reports/environment-forecast.json"),
) -> None:
    """Compare historical day-ahead station forecasts on fixed chronological splits."""
    from geomind.environment.forecast import run

    emit(run(Settings().home, model_dir, output))


@environment_app.command("outlook")
def environment_outlook(
    model_dir: Path = Path("models/environment"),
    output: Path = Path("reports/precip-outlook.json"),
    mirror: Path | None = None,
    refresh: bool = False,
) -> None:
    """Evaluate archived 48-hour precipitation forecasts against an independent year."""
    from geomind.environment.outlook import run

    emit(run(Settings().home, model_dir, output, mirror, refresh))


@environment_app.command("parks")
def environment_parks(
    streets: Path = Path("data/sample/osm-nyc"), output: Path = Path("reports/parks.json")
) -> None:
    """Compare straight-line proximity to mapped park areas against POI anchors."""
    from geomind.environment.parks import run
    from geomind.io import write_json

    result = run(Settings().home, streets)
    write_json(output, result)
    emit(result["results"])


@environment_app.command("terrain")
def environment_terrain(output: Path = Path("reports/terrain.json")) -> None:
    """Build a topographic screen, then check agreement with street sensor reports."""
    from geomind.environment.water import build

    emit(build(Settings().home, output))


@environment_app.command("heat")
def environment_heat(output: Path = Path("reports/heat.json")) -> None:
    """Measure land cover, paired urban surface contrasts and gridded exposure."""
    from geomind.environment.heat import build

    emit(build(Settings().home, output))


@environment_app.command("regress")
def environment_regress(output: Path = Path("reports/spatial-error.json")) -> None:
    """Fit tract spatial error models and check coefficients against PySAL."""
    from geomind.environment.regression import run

    emit(run(Settings().home, output))


@environment_app.command("publish")
def environment_publish(
    target: Path = Path("data/sample/environment"),
    census: Path = Path("data/sample/census"),
    parks: Path = Path("data/sample/osm-nyc/parks"),
    model: Path = Path("models/environment/pm25-spatial.json"),
    comparison: Path = Path("reports/interpolation.json"),
) -> None:
    """Assemble the historical environment release from compatible completed studies."""
    from geomind.environment.publish import publish

    summary = publish(Settings().home, target, census, parks, model, comparison)
    emit({"id": summary["id"], "files": list(summary["files"]), "tracts": summary["tracts"]})


@satellite_app.command("download")
def satellite_data(
    refresh: bool = False,
    metadata_only: bool = False,
    output: Path = Path("reports/satellite-sources.json"),
) -> None:
    """Check all nine STAC records, then retain the native windows needed for the study."""
    from geomind.satellite.acquire import download

    emit(download(Settings(), refresh, metadata_only, output))


@satellite_app.command("prepare")
def prepare_imagery(output: Path = Path("reports/satellite-qa.json")) -> None:
    """Generate clear mosaics, indices, labels and QA-masked temperature grids."""
    from geomind.io import write_json
    from geomind.satellite.prepare import build

    report = build(Settings().home)
    write_json(output, report)
    emit({k: report[k] for k in ("id", "shape", "reference", "thermal", "elapsed_seconds")})


@satellite_app.command("train")
def train_images(
    model: str = "random_forest",
    epochs: int = typer.Option(12, min=1, max=200),
    device: str = "cpu",
    model_dir: Path = Path("models/satellite"),
    report_dir: Path = Path("reports/satellite"),
) -> None:
    """Fit random_forest, unet, deeplabv3plus, segformer or siamese on separated geographic cores."""
    from geomind.io import write_json
    from geomind.satellite.split import describe

    cfg = Settings()
    if model == "random_forest":
        from geomind.satellite.forest import run

        write_json(report_dir.parent / "image-split.json", describe(cfg.home))
        fit = run(cfg.home, model_dir, report_dir)
    elif model in ("unet", "deeplabv3plus", "segformer", "siamese"):
        from geomind.satellite.train import run as fit_network

        fit = fit_network(
            cfg.home,
            model_dir,
            report_dir,
            model,
            epochs=epochs,
            threads=cfg.threads,
            device=device,
        )
    else:
        raise typer.BadParameter("Choose a supported satellite model")
    emit({k: fit[k] for k in ("name", "split", "sha256", "seconds")})


@satellite_app.command("analyse")
def analyse_imagery(
    model_dir: Path = Path("models/satellite"),
    report_dir: Path = Path("reports/satellite"),
    output: Path = Path("reports/imagery.json"),
) -> None:
    """Select on validation, replay the spatial holdout and write georeferenced predictions."""
    from geomind.io import write_json
    from geomind.satellite.study import run

    cfg = Settings()
    report = run(cfg.home, model_dir, report_dir, cfg.threads)
    write_json(output, report)
    emit({k: report[k] for k in ("id", "selected", "validation", "seconds")})


@satellite_app.command("summarize")
def satellite_areas(
    mobility: Path = Path("data/sample/nyc"),
    atlas: Path = Path("data/sample/imagery"),
    dest: Path = Path("data/sample/imagery-zones"),
    output: Path = Path("reports/imagery-areas.json"),
) -> None:
    """Tabulate matched 20 m land cover and NDVI for geographic questions."""
    from geomind.io import write_json
    from geomind.satellite.zonal import build

    result = build(Settings().home, mobility, atlas, dest)
    write_json(output, result)
    emit({k: result[k] for k in ("id", "zones_with_support")})


@satellite_app.command("clip")
def imagery_clip(
    raster: Path, area: Path, out: Path, band: list[str] | None = typer.Option(None)
) -> None:
    """Clip a local GeoTIFF to a WGS84 GeoJSON polygon. Repeat --band to select layers."""
    from geomind.io import read_json
    from geomind.satellite.grid import clip

    emit(clip(raster, read_json(area), out, band or []))


@satellite_app.command("publish")
def satellite_publish(
    dest: Path = Path("data/sample/imagery"), output: Path = Path("reports/atlas.json")
) -> None:
    """Export local offline map layers. No external upload."""
    from geomind.io import write_json
    from geomind.satellite.render import run

    result = run(Settings().home, dest)
    write_json(output, result)
    emit(result)


@spatial_app.command("build-zones")
def zone_command() -> None:
    """Repair, join and project authentic taxi zone boundaries to GeoParquet."""
    from geomind.geospatial.zones import build_zones

    emit(build_zones(Settings()))


def settings(profile: str | None = None) -> Settings:
    return Settings.model_validate({"profile": profile}) if profile else Settings()


@data_app.command("list")
def list_data() -> None:
    """List acquired datasets with source information and integrity status."""
    from geomind.io import read_json

    emit([read_json(p) for p in sorted((Settings().home / "manifests").glob("*.json"))])


@data_app.command("download")
def download_data(
    profile: str | None = None,
    kind: str = "yellow",
    refresh: bool = False,
    source: str = "nyc-tlc",
    year: int = 2024,
    month: int | None = typer.Option(None, min=1, max=12),
) -> None:
    """Download official trips and zones. A month overrides the profile for backfills."""
    from geomind.ingestion.tlc import download

    if source != "nyc-tlc" or kind not in ("yellow", "green", "fhvhv") or year != 2024:
        raise typer.BadParameter("Use nyc-tlc, 2024, and yellow, green or fhvhv")
    from typing import cast

    from geomind.ingestion.tlc import Kind

    results = download(
        settings(profile), cast(Kind, kind), refresh, [f"{year}-{month:02}"] if month else None
    )
    emit([{k: r[k] for k in ("name", "bytes", "sha256", "quality")} for r in results])


@data_app.command("osm")
def osm_command(local: Path | None = None, refresh: bool = False) -> None:
    """Acquire the pinned January 2024 New York PBF, or import the exact file."""
    from geomind.ingestion.osm import download

    emit(download(Settings(), local, refresh))


@data_app.command("land-use")
def land_use_command(
    local: Path | None = None, refresh: bool = False, output: Path = Path("reports/land-use.json")
) -> None:
    """Read the December 2023 PLUTO release and retain non-owner land-use attributes."""
    from geomind.ingestion.pluto import download
    from geomind.io import write_json

    record = download(Settings(), local, refresh)
    write_json(output, record)
    emit(record["summary"])


@data_app.command("census")
def census_data_command(
    refresh: bool = False,
    mirror: Path | None = None,
    output: Path = Path("reports/census-sources.json"),
) -> None:
    """Acquire seven 2018–2022 ACS tables, 2022 tracts and area water."""
    from geomind.ingestion.census import download
    from geomind.io import write_json

    result = download(Settings(), refresh, mirror)
    write_json(output, result)
    emit({"id": result["id"], "output": output, **result["summary"]})


@spatial_app.command("population")
def population_command(output: Path = Path("reports/population.json")) -> None:
    """Join ACS estimates to land-only tracts and interpolate additive totals to zones."""
    from geomind.geospatial.population import process
    from geomind.io import write_json

    result = process(Settings())
    write_json(output, result)
    emit({k: v for k, v in result.items() if k != "annotations"})


@data_app.command("civic")
def civic_command(refresh: bool = False) -> None:
    """Verify historical NYC reports and separate point-in-time public inventories."""
    from geomind.ingestion.civic import download

    manifest = download(Settings(), refresh)
    emit(
        {"receipt": manifest["id"], "rows": {k: v["total"] for k, v in manifest["assets"].items()}}
    )


@data_app.command("process-civic")
def build_civic(bundle: Path = Path("data/replay")) -> None:
    """Aggregate verified city records using analytical taxi zones or reported boroughs."""
    from geomind.geospatial.civic_build import build

    rec = build(Settings().home, bundle)
    emit(
        {
            "release": rec["release"],
            "layers": {
                k: {name: x for name, x in v.items() if name != "groups"}
                for k, v in rec["layers"].items()
            },
        }
    )


@data_app.command("traffic")
def traffic_command(refresh: bool = False) -> None:
    """Download and reconcile DOT link speeds and independent recorder counts."""
    from geomind.ingestion.dot import download

    emit(download(Settings(), refresh))


@data_app.command("process-traffic")
def process_traffic_command(output: Path = Path("reports/traffic-quality.json")) -> None:
    """Clean NYC DOT records, align sensor windows and audit observed coverage."""
    from geomind.io import write_json
    from geomind.traffic.prepare import process

    result = process(Settings())
    write_json(output, result)
    emit({k: v for k, v in result.items() if k not in {"partitions", "quality", "sources"}})


@app.command("traffic-study")
def traffic_study_command(
    output: Path = Path("reports/traffic-study.json"),
    models: Path = Path("models/traffic"),
) -> None:
    """Fit, calibrate and score next-quarter DOT sensor travel times. Requires research and deep."""
    from geomind.traffic.study import run

    result = run(Settings(), output, models)
    emit({"id": result["id"], "output": output, "samples": result["samples"]})


@app.command("publish-traffic")
def publish_traffic_command(
    study: Path = Path("reports/traffic-study.json"),
    dest: Path = Path("data/sample/traffic"),
) -> None:
    """Verify DOT metrics, derive corridor profiles and publish offline replay data."""
    from geomind.traffic.publish import publish

    emit(publish(Settings(), study, dest))


@spatial_app.command("build-sites")
def build_sites_command(
    streets: Path = Path("data/sample/osm-nyc"),
    nyc: Path = Path("data/sample/nyc"),
    census: Path = Path("data/sample/census"),
    dest: Path = Path("data/sample/osm-nyc/sites"),
    output: Path = Path("reports/site-build.json"),
) -> None:
    """Screen junctions and calculate directed road access to candidate and existing services."""
    from geomind.io import write_json
    from geomind.sites.build import run

    report = run(Settings(), streets, nyc, census, dest)
    write_json(output, report)
    emit(report)


@spatial_app.command("place-types")
def place_types_command(streets: Path = Path("data/sample/osm-nyc")) -> None:
    """Classify dining venues, freight facilities and parcel lockers in the original OSM extract."""
    from geomind.sites.places import build

    emit(build(Settings(), streets))


@spatial_app.command("link-traffic")
def link_traffic_command(
    streets: Path = Path("data/sample/osm-nyc"),
    traffic: Path = Path("data/sample/traffic"),
) -> None:
    """Associate qualifying DOT corridors to a separately attributed street database."""
    from geomind.traffic.corridors import build

    result = build(streets, traffic)
    emit({k: v for k, v in result.items() if k != "audit"})


@data_app.command("weather")
def weather_command(refresh: bool = False) -> None:
    """Acquire non-commercial historical IFS estimates from Open-Meteo for the NYC study."""
    from geomind.ingestion.weather import download

    emit(download(Settings(), refresh))


@data_app.command("register")
def register_sources(bundle: Path = Path("data/sample/nyc"), verify_only: bool = False) -> None:
    """Audit retained inputs and service receipts, then publish the dashboard source register."""
    from geomind.ingestion.catalog import publish

    emit(publish(Settings().home, bundle, verify_only))


@data_app.command("validate")
def validate_data(profile: str | None = None, kind: str = "yellow") -> None:
    """Recompute file hashes and inspect actual schema and zone archive."""
    from typing import cast

    from geomind.ingestion.tlc import Kind, validate

    emit(validate(settings(profile), cast(Kind, kind)))


@data_app.command("process")
def process_data(profile: str | None = None, force: bool = False) -> None:
    """Audit monthly trips and build a complete, timezone-aware study panel."""
    from geomind.lake.gold import process

    emit(process(settings(profile), force=force))


db_app = typer.Typer(
    help="Optional databases. PostGIS needs the warehouse extra and libpq settings.",
    no_args_is_help=True,
)
app.add_typer(db_app, name="db")


@db_app.command("migrate")
def db_migrate() -> None:
    """Apply pending PostGIS migrations. Refuse modified migration files."""
    from geomind.lake.warehouse import migrate

    emit({"applied": migrate()})


@db_app.command("audit")
def db_audit(
    bundle: Path = Path("data/sample/nyc"),
    gold: Path | None = None,
    check_reader: bool = False,
) -> None:
    """Check live PostGIS columns, keys, geometry and zone-days without modifying them."""
    from geomind.lake.audit import audit

    emit(audit(bundle, gold, check_reader=check_reader))


@db_app.command("create-reader")
def db_create_reader() -> None:
    """Create a new read-only analytics login from a secret supplied outside the command line."""
    import os
    from getpass import getpass

    from pydantic import SecretStr

    from geomind.copilot.reader import provision
    from geomind.lake.warehouse import connect

    value = os.getenv("GEOMIND_READER_PASSWORD") or getpass("New analytics password: ")
    with connect() as db:
        provision(db, SecretStr(value))
    emit({"created": "geomind_reader", "views": ["geo.analytics_zones", "geo.analytics_days"]})


@db_app.command("seed")
def db_seed(bundle: Path = Path("data/sample/nyc")) -> None:
    """Install the offline snapshot's daily totals and real geography without trip records."""
    from geomind.lake.release import seed

    emit(seed(bundle))


@db_app.command("load")
def db_load(profile: str | None = None, include_trips: bool = False) -> None:
    """Bulk load verified panels, geography and flows. Optionally load silver trips."""
    from geomind.lake.warehouse import load

    emit(load(settings(profile), include_trips=include_trips))


@db_app.command("spatial-check")
def spatial_check_command(profile: str | None = None, install: bool = False) -> None:
    """Validate panel totals and geometry with DuckDB Spatial. Use --install once."""
    from geomind.lake.session import spatial_check

    emit(spatial_check(settings(profile), install))


@spatial_app.command("extract-streets")
def street_extract(force: bool = False) -> None:
    """Stream New York driving ways, controls, facilities and building summaries."""
    from geomind.transport.extract import extract

    emit(extract(Settings(), force))


@spatial_app.command("build-streets")
def compile_streets(output: Path = Path("data/sample/osm-nyc")) -> None:
    """Compile a directed offline motorcar graph with turn restrictions."""
    from geomind.transport.access import publish
    from geomind.transport.network import build

    src = Settings().home / "silver" / "osm"
    emit({"network": build(src, output), "observations": publish(src, output)})


@app.command("sites")
def sites_command(
    method: str,
    request: Path,
    archive: Path = Path("data/sample/osm-nyc/sites"),
    census: Path = Path("data/sample/census"),
    output: Path | None = None,
) -> None:
    """Use screen, allocate or expand to compare a proposed network with existing access."""
    from geomind.io import write_json
    from geomind.sites.contracts import Allocation, Screen
    from geomind.sites.service import Sites

    service = Sites(archive, census)
    if method == "screen":
        result = service.screen(Screen.model_validate_json(request.read_bytes()))
    elif method == "allocate":
        result = service.allocate(Allocation.model_validate_json(request.read_bytes()))
    elif method == "expand":
        from geomind.facilities import Expansion, compare

        result = compare(service, Expansion.model_validate_json(request.read_bytes())).model_dump(
            mode="json"
        )
    else:
        raise typer.BadParameter("Choose screen, allocate or expand")
    if output:
        write_json(output, result)
    else:
        emit(result)


@app.command("route")
def route_command(
    method: str,
    request: Path,
    streets: Path = Path("data/sample/osm-nyc"),
    output: Path | None = None,
) -> None:
    """Use directions, nearest, isochrone or tour with a JSON request file."""
    from geomind.io import write_json
    from geomind.transport.service import MODELS, Streets

    if method not in MODELS:
        raise typer.BadParameter("Choose directions, nearest, isochrone or tour")
    result = Streets(streets).execute(MODELS[method].model_validate_json(request.read_bytes()))
    if output:
        write_json(output, result)
    else:
        emit(result)


@spatial_app.command("build-graph")
def graph_command(profile: str | None = None, top_k: int = typer.Option(8, min=1, max=100)) -> None:
    """Build static, directed and time-varying graphs from the training prefix."""
    from geomind.research.graph import build

    emit(build(settings(profile), top_k))


@spatial_app.command("explore")
def explore_command(
    profile: str | None = None, permutations: int = typer.Option(999, min=9, max=9999)
) -> None:
    """Summarize temporal profiles and compare three spatial weighting schemes."""
    from geomind.geospatial.explore import explore

    result = explore(settings(profile), permutations)
    emit(
        {
            k: {name: v for name, v in d.items() if name != "local"}
            for k, d in result["spatial"].items()
        }
    )


@data_app.command("services")
def build_services(
    bundle: Path = Path("data/replay"),
    profile: str | None = None,
    ranged: bool = typer.Option(
        False, help="Verify remote objects in bounded memory when the full files are absent."
    ),
    refresh: bool = typer.Option(
        False, help="Rebuild every service partition from verified inputs."
    ),
    expected: Path | None = typer.Option(
        None, help="Pin all source hashes and counts to a previous services/manifest.json."
    ),
) -> None:
    """Add an hourly Yellow, Green and high-volume for-hire pickup comparison."""
    from geomind.lake.services import publish as publish_services

    data = publish_services(
        settings(profile), bundle, ranged=ranged, refresh=refresh, expected=expected
    )
    emit({k: data[k] for k in ("dataset", "release", "hours", "totals", "files")})


@data_app.command("patterns")
def build_patterns(bundle: Path = Path("data/replay"), profile: str | None = None) -> None:
    """Verify complete OD counts and distance profiles against a published study."""
    from geomind.lake.patterns import publish as publish_patterns

    data = publish_patterns(settings(profile), bundle)
    emit({k: v for k, v in data.items() if k not in {"zone_ids", "sources"}})


@app.command()
def publish(
    output: Path = Path("data/replay"), profile: str | None = None, basemap: bool = False
) -> None:
    """Build a portable analytical snapshot. Use --basemap for Census cartography."""
    from geomind.publish import publish_history

    cfg = settings(profile)
    if basemap:
        from geomind.ingestion.cartography import build_map

        build_map(cfg, output)
    result = publish_history(cfg, output)
    from geomind.lake.patterns import publish as publish_patterns

    publish_patterns(cfg, output)
    emit({"dataset": result["dataset"], "total": result["total"], "output": output})


@app.command("serve")
def serve(
    bundle: Path | None = None,
    host: str | None = None,
    port: int | None = typer.Option(None, min=1, max=65535),
) -> None:
    """Serve the API, offline demonstration and any exported frontend."""
    import logging

    import uvicorn

    from backend.api import create_app

    cfg = Settings()
    logging.basicConfig(format="%(message)s", level=logging.WARNING)
    logging.getLogger("geomind").setLevel(logging.INFO)
    uvicorn.run(
        create_app(bundle),
        host=host or cfg.host,
        port=port or cfg.port,
        proxy_headers=False,
        access_log=False,
        ws_max_size=4096,
        ws_max_queue=8,
    )


features_app = typer.Typer(help="Audit the prediction design matrix.", no_args_is_help=True)
app.add_typer(features_app, name="features")


@features_app.command("generate")
def generate_features(
    profile: str | None = None,
    horizon: int = 60,
    limit: int = typer.Option(10000, min=100, max=500000),
) -> None:
    """Save a reproducible subset of training-only features as Parquet."""
    from geomind.forecasting.features import Features
    from geomind.lake.panel import Panel

    cfg = settings(profile)
    f = Features(Panel.read(cfg))
    sample = f.examples(*f.rows("train", horizon, max_rows=limit), horizon)
    path = cfg.home / "features" / cfg.profile / f"{horizon}.parquet"
    path.parent.mkdir(exist_ok=True, parents=True)
    sample.x.assign(issue_index=sample.t, target=sample.y).to_parquet(path, index=False)
    emit({"path": path, "rows": len(sample.y), "columns": list(sample.x)})


@app.command("train")
def train_command(
    profile: str | None = None,
    horizon: int | None = None,
    model: str = "lightgbm",
    rounds: int = typer.Option(120, min=2, max=1000),
    spatial: bool = True,
    force: bool = False,
    weather: bool = False,
    epochs: int = typer.Option(6, min=1, max=300),
    max_times: int = typer.Option(1536, min=1, max=50000),
    width: int = typer.Option(16, min=4, max=128),
    batch: int = typer.Option(16, min=1, max=128),
    device: str = "cpu",
    seed: int = 42,
) -> None:
    """Train LightGBM and baselines, or stgcn, gcn, gat, dcrnn, tcn, lstm, gru, tft or nbeats."""
    from geomind.config import HORIZONS
    from geomind.forecasting.train import train

    if model != "lightgbm":
        if horizon is not None:
            raise typer.BadParameter("Neural models fit all three horizons together")
        try:
            from geomind.research.train import Options
            from geomind.research.train import train as train_neural
        except ModuleNotFoundError as exc:
            raise typer.BadParameter("Run uv sync --extra deep to enable neural models") from exc
        opt = Options(
            model=model,
            width=width,
            connected=spatial,
            weather=weather,
            seed=seed,
            epochs=epochs,
            max_times=max_times,
            batch=batch,
            device=device,
        )
        experiment = train_neural(settings(profile), opt, force)
        emit(
            {
                "id": experiment["id"],
                "duration_s": experiment["duration_s"],
                "selected_epoch": experiment["learning"]["selected_epoch"],
                "scores": {h: row["test"] for h, row in experiment["horizons"].items()},
            }
        )
        return
    if weather or device != "cpu" or seed != 42:
        raise typer.BadParameter(
            "The frozen LightGBM reference uses seed 42 on CPU without weather."
        )
    run = train(
        settings(profile),
        (horizon,) if horizon is not None else HORIZONS,
        spatial=spatial,
        rounds=rounds,
        force=force,
    )
    emit(
        {
            "id": run["id"],
            "duration_s": run["duration_s"],
            "horizons": {
                h: {"champion": m["champion"], "test": m["test"]} for h, m in run["metrics"].items()
            },
        }
    )


@app.command("evaluate")
def evaluate(profile: str | None = None, run_id: str | None = None) -> None:
    """Verify artifacts and print full metrics for a completed reference run."""
    from geomind.forecasting.train import latest

    emit(latest(settings(profile), run_id)[1])


@app.command("export-run")
def export_command(
    output: Path = Path("data/replay"),
    profile: str | None = None,
    run_id: str | None = None,
    evidence: Path | None = None,
) -> None:
    """Attach held-out forecasts to a compatible published snapshot."""
    from geomind.export_run import export_run

    emit(export_run(settings(profile), output, run_id, evidence))


@app.command("forecast")
def forecast_command(
    index: int | None = typer.Option(None, min=0),
    horizon: int = 60,
    profile: str | None = None,
    city: str = "nyc",
    run_id: str | None = None,
    source: str = typer.Option(
        "auto", help="release, fit or auto. An explicit profile or run selects a local fit."
    ),
    model: str = typer.Option(
        "lightgbm", help="The release also supports poisson and xgboost (research extra)."
    ),
    zone: list[int] | None = typer.Option(
        None, help="Repeat for specific TLC IDs in the requested order."
    ),
) -> None:
    """Recompute held-out counts from published weights or a locally fitted model."""
    from geomind.terminal import score_fit, score_release

    if city != "nyc":
        raise typer.BadParameter("NYC is the available study")
    if horizon not in (15, 30, 60):
        raise typer.BadParameter("Choose 15, 30 or 60 minutes")
    if source not in ("auto", "release", "fit"):
        raise typer.BadParameter("Choose auto, release or fit")
    if model not in ("lightgbm", "poisson", "xgboost"):
        raise typer.BadParameter("Use lightgbm, poisson or xgboost")
    if profile is not None and profile not in ("dev", "full"):
        raise typer.BadParameter("Use dev or full for a locally trained model")
    requested = profile is not None or run_id is not None
    if source == "release" and requested:
        raise typer.BadParameter("Remove the local profile and run ID when using release weights")
    cfg = settings(profile)
    latest = cfg.home / "models" / cfg.profile / "latest.json"
    if source == "auto":
        source = "fit" if requested or (model == "lightgbm" and latest.is_file()) else "release"
    if source == "fit" and model != "lightgbm":
        raise typer.BadParameter(
            "Local forecast fits use lightgbm. Use --source release for other native models."
        )
    try:
        result = (
            score_fit(cfg, index, horizon, run_id, zone)
            if source == "fit"
            else score_release(index, horizon, zone, model)
        )
    except FileNotFoundError as exc:
        hint = (
            "Train the requested profile or use --source release."
            if source == "fit"
            else "Check the packaged release files."
        )
        raise typer.BadParameter(hint) from exc
    except ImportError as exc:
        if exc.name != "xgboost":
            raise
        raise typer.BadParameter("Install the research extra for XGBoost.") from exc
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    emit(result)


@app.command("replay")
def replay_command(
    index: int | None = typer.Option(None, min=0),
    steps: int = typer.Option(4, min=1, max=672, help="Number of quarter-hour issues."),
    speed: int | None = typer.Option(
        None, help="1, 10, 60 or 360 times the historical clock. Omit to run without delays."
    ),
    horizon: int = 15,
    zone: list[int] | None = typer.Option(
        None, help="Filter taxi observations, reviews and forecasts by TLC zone."
    ),
    model: str | None = None,
    bundle: Path = Path("data/sample/nyc"),
) -> None:
    """Stream historical as-of frames to standard output as JSON Lines, without a broker."""
    from geomind.terminal import replay

    try:
        for frame in replay(bundle, index, steps, speed, horizon, model, zone):
            typer.echo(json.dumps(frame, allow_nan=False, separators=(",", ":")))
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc


def dispatch(
    bundle: Path,
    index: int | None,
    vehicles: int,
    horizon: int,
    policy: str,
    scenario: str,
    sim: bool,
    seed: int,
) -> None:
    from backend.planning import evaluate
    from backend.snapshot import Snapshot
    from geomind.fleet.contracts import Scenario

    data = Snapshot(bundle)
    presets: dict[str, dict[str, Any]] = {
        "reference": {},
        "surge": {"volume_multiplier": 1.2},
        "heavy-rain": {"volume_multiplier": 1.15, "slowdown": 1.4},
        "event": {"event_zone": 230, "event_extra": 1.0},
        "closure": {"closed_zones": [230]},
    }
    if scenario not in presets:
        raise typer.BadParameter("Choose reference, surge, heavy-rain, event or closure")
    body = Scenario.model_validate(
        {
            "index": data.meta["default_index"] if index is None else index,
            "vehicles": vehicles,
            "horizon": horizon,
            "policy": policy,
            "seed": seed,
            **presets[scenario],
        }
    )
    emit(evaluate(data, body, simulation=sim))


@app.command()
def optimize(
    vehicles: int = 1500,
    index: int | None = None,
    horizon: int = 60,
    policy: str = "robust",
    bundle: Path = Path("data/sample/nyc"),
) -> None:
    """Compute integral dispatch decisions for a held-out issue."""
    dispatch(bundle, index, vehicles, horizon, policy, "reference", False, 42)


@app.command()
def simulate(
    scenario: str = "reference",
    vehicles: int = 1500,
    index: int | None = None,
    horizon: int = 60,
    seed: int = 42,
    bundle: Path = Path("data/sample/nyc"),
) -> None:
    """Compare five allocation strategies on the same synthetic event stream."""
    dispatch(bundle, index, vehicles, horizon, "robust", scenario, True, seed)


@app.command("report")
def report(
    output: Path = Path("reports/brief.html"),
    request: Path | None = None,
    bundle: Path = Path("data/sample/nyc"),
    index: int | None = None,
    horizon: int = 60,
    simulate: bool = False,
    vehicles: int = 1500,
    zone: list[int] | None = None,
) -> None:
    """Export an HTML/JSON brief, or replay a JSON report with --request."""
    from backend.reports import Analysis, build, render
    from backend.snapshot import Snapshot
    from geomind.io import read_json, staged, write_json

    data = Snapshot(bundle)
    original = read_json(request) if request else {}
    if request:
        spec = Analysis.model_validate(original.get("request", original))
    else:
        i = data.meta["default_index"] if index is None else index
        spec = Analysis.model_validate(
            {
                "index": i,
                "horizon": horizon,
                "ids": zone or [],
                "simulate": simulate,
                "scenario": {"index": i, "horizon": horizon, "vehicles": vehicles}
                if simulate
                else None,
            }
        )
    result = build(data, spec)
    if original.get("id") and result["id"] != original["id"]:
        raise typer.BadParameter(
            "Input data, model or report content changed. The saved ID does not match."
        )
    if output.suffix.lower() == ".html":
        with staged(output) as tmp:
            tmp.write_text(render(result), encoding="utf-8", newline="\n")
    elif output.suffix.lower() == ".json":
        write_json(output, result)
    else:
        raise typer.BadParameter("Choose an .html or .json output")
    emit({"id": result["id"], "output": output, "summary": result["summary"]})


@app.command("build-study")
def build_study(
    profile: str = "dev", output: Path = Path("data/replay"), basemap: bool = False
) -> None:
    """Acquire, audit, fit and publish a replay. Existing valid inputs are reused."""
    from backend.snapshot import Snapshot
    from geomind.export_run import export_run
    from geomind.forecasting.train import train
    from geomind.ingestion.tlc import download, validate
    from geomind.lake.gold import process
    from geomind.publish import publish_history

    cfg = settings(profile)
    if output.resolve() == Path("data/sample/nyc").resolve():
        raise typer.BadParameter(
            "Choose a separate build folder to preserve the reference snapshot"
        )
    for name, action in (("download", download), ("validate", validate), ("process", process)):
        typer.echo(f"Running {name}", err=True)
        action(cfg)
    typer.echo("Fitting chronological reference models", err=True)
    run = train(cfg)
    if basemap:
        from geomind.ingestion.cartography import build_map

        build_map(cfg, output)
    publish_history(cfg, output)
    from geomind.lake.patterns import publish as publish_patterns

    publish_patterns(cfg, output)
    export_run(cfg, output, run["id"])
    loaded = Snapshot(output)
    emit(
        {
            "profile": cfg.profile,
            "dataset": loaded.meta["dataset"],
            "run": run["id"],
            "output": output,
            "pickups": loaded.meta["total"],
            "zones": len(loaded.ids),
        }
    )


@app.command("demo")
@app.command("dashboard")
def demo(
    bundle: Path | None = None,
    host: str | None = None,
    port: int | None = typer.Option(None, min=1, max=65535),
    rebuild: bool = False,
) -> None:
    """Serve the offline dashboard. First use builds the frontend if necessary."""
    web = Path(__file__).resolve().parents[1] / "frontend"
    if rebuild or not (web / "out/index.html").is_file():
        npm = shutil.which("npm")
        if not npm or not (web / "package-lock.json").is_file():
            raise typer.BadParameter(
                "Build the frontend from a repository checkout with Node 22+ and npm"
            )
        subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=web, check=True)
        subprocess.run([npm, "run", "build"], cwd=web, check=True)
    serve(bundle, host, port)


@app.command("benchmark")
def benchmark(
    url: str = "http://127.0.0.1:8000",
    samples: int = typer.Option(50, min=5, max=120),
    workers: int = typer.Option(1, min=1, max=8),
    output: Path = Path("reports/http.json"),
) -> None:
    """Time the running local API. Use a fresh test process with sufficient rate capacity."""
    from geomind.benchmark import measure
    from geomind.io import write_json

    result = measure(url, samples, workers)
    write_json(output, result)
    emit({"report": output, "p95_ms": {k: v["p95_ms"] for k, v in result["results"].items()}})


@app.command("test")
def test_command() -> None:
    """Run the local Python suite with the current environment."""
    import sys

    raise typer.Exit(subprocess.call([sys.executable, "-m", "pytest", "-q"]))


if __name__ == "__main__":
    app()

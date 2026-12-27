"""One application catalog and a fresh evidence trail for each question."""

import os
from datetime import date, timedelta
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import SecretStr

from backend.explain import Explainer
from backend.snapshot import Snapshot
from geomind.copilot.contracts import (
    PRIMARY,
    Call,
    Citation,
    Context,
    Layer,
    Mark,
    Metric,
    Result,
    Tool,
)
from geomind.copilot.database import Catalog
from geomind.copilot.geography import Gazetteer
from geomind.copilot.queries import Question
from geomind.io import fingerprint, verify_bundle

if TYPE_CHECKING:
    from backend.anomalies import LayerLoader
    from geomind.satellite.atlas import Atlas
    from geomind.sites.service import Sites
    from geomind.transport.service import Streets

ROOT = Path(__file__).resolve().parents[2]
PROJECT = "https://github.com/shivam1-dotcom/geospatial-intelligence-platform/blob/main/"
ZONES = "https://data.cityofnewyork.us/Transportation/NYC-Taxi-Zones/d3c5-ddgc"
NYC = "New York City"
TAXI_NOTE = "Recorded, retained Yellow Taxi pickups exclude invalid records and unmapped zones. They cannot measure unsatisfied demand."
OSM_URL = "https://www.openstreetmap.org/copyright"
ACS_URL = "https://www.census.gov/programs-surveys/acs/data.html"


def measure(name: str, value: float | None, unit: str = "", digits: int = 0) -> Metric:
    return Metric(label=name, value=value, unit=unit, digits=digits)


def dates(first: date, last: date) -> str:
    return str(first) if first == last else f"{first} through {last}"


def versioned(result: Result) -> Result:
    """Same grounded answer, same receipt. Exclude server timings and user text."""
    payload = result.model_dump(mode="json", exclude={"id"})
    return result.model_copy(update={"id": fingerprint(payload)})


class Services:
    def __init__(
        self,
        data: Snapshot,
        dsn: SecretStr | None = None,
        explainer: Explainer | None = None,
        root: Path = ROOT / "data/sample",
    ):
        self.data = data
        self.geo = Gazetteer(data.zones)
        self.db = Catalog(data, dsn)
        self.explainer = explainer or Explainer(data)
        self.root = root

    def path(self, name: str, default: str) -> Path:
        return Path(os.getenv("GEOMIND_" + name, str(self.root / default)))

    @cached_property
    def streets(self) -> "Streets":
        from geomind.transport.service import Streets

        return Streets(self.path("STREETS", "osm-nyc"), self.path("TRAFFIC", "traffic"))

    @cached_property
    def sites(self) -> "Sites":
        from geomind.sites.service import Sites

        return Sites(self.path("SITES", "osm-nyc/sites"), self.path("CENSUS", "census"))

    @cached_property
    def census(self) -> dict:
        return verify_bundle(
            self.path("CENSUS", "census"), ("zones.json", "weights.parquet", "land.geojson.gz")
        )

    @cached_property
    def review_layers(self) -> "LayerLoader":
        from backend.anomalies import catalog

        return catalog(
            self.path("ANOMALIES", "anomalies"),
            self.data,
            self.path("TRAFFIC", "traffic"),
            self.path("ENVIRONMENT", "environment"),
        )

    @cached_property
    def atlas(self) -> "Atlas":
        from geomind.satellite.atlas import Atlas

        return Atlas(self.path("IMAGERY", "imagery"))

    @cached_property
    def zonal(self) -> dict:
        from geomind.satellite.zonal import archive

        return archive(
            self.path("IMAGERY_ZONES", "imagery-zones"),
            self.atlas.meta,
            self.data.meta["dataset"],
            self.data.meta["files"]["analysis.parquet"],
        )

    @cached_property
    def tracts(self) -> list[dict]:
        from geomind.sites.service import compressed

        n = self.census["mapped_tracts"]
        features = compressed(self.path("CENSUS", "census") / "land.geojson.gz")["features"]
        if len(features) != n:
            raise ValueError("Incomplete tract geometry")
        return [f["properties"] for f in features]


class Analysis:
    def __init__(self, svc: Services, ctx: Context):
        self.svc, self.ctx, self.data = svc, ctx, svc.data
        self.calls: list[Call] = []
        self.sources: list[Citation] = []
        self.ids = svc.geo.resolve(ctx.area)
        self.scope = svc.geo.label(ctx.area)
        self.version = self.data.meta["dataset"]
        calendar = self.data.meta["period"]
        self.full = dates(
            date.fromisoformat(calendar["start"]),
            date.fromisoformat(calendar["end"]) - timedelta(days=1),
        )
        self.period = dates(ctx.first, ctx.last) if ctx.first and ctx.last else self.full

    def cite(self, source: str, url: str, period: str, area: str, version: str) -> None:
        item = Citation(source=source, url=url, period=period, area=area, version=version)
        if item not in self.sources:
            self.sources.append(item)

    def taxi(self) -> None:
        m = self.data.meta
        self.cite(m["source"], m["source_url"], self.full, "TLC study zones", self.version)

    def geography(self) -> None:
        self.cite(
            "NYC TLC taxi zones",
            ZONES,
            "Boundary release in the mobility snapshot",
            "NYC and Newark Airport",
            self.version,
        )

    def audit(self, tool: Tool, params: dict, outcome: str) -> None:
        self.calls.append(Call(tool=tool, parameters=params, outcome=outcome))

    def mark(self, zid: int, value: float | None, detail: str = "") -> Mark:
        z = self.svc.geo.index[zid]
        return Mark(
            id=f"zone-{zid}",
            zone_id=zid,
            label=z["name"],
            point=tuple(self.data.anchors[self.data.lookup[zid]]),
            value=value,
            detail=detail,
        )

    def sql(self, question: Question) -> list[dict]:
        answer = self.svc.db.run(question)
        self.audit(
            Tool.SQL, {"operation": question.group, **answer.evidence()}, f"{len(answer.rows)} rows"
        )
        return answer.rows

    def answer(
        self,
        title: str,
        message: str,
        evidence: str,
        uncertainty: str,
        *,
        layer: Layer | None = None,
        **kwargs: Any,
    ) -> Result:
        primary = PRIMARY[self.ctx.intent]
        if not any(c.tool == primary for c in self.calls):
            self.audit(primary, self.ctx.model_dump(mode="json", exclude_none=True), title)
        if layer is not None and not any(c.tool == Tool.MAP for c in self.calls):
            self.audit(
                Tool.MAP,
                {"title": layer.title, "unit": layer.unit, "imagery": layer.imagery},
                f"{len(layer.marks)} mapped items",
            )
        return versioned(
            Result.model_validate(
                dict(
                    status="answered",
                    primary=primary,
                    title=title,
                    message=message,
                    evidence=evidence,
                    scope=self.scope,
                    period=self.period,
                    uncertainty=uncertainty,
                    sources=self.sources,
                    calls=self.calls,
                    context=self.ctx,
                    layer=layer,
                    **kwargs,
                )
            )
        )

"""Search validated public source receipts independently of local acquisition storage."""

from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from backend.snapshot import Snapshot
from geomind.ingestion.catalog import RULES, Asset, Category, Register, Scope, load
from geomind.io import fingerprint


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    q: str = Field(default="", max_length=120)
    category: Category | None = None
    scope: Scope | None = None


class Page(Search):
    offset: int = Field(default=0, ge=0, le=100_000)
    limit: int = Field(default=10, ge=1, le=50)


class Summary(BaseModel):
    dataset: str
    id: str
    count: int
    providers: int
    categories: dict[str, int]
    scopes: dict[str, int]
    bytes: int


class Selection(BaseModel):
    registry: Summary
    query: Search
    scope_labels: dict[Scope, str]
    matched: int
    matched_bytes: int
    selection_id: str
    assets: list[Asset]


class Results(Selection):
    offset: int
    limit: int


def searchable(item: Asset) -> str:
    return " ".join(
        (
            item.category,
            item.name,
            item.provider,
            item.title,
            item.period,
            item.schema_version,
            item.license,
            item.spatial_resolution,
            item.temporal_resolution,
            item.sha256,
            *item.fields,
        )
    ).casefold()


class Index:
    def __init__(self, reg: Register):
        self.summary = Summary.model_validate(reg.summary())
        self.items = tuple(
            (entry, searchable(entry))
            for entry in sorted(
                reg.assets, key=lambda row: (row.category, row.title, row.period, row.name)
            )
        )

    def find(self, filters: Search) -> Selection:
        terms = filters.q.casefold().split()
        matched = [
            entry
            for entry, text in self.items
            if (filters.category is None or entry.category == filters.category)
            and (filters.scope is None or entry.scope == filters.scope)
            and all(term in text for term in terms)
        ]
        key = fingerprint({"register": self.summary.id, "assets": [a.name for a in matched]})
        return Selection(
            registry=self.summary,
            query=Search(q=filters.q, category=filters.category, scope=filters.scope),
            scope_labels=dict(RULES),
            matched=len(matched),
            matched_bytes=sum(a.bytes for a in matched),
            selection_id=key,
            assets=matched,
        )


def routes(data: Snapshot) -> APIRouter:
    api = APIRouter(tags=["Operations"], prefix="/datasets")

    @lru_cache(maxsize=1)
    def index() -> Index:
        try:
            return Index(load(data.path, data.meta))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise HTTPException(503, "Source register unavailable for this study") from exc

    @api.get("/registry")
    def registry(filters: Annotated[Page, Query()]) -> Results:
        """Search files, providers, fields and digests. Counts refer to the full selection."""
        selection = index().find(filters)
        visible = selection.assets[filters.offset : filters.offset + filters.limit]
        return Results(
            **selection.model_dump(exclude={"assets"}),
            assets=visible,
            limit=filters.limit,
            offset=filters.offset,
        )

    @api.get("/registry.json")
    def export(response: Response, filters: Annotated[Search, Query()]) -> Selection:
        """Download all matching public receipts in register order, independent of paging."""
        result = index().find(filters)
        name = f"geomind-sources-{result.selection_id}.json"
        response.headers["Content-Disposition"] = f'attachment; filename="{name}"'
        response.headers["Cache-Control"] = "private, no-cache"
        return result

    return api

"""Read-only orchestration. All state other than loaded releases travels with the request."""

import logging
from collections.abc import Callable
from functools import cached_property
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from backend.copilot.base import PROJECT, Analysis, Services, versioned
from backend.copilot.dispatch import dispatch
from backend.copilot.forecast import explain, forecast
from backend.copilot.history import hotspots, observation, spatial
from backend.copilot.imagery import imagery
from backend.copilot.places import accessibility, population, recommend, route
from backend.copilot.reviews import reviews
from backend.explain import Explainer
from backend.snapshot import Snapshot
from geomind.copilot.contracts import PRIMARY, Call, Chat, Decline, Intent, Result, Tool
from geomind.copilot.database import Unavailable
from geomind.copilot.geography import words
from geomind.copilot.language import definition, guard, normalize
from geomind.copilot.planner import plan
from geomind.copilot.provider import InferenceError, Provider, ProviderSettings
from geomind.copilot.retrieval import APPROVED, Retriever, Store

logger = logging.getLogger(__name__)
TOOLS: dict[Intent, Callable[[Analysis], Result]] = {
    Intent.STATS: observation,
    Intent.COMPARE: observation,
    Intent.REPORT: observation,
    Intent.MAP: observation,
    Intent.SPATIAL: spatial,
    Intent.HOTSPOTS: hotspots,
    Intent.FORECAST: forecast,
    Intent.EXPLAIN: explain,
    Intent.FLEET: dispatch,
    Intent.ROUTE: route,
    Intent.POPULATION: population,
    Intent.SITE: recommend,
    Intent.ACCESS: accessibility,
    Intent.IMAGERY: imagery,
    Intent.REVIEWS: reviews,
}
OPERATOR_ACTIONS = frozenset({Intent.FLEET, Intent.ROUTE, Intent.SITE, Intent.ACCESS})
EXAMPLES = (
    (Intent.FORECAST, "Which zones have the highest predicted demand?"),
    (Intent.COMPARE, "Compare transportation patterns in Brooklyn and Queens."),
    (Intent.FLEET, "Where should I position 100 additional vehicles?"),
    (Intent.SITE, "Find five suitable restaurant locations."),
    (Intent.ACCESS, "Which areas have insufficient hospital accessibility?"),
    (Intent.HOTSPOTS, "Show demand hotspots within a selected area."),
    (Intent.EXPLAIN, "Explain why the forecasting model predicted a spike."),
    (Intent.COMPARE, "Compare weekday and weekend transportation patterns."),
    (Intent.REPORT, "Generate a report for the selected neighbourhood."),
    (Intent.IMAGERY, "Explain how vegetation coverage changed over time."),
    (Intent.ROUTE, "Calculate driving time from Times Square to JFK."),
    (Intent.SPATIAL, "Which zone contains -73.985, 40.758?"),
    (Intent.REVIEWS, "Show pickup anomalies in Queens in July."),
    (Intent.POPULATION, "How many people live in the Bronx?"),
    (Intent.HELP, "What is NDVI?"),
)
SUGGESTIONS = tuple(q for _, q in EXAMPLES)


def examples(operator: bool) -> tuple[str, ...]:
    return tuple(q for action, q in EXAMPLES if operator or action not in OPERATOR_ACTIONS)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="GEOMIND_",
        env_file=".env",
        extra="ignore",
        frozen=True,
        hide_input_in_errors=True,
    )
    analytics_dsn: SecretStr | None = None
    copilot_store: Store = "numpy"


def guidance(a: Analysis, refs: list[dict], operator: bool) -> Result:
    subjects = [APPROVED[r["key"]] for r in refs if r["key"] in APPROVED]
    p = subjects[0] if subjects else APPROVED["overview"]
    a.period = "Documentation for the installed study"
    a.scope = "GeoMind AI · New York City study"
    a.cite(p.title, p.document, a.period, a.scope, a.version)
    if p.key != "overview":
        a.cite("GeoMind Copilot guide", PROJECT + "docs/COPILOT.md", a.period, a.scope, a.version)
    return a.answer(
        p.title,
        p.text,
        "metadata",
        "This is a definition of the method. A numeric answer requires a supported analytical question.",
        detail={"suggestions": examples(operator)},
    )


def refusal(
    status: Literal["clarify", "unsupported", "unavailable"],
    text: str,
    engine: str,
    steps: list[Call],
) -> Result:
    titles = {
        "clarify": "A little more detail",
        "unsupported": "Outside this study",
        "unavailable": "Analysis unavailable",
    }
    return versioned(
        Result(
            status=status,
            title=titles[status],
            message=text,
            evidence="unavailable",
            scope="No result",
            period="No result",
            uncertainty="No estimate was produced.",
            calls=steps,
            engine=engine,
        )
    )


class Restricted(Exception):
    """Apply the underlying application roles even for model-assisted planning."""


class Copilot:
    def __init__(
        self, services: Services, *, store: Store = "numpy", provider: Provider | None = None
    ):
        self.svc = services
        self.store = store
        self.provider = provider or Provider(ProviderSettings(mode="disabled"))

    @classmethod
    def configured(cls, data: Snapshot, explainer: Explainer | None = None) -> "Copilot":
        cfg = Settings()
        return cls(
            Services(data, cfg.analytics_dsn, explainer),
            store=cfg.copilot_store,
            provider=Provider(ProviderSettings()),
        )

    @cached_property
    def index(self) -> Retriever:
        return Retriever(self.svc.data.zones, self.store)

    def public(self, *, operator: bool = True) -> dict:
        return {
            "name": "GeoMind Copilot",
            "dataset": self.svc.data.meta["dataset"],
            "tools": [t.value for k, t in PRIMARY.items() if operator or k not in OPERATOR_ACTIONS],
            "analytics": self.svc.db.engine,
            "retrieval": self.store,
            "inference": self.provider.settings.public(),
            "suggestions": examples(operator),
            "notice": "Historical New York studies. All analytical values are computed by the tools. Follow-ups use the most recent successful scope.",
        }

    def answer(self, q: Chat, *, operator: bool = True) -> Result:
        steps: list[Call] = []
        engine = "deterministic"
        try:
            guard(normalize(q.message))
            if q.use_model and not operator:
                raise Restricted
            hits = self.index.rank(q.message)
            hints = self.index.suggestions(hits)
            guess = None
            # Do not send prior messages, selected IDs, documents, responses or row data to inference.
            if q.use_model:
                cfg = self.provider.settings
                try:
                    guess = self.provider.propose(
                        q.message, hints, q.previous.intent if q.previous else None
                    ).intent
                    engine = cfg.mode + " · " + cfg.model
                except InferenceError:
                    engine = "deterministic · model unavailable"
                steps.append(
                    Call(
                        tool=Tool.PROPOSE,
                        parameters={**cfg.public(), "candidates": hints},
                        outcome="Checked proposal " + str(guess)
                        if guess
                        else "No valid proposal. Continued in deterministic mode.",
                    )
                )
            try:
                ctx = plan(q, self.svc.geo, self.svc.data)
                if guess:
                    engine += " · agreed" if guess == ctx.intent else " · rule override"
            except Decline as exc:
                if exc.clarify or not isinstance(guess, Intent):
                    raise
                # Planning revalidates every invariant, including independent lexical support.
                ctx = plan(q, self.svc.geo, self.svc.data, guess)
                engine += " · model selected"
            if not operator and ctx.intent in OPERATOR_ACTIONS:
                raise Restricted
            refs = self.index.references(
                hits, ctx, definition(words(q.message)) if ctx.intent == Intent.HELP else None
            )
            steps.insert(
                0,
                Call(
                    tool=Tool.METADATA,
                    parameters=self.index.info(),
                    outcome="Retrieved " + ", ".join(r["key"] for r in refs),
                ),
            )
            a = Analysis(self.svc, ctx)
            result = (
                guidance(a, refs, operator) if ctx.intent == Intent.HELP else TOOLS[ctx.intent](a)
            )
            if not result.sources or not any(t.tool == PRIMARY[ctx.intent] for t in result.calls):
                raise Unavailable("Could not verify this result.")
            return versioned(
                result.model_copy(
                    update={"engine": engine, "references": refs, "calls": steps + result.calls}
                )
            )
        except Decline as exc:
            return refusal("clarify" if exc.clarify else "unsupported", str(exc), engine, steps)
        except Unavailable as exc:
            return refusal("unavailable", str(exc), engine, steps)
        except (
            OSError,
            ImportError,
            ValueError,
            KeyError,
            TypeError,
            RuntimeError,
            IndexError,
            OverflowError,
        ) as exc:
            # Log the exception class, never user text, server content or a connection string.
            logger.warning("Copilot study or runtime unavailable (%s)", type(exc).__name__)
            return refusal(
                "unavailable",
                "This operation could not verify its study or runtime. Retry or check the installed data and model components.",
                engine,
                steps,
            )

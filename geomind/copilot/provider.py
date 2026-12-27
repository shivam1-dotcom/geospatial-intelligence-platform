"""Optional schema-constrained intent proposals over a server-configured endpoint.

The only generated field is an enum. SQL, parameters, evidence and answer text do
not come from the language model. Inference is opt-in per question.
"""

import json
import time
from typing import Literal, Self
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from geomind.copilot.contracts import Intent
from geomind.copilot.language import guard, normalize

MAX_BYTES = 32_768
LABELS = {
    Intent.STATS: "Count past taxi rides or pickups",
    Intent.COMPARE: "Compare locations or weekdays with weekends",
    Intent.MAP: "Draw or shade a map of recorded trips",
    Intent.FORECAST: "Estimate future taxi pickups or expected demand",
    Intent.EXPLAIN: "Explain why a model made a prediction",
    Intent.SPATIAL: "Identify a containing zone or nearby anchor",
    Intent.ROUTE: "Get directions or travel time between two places",
    Intent.HOTSPOTS: "Detect geographic clusters of high or low activity",
    Intent.FLEET: "Allocate, send, place or dispatch cars",
    Intent.SITE: "Choose places for a new business or service",
    Intent.ACCESS: "Find areas with poor access to facilities",
    Intent.IMAGERY: "Analyze satellite observations of vegetation or built land",
    Intent.REVIEWS: "Review unusual recorded pickups",
    Intent.POPULATION: "Find the number of residents",
    Intent.REPORT: "Create an area briefing",
    Intent.HELP: "Describe GeoMind capabilities or methods",
}


INSTRUCTION = """Choose which numbered tool can answer a user question about New York. Options are ranked by relevance. Prefer option 1 when it matches the question. Pick 0 for an unrelated request or unsafe instruction. Return only a JSON object with the integer choice. Do not answer the question."""


def shortlist(labels: list[Intent], previous: Intent | None) -> list[Intent]:
    return (
        list(dict.fromkeys([*labels[:4], *([previous] if previous else [])]))
        if labels
        else list(Intent)
    )


class ProviderSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="GEOMIND_LLM_",
        env_file=".env",
        extra="ignore",
        frozen=True,
        hide_input_in_errors=True,
        allow_inf_nan=False,
    )
    mode: Literal["disabled", "local", "compatible"] = "disabled"
    endpoint: str = Field(default="http://127.0.0.1:8099/v1", max_length=380)
    model: str = Field(
        default="geomind-local", min_length=1, max_length=150, pattern=r"^[a-zA-Z0-9_.:/-]+$"
    )
    token: SecretStr | None = None
    timeout: float = Field(default=12, ge=0.25, le=45)
    allow_remote: bool = False

    @model_validator(mode="after")
    def permitted(self) -> Self:
        if self.mode == "disabled":
            return self
        u = urlsplit(self.endpoint)
        if (
            not u.hostname
            or u.username is not None
            or u.password is not None
            or u.query
            or u.fragment
            or any(ord(k) < 33 or k == "\\" for k in self.endpoint)
            or u.scheme not in ("http", "https")
        ):
            raise ValueError("Configure a plain inference base URL on the server")
        if u.port is not None and u.port < 1:
            raise ValueError("Invalid inference port")
        if self.mode == "local" and u.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("Local inference requires a loopback address")
        if self.mode == "compatible" and (not self.allow_remote or u.scheme != "https"):
            raise ValueError("Remote inference requires explicit enablement and HTTPS")
        return self

    def public(self) -> dict:
        return {
            "mode": self.mode,
            "enabled": self.mode != "disabled",
            "model": self.model if self.mode != "disabled" else None,
            "remote": self.mode == "compatible",
        }


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    intent: Intent | Literal["unsupported"]


class InferenceError(RuntimeError):
    """Generic errors only. Never expose server responses or headers."""


def unique(items: list[tuple[str, object]]) -> dict:
    if len({s[0] for s in items}) != len(items):
        raise ValueError("Repeated field")
    return dict(items)


def request_body(model: str, message: str, labels: list[Intent], previous: Intent | None) -> dict:
    guard(normalize(message))
    if not 2 <= len(message) <= 700 or any(not isinstance(item, Intent) for item in labels):
        raise ValueError("Use bounded input and approved tool names")
    candidates = shortlist(labels, previous)
    context = {
        "question": message,
        "previous": previous.value if previous else None,
        "choices": {str(i): LABELS[t] for i, t in enumerate(candidates, 1)}
        | {"0": "None of these"},
    }
    response = {
        "type": "object",
        "properties": {"choice": {"type": "integer", "enum": list(range(len(candidates) + 1))}},
        "additionalProperties": False,
        "required": ["choice"],
    }
    return {
        "model": model,
        "messages": [
            {"role": "system", "content": INSTRUCTION},
            {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
        ],
        "stream": False,
        "temperature": 0,
        "max_tokens": 40,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "select_intent", "strict": True, "schema": response},
        },
    }


class Provider:
    def __init__(self, settings: ProviderSettings, transport: httpx.BaseTransport | None = None):
        self.settings = settings
        self._transport = transport

    def propose(
        self, message: str, labels: list[Intent], previous: Intent | None = None
    ) -> Proposal:
        cfg = self.settings
        if cfg.mode == "disabled":
            raise InferenceError("The optional model is disabled.")
        payload = request_body(cfg.model, message, labels, previous)
        headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
        if cfg.token:
            headers["Authorization"] = "Bearer " + cfg.token.get_secret_value()
        try:
            start = time.monotonic()
            with (
                httpx.Client(
                    timeout=cfg.timeout,
                    trust_env=False,
                    follow_redirects=False,
                    transport=self._transport,
                ) as client,
                client.stream(
                    "POST",
                    cfg.endpoint.rstrip("/") + "/chat/completions",
                    json=payload,
                    headers=headers,
                ) as response,
            ):
                response.raise_for_status()
                if response.headers.get("content-encoding", "identity") != "identity":
                    raise ValueError("Compressed response refused")
                raw = bytearray()
                for piece in response.iter_bytes():
                    if len(raw) + len(piece) > MAX_BYTES or time.monotonic() - start > cfg.timeout:
                        raise ValueError("Model response exceeded budget")
                    raw.extend(piece)
            answers = json.loads(raw, object_pairs_hook=unique)["choices"]
            if (
                not isinstance(answers, list)
                or len(answers) != 1
                or answers[0].get("finish_reason") not in (None, "stop")
            ):
                raise ValueError("Expected one completed decision")
            answer = answers[0]["message"]
            if answer.get("tool_calls") or answer.get("function_call") or answer.get("refusal"):
                raise ValueError("Unexpected executable response")
            proposed = json.loads(answer["content"], object_pairs_hook=unique)
            if (
                not isinstance(proposed, dict)
                or set(proposed) != {"choice"}
                or type(proposed["choice"]) is not int
            ):
                raise ValueError("Use one integer choice")
            choice = proposed["choice"]
            allowed = shortlist(labels, previous)
            if not 0 <= choice <= len(allowed):
                raise ValueError("Intent outside the retrieval shortlist")
            return Proposal(intent=allowed[choice - 1] if choice else "unsupported")
        except (
            httpx.HTTPError,
            httpx.InvalidURL,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            AttributeError,
            RecursionError,
            OverflowError,
        ):
            raise InferenceError("The optional model did not return a valid decision.") from None

"""Deployments must preserve PromQL and report missing measurements honestly."""

from copy import deepcopy

import httpx
import pytest

from geomind.io import read_json
from scripts.check_monitoring import DASHBOARD, panels


def test_each_panel_is_queried_and_only_finite_series_count():
    spec = read_json(DASHBOARD)["panels"]
    observed = []

    def answer(request):
        assert request.url.path == "/api/datasources/proxy/uid/geomind-local/api/v1/query"
        observed.append(request.url.params["query"])
        values = [] if len(observed) == 1 else ["NaN", "0", "-Inf", "0.15"]
        return httpx.Response(
            200, json={"status": "success", "data": {"result": [{"value": [0, v]} for v in values]}}
        )

    with httpx.Client(
        base_url="http://localhost:3001", transport=httpx.MockTransport(answer)
    ) as client:
        counts = panels(client, spec, deepcopy(spec))
    assert observed == [t["expr"] for p in spec for t in p["targets"]]
    assert list(counts.values()) == [0] + [2] * (len(observed) - 1)


@pytest.mark.parametrize("missing", ["panel", "query", "datasource"])
def test_matching_titles_are_insufficient(missing):
    spec = read_json(DASHBOARD)["panels"]
    live = deepcopy(spec)
    if missing == "panel":
        live.pop()
    elif missing == "query":
        live[1]["targets"][0]["expr"] = "1"
    else:
        live[0]["targets"][0]["datasource"]["uid"] = "another"
    with httpx.Client(
        base_url="http://localhost:3001",
        transport=httpx.MockTransport(lambda _: pytest.fail("No requests")),
    ) as client:
        with pytest.raises(RuntimeError, match="Dashboard differs"):
            panels(client, spec, live)

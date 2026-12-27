from pathlib import Path

import httpx
import pytest

from geomind.io import read_json
from scripts.check_stack import local, march, task


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org:9000",
        "http://127.0.0.1:9000/api",
        "http://name@localhost:9000",
        "http://localhost:8000?debug=yes",
        "http://localhost:8080#context",
        "http://localhost:4000@other",
        "http://127.0.0.1",
        "http://localhost:8000.invalid",
        "http://localhost.example.org:9000",
    ],
)
def test_smoke_can_only_send_operator_requests_to_loopback(url):
    with pytest.raises(ValueError):
        local(url)
    assert local("http://127.0.0.1:8080/") == "http://127.0.0.1:8080"
    assert local("http://[::1]:8080") == "http://[::1]:8080"


def test_smoke_rejects_cross_origin_job_location():
    def answer(request):
        assert request.url.path == "/api/v1/jobs"
        return httpx.Response(202, headers={"Location": "https://example.org/result"})

    with httpx.Client(base_url="http://localhost:9000", transport=httpx.MockTransport(answer)) as c:
        with pytest.raises(RuntimeError, match="job URL"):
            task(c, 0, "release")


def test_smoke_calendar_checks_support_and_integrity():
    meta = read_json(Path("data/sample/nyc/snapshot.json"))
    assert march(230, meta) > 0
    meta["files"]["history.npz"] = "invalid"
    with pytest.raises(RuntimeError, match="checksum"):
        march(230, meta)

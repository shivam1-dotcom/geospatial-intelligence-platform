"""Pipe into the local API container's Python process to test internal authorization."""

from http.client import HTTPConnection
from pathlib import Path

KEYS = {"viewer": Path("/run/secrets/viewer"), "collector": Path("/run/geomind/metrics/token")}
CHECKS = (
    ("/metrics", None, 401),
    ("/metrics", "viewer", 403),
    ("/metrics", "collector", 200),
    ("/api/v1/context", "collector", 401),
    ("/api/v1/jobs", "viewer", 403),
    ("/api/v1/context", "viewer", 200),
)


def status(path: str, role: str | None) -> int:
    connection = HTTPConnection("127.0.0.1", 8000, timeout=20)
    headers: dict[str, str] = {}
    if role:
        headers["Authorization"] = "Bearer " + KEYS[role].read_text(encoding="ascii").strip()
    try:
        connection.request("GET", path, headers=headers)
        return connection.getresponse().status
    finally:
        connection.close()


def verify() -> None:
    for path, role, expected in CHECKS:
        actual = status(path, role)
        print(path, role or "anonymous", actual)
        if actual != expected:
            raise RuntimeError("Unexpected access result")


if __name__ == "__main__":
    verify()

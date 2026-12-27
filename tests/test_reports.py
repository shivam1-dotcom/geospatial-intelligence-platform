import json
from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from backend.api import create_app
from backend.core import Access
from geomind.cli import app


def test_reports_are_repeatable_and_match_selection(tmp_path: Path) -> None:
    with TestClient(create_app()) as client:
        data = client.app.state.data
        i = data.meta["default_index"]
        params = {
            "index": i,
            "ids": [230, 132],
            "simulate": True,
            "scenario": {"index": i, "vehicles": 1200, "reference_vehicles": 1500},
        }
        url = "/api/v1/reports/generate"
        first = client.post(url, json=params)
        assert first.status_code == 200
        report = first.json()
        assert first.content == client.post(url, json=params).content
        assert report["summary"]["pickups"] == sum(data.actual(i, 60)[data.keys(params["ids"])])
        assert report["citywide_fleet"]["comparison"]["reference"]["vehicles"] == 1500
        assert "solver_ms" not in first.text
        html = client.post(url + "?format=html", json=params)
        assert report["id"] in html.text and "Times Sq" in html.text
        assert "Citywide dispatch simulation" in html.text
        assert "<script" not in html.text
        for change in ({"model": "week"}, {"horizon": 30}, {"ids": [99, 99]}, {"scenario": None}):
            assert client.post(url, json=params | change).status_code == 422
        file = tmp_path / "saved.json"
        file.write_bytes(first.content)
        cli = CliRunner()
        args = ["report", "--request", str(file), "--output", str(tmp_path / "render.html")]
        result = cli.invoke(app, args)
        assert result.exit_code == 0, result.output
        assert (tmp_path / "render.html").read_text(encoding="utf-8") == html.text
        file.write_text(json.dumps(report | {"id": "changed"}))
        assert cli.invoke(app, args).exit_code != 0


def test_viewer_report_and_missing_forecast() -> None:
    token = "test-credential-long-enough"
    with TestClient(
        create_app(access=Access.model_validate({"viewer_key": token})),
        headers={"Authorization": "Bearer " + token},
    ) as c:
        url = "/api/v1/reports/generate"
        r = c.post(url, json={"index": 0}).json()
        assert r["summary"]["prediction"] is None and r["model_run"] is None
        assert c.post(url, json={"index": 0, "scenario": {"index": 0}}).status_code == 403

"""Use development phrases or hand-computed examples for the evaluator itself."""

from datetime import date
from pathlib import Path

import pytest

from backend.copilot.base import Services
from backend.copilot.engine import Copilot
from backend.copilot.report import render
from backend.snapshot import Snapshot
from benchmarks.copilot.__main__ import cases, verify
from benchmarks.copilot.reference import Reference
from benchmarks.copilot.road import solve
from benchmarks.copilot.score import assess, fields, summarize
from geomind.copilot.contracts import Chat
from geomind.copilot.queries import Question
from geomind.io import read_json


@pytest.fixture(scope="module")
def ref():
    return Reference()


def test_case_and_release_inputs():
    rows = cases()
    assert len(rows) == len({r["id"] for r in rows}) == len({r["message"] for r in rows}) == 88
    assert {r["intent"] for r in rows} >= {"forecast", "imagery", "help", "unsupported", "clarify"}
    locked = read_json(Path("reports/copilot-freeze.json"))
    assert set(verify(locked)) == set(locked["files"])
    with pytest.raises(ValueError, match="manifest"):
        verify(locked | {"id": "invalid"})


def test_independent_calendar_and_intersection(ref):
    days = ref.aggregate(date(2024, 3, 9), date(2024, 3, 12), [132, 138], "days")
    assert [r["observed"] for r in days] == [192, 184, 192]
    assert int(ref.daily.sum()) == 20254960
    point = ref.point(230)
    assert ref.spatial(point, [132, 230], True, None, 2)[0]["zone_id"] == 230
    a = ref.spatial(point, [132, 230], False, None, 2)
    assert a[0]["distance_m"] == 0 and a[1]["distance_m"] > 10000
    assert 0 < solve(point, ref.point(161), "time")["Drive time"] < 45


def test_missed_number_or_source_lowers_score(ref):
    data = Snapshot(Path("data/sample/nyc"))
    svc = Services(data)
    case = dict(
        id="dev",
        intent="statistics",
        area=[230],
        params=dict(first="2024-01-01", last="2024-01-31", breakdown="total"),
    )
    r = Copilot(svc).answer(Chat(message="Count pickups in Times Square in January"))
    reply = r.model_dump(mode="json") | {"report_html": render(r, data)}
    queries = []
    for op in ("zones", "total"):
        q = Question(
            group=op,
            zones=(230,),
            start=date(2024, 1, 1),
            stop=date(2024, 2, 1),
            dataset=ref.study["dataset"],
        )
        rows = svc.db.run(q).rows
        queries.append(ref.verify_statement(q.model_dump(), rows))
        assert queries[-1]["correct"]
        rows[0]["pickups"] += 1
        assert not ref.verify_statement(q.model_dump(), rows)["correct"]
    ok = assess(ref, case, reply, queries)
    assert ok["checks"]["all_required"]
    reply["metrics"][0]["value"] -= 1
    reply["sources"][0]["version"] = "irrelevant"
    bad = assess(ref, case, reply, queries)
    assert not bad["checks"]["sources"] and not bad["checks"]["numbers"]
    assert summarize([ok, bad])["metrics"]["all_required"]["fraction"] == 0.5
    assert not fields({"Point estimate": 1.0}, {"metrics": []})[0]["correct"]


def test_row_evidence_is_immutable_after_response_enrichment():
    from benchmarks.copilot.__main__ import snapshot_sql
    from geomind.copilot.database import Answer
    from geomind.copilot.queries import Statement

    original = Answer([dict(borough="Queens", pickups=12)], Statement("duckdb", "SELECT 1", ()))
    raw = snapshot_sql(original)
    original.rows[0]["weekday"] = {"daily": 4}
    assert raw.rows == [dict(borough="Queens", pickups=12)]

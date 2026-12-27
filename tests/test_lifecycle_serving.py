import json

import pyarrow.parquet as pq
import pytest

from geomind.forecasting.features import Features
from geomind.lifecycle.ledger import Ledger
from geomind.lifecycle.package import load_package, train_candidate
from geomind.lifecycle.serving import Predictor, catalog, export_catalog


@pytest.fixture
def publication(panel, tmp_path):
    folder = tmp_path / "ops"
    p = Features(panel)
    store = Ledger(folder)
    run = train_candidate(folder, p, 60, 80, 1)
    card, _ = load_package(folder, run["id"])
    store.record(
        run | dict(name="fixture", version=1, run_id="fixture-run", artifact_sha256=card["sha256"])
    )
    store.change(
        run["id"],
        action="promote",
        expected=0,
        actor="operator",
        reason="offline test",
        f=p,
        minutes=60,
    )
    export = tmp_path / "published"
    assert export_catalog(folder, export) == store.status()
    return export, p


def test_batch_and_online_agree_without_targets(publication, tmp_path):
    home, f = publication
    worker = Predictor(home, f, catalog(home))
    index = worker.first + 20
    row = worker.infer([index], [43, 7])
    full = worker.infer([index, index + 1])
    assert row["frames"][0]["forecast"] == [full["frames"][0]["forecast"][j] for j in (3, 0)]
    assert row["frames"][0]["observed_until_exclusive"] == f.panel.times[index - 1].isoformat()
    assert "actual" not in row["frames"][0] and row["historical"]
    output = tmp_path / "test.parquet"
    stats = worker.batch(output)
    table = pq.read_table(output)
    assert stats["rows"] == table.num_rows == (worker.stop - worker.first) * f.N
    assert table.schema.metadata[b"release"].decode() == row["id"]
    k = 20 * f.N
    assert table["issue"][k].as_py().isoformat() == f.panel.times[index].isoformat()
    for col in ("forecast", "lower", "upper"):
        assert table[col][k : k + 4].to_pylist() == full["frames"][0][col]
    f.panel.counts[index - 1 :] = 9999
    live = Predictor(home, Features(f.panel), catalog(home))
    assert live.infer([index], [43, 7]) == row
    assert live.infer([index + 1])["frames"][0]["forecast"] != full["frames"][1]["forecast"]


def test_limits_and_integrity(publication, tmp_path):
    home, f = publication
    worker = Predictor(home, f, catalog(home))
    for issues in (
        [],
        [worker.stop],
        [worker.first - 1],
        [worker.first] * 2,
        list(range(worker.first, worker.first + 97)),
    ):
        with pytest.raises(ValueError, match="issue"):
            worker.infer(issues)
    for ids in ([], [1], [43, 43]):
        with pytest.raises(ValueError, match="zone"):
            worker.infer([worker.first], ids)
    with pytest.raises(ValueError, match="never"):
        Predictor(home, f, catalog(home), "missing")
    with pytest.raises(ValueError, match="Parquet"):
        worker.batch(tmp_path / "test.txt")
    assert not list(home.rglob("*.sqlite"))
    path = home / "catalog.json"
    record = json.loads(path.read_text())
    record["state"]["generation"] = 999
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError, match="integrity"):
        catalog(home)

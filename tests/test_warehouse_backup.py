import json
import subprocess

import pytest

from scripts import warehouse_backup as run


@pytest.mark.parametrize(
    "db", ["geomind", "geomind_verify_", "analytics", "geomind_verify_bad-name"]
)
def test_recovery_never_targets_an_existing_production_name(tmp_path, db):
    with pytest.raises(ValueError, match="new geomind_verify_"):
        run.restore(tmp_path, db)


def test_recovery_stops_before_connecting_on_damaged_input(tmp_path, monkeypatch):
    data = tmp_path / "warehouse.dump"
    data.write_bytes(b"not an archive")
    with pytest.raises(ValueError, match="custom archive"):
        run.check_output(data)
    data.write_bytes(b"PGDMP-test")
    info = {
        "format": "geomind-pgdump-v1",
        "sha256": run.check_output(data),
        "bytes": 10,
        "analytics": dict(days={}, zones={}),
    }
    (tmp_path / "manifest.json").write_text(json.dumps(info))
    data.write_bytes(b"PGDMP-fake")
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: pytest.fail("Invalid archive reached the server")
    )
    with pytest.raises(ValueError, match="digest"):
        run.restore(tmp_path, "geomind_verify_000101")


def test_backup_refuses_overwrite_or_moving_view(tmp_path, monkeypatch):
    with pytest.raises(FileExistsError):
        run.backup(tmp_path)
    folder = tmp_path / "new"
    observations = iter(({"days": 1}, {"days": 2}))
    monkeypatch.setattr(run, "analytics", lambda _: next(observations))

    def dump(*a, stdout, **kw):
        stdout.write(b"PGDMP-test")

    monkeypatch.setattr(subprocess, "run", dump)
    with pytest.raises(RuntimeError, match="Pause writers"):
        run.backup(folder)
    assert not (folder / "manifest.json").exists()

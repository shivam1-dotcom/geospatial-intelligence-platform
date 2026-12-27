import json
from pathlib import Path

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from geomind.cli import app
from geomind.config import STUDIES, Settings, Study
from geomind.io import checksum, fingerprint, staged, write_json


def test_periods() -> None:
    assert STUDIES["full"].months == [f"2024-0{i}" for i in range(1, 7)]
    base = STUDIES["dev"].model_dump()
    assert STUDIES["dev"].months == ["2024-01"]
    for change in (
        {"zone_ids": [1, 1]},
        {"zone_ids": [264]},
        {"test": base["start"]},
        {"availability_lag_bins": -1},
    ):
        with pytest.raises(ValidationError):
            Study(**(base | change))
    with pytest.raises(ValidationError):
        Settings(memory_mb=2)


def test_atomic(tmp_path: Path) -> None:
    target = tmp_path / "folder" / "manifest.json"
    write_json(target, {"count": 1})
    digest = checksum(target)
    with pytest.raises(ValueError):
        with staged(target) as temp:
            temp.write_text("unfinished")
            raise ValueError
    assert checksum(target) == digest
    assert fingerprint({"a": 1, "b": 2}) == fingerprint({"b": 2, "a": 1})
    assert list(target.parent.iterdir()) == [target]


def test_init(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEOMIND_HOME", str(tmp_path))
    for _ in range(2):
        result = CliRunner().invoke(app, ["init"])
        assert result.exit_code == 0
        assert json.loads(result.stdout)["home"] == str(tmp_path)
    assert (tmp_path / "bronze").is_dir()

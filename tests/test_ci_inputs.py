"""Ensure a failed restore cannot overwrite a study or accept drifted TLC data."""

import hashlib
from pathlib import Path

import httpx
import pytest

from geomind.ingestion.tlc import trip_source
from scripts.ci_inputs import download, fresh


def test_restore_refuses_existing_research(tmp_path):
    home = tmp_path / "data"
    scratch = tmp_path / "runs/verification"
    (home / "sample").mkdir(parents=True)
    fresh(home, scratch)
    (home / "gold").mkdir()
    record = home / "gold" / "existing.json"
    record.write_text("preserve", encoding="utf8")
    with pytest.raises(FileExistsError):
        fresh(home, scratch)
    assert record.read_text(encoding="utf8") == "preserve"
    scratch.mkdir(parents=True)
    with pytest.raises(FileExistsError, match="previous verification"):
        fresh(home / "sample", scratch)


@pytest.mark.parametrize("received", [b"source", b"change", b"x", b"oversized"])
def test_pin_tlc_before_atomic_publication(tmp_path: Path, monkeypatch, received):
    source = trip_source("2024-01")
    reference = b"source"
    record = {"bytes": len(reference), "sha256": hashlib.sha256(reference).hexdigest()}
    path = tmp_path / source.name

    def respond(request):
        assert request.url == source.url and request.method == "GET"
        return httpx.Response(200, content=received)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr(httpx, "stream", client.stream)
        if received == reference:
            download(source, record, path)
            assert path.read_bytes() == reference
        else:
            with pytest.raises(ValueError, match="audited source"):
                download(source, record, path)
            assert list(tmp_path.iterdir()) == []

from pathlib import Path

import pytest

from geomind.io import checksum, read_json
from infra.gcp import candidate


@pytest.mark.parametrize("name", [".", "../other", "gs://bucket", "not a bucket", "a/b", "bad-"])
def test_reject_arbitrary_training_paths(name):
    with pytest.raises(ValueError, match="bucket"):
        candidate.output_folder(name)


def test_upload_marker_and_integrity_failure(tmp_path, monkeypatch):
    package = next(Path("models/operations/packages").iterdir())
    fake = tmp_path / "payload"
    fake.mkdir()
    for key in ("model.txt", "card.json"):
        (fake / key).write_bytes((package / key).read_bytes())
    (fake / "execution.json").write_text("{}")
    dest = tmp_path / "candidate"
    receipt = candidate.publish(fake, dest, {"id": package.name})
    assert not receipt["deployed"]
    port = dest / receipt["job"]
    assert receipt == read_json(port / "complete.json")
    for member, digest in receipt["files"].items():
        assert checksum(port / member) == digest
    monkeypatch.setattr(
        candidate, "checksum", lambda path: checksum(path) if path.parent == fake else "incorrect"
    )
    with pytest.raises(ValueError, match="read-back"):
        candidate.publish(fake, dest, {"id": package.name})
    assert len(list(dest.glob("*/complete.json"))) == 1

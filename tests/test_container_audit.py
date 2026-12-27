import base64
import hashlib
from importlib.metadata import PathDistribution

import pytest

from infra.containers import audit


def test_record_guard_detects_missing_or_damaged_code(tmp_path, monkeypatch):
    module = tmp_path / "sample.py"
    module.write_bytes(b"x=1\n")
    metadata = tmp_path / "sample-0.1.dist-info"
    metadata.mkdir()
    (metadata / "METADATA").write_text("Name: sample\nVersion: 0.1\n")
    token = (
        base64.urlsafe_b64encode(hashlib.sha256(module.read_bytes()).digest()).decode().rstrip("=")
    )
    (metadata / "RECORD").write_text(f"sample.py,sha256={token},4\nsample-0.1.dist-info/RECORD,,\n")
    monkeypatch.setattr(audit, "distributions", lambda: [PathDistribution(metadata)])
    assert audit.check() == {"packages": 1, "verified_files": 1}
    module.write_bytes(b"\0" * 4)
    with pytest.raises(RuntimeError, match="1 invalid"):
        audit.check()
    module.unlink()
    with pytest.raises(RuntimeError, match="unreadable"):
        audit.check()


def test_record_guard_does_not_succeed_on_an_empty_environment(monkeypatch):
    monkeypatch.setattr(audit, "distributions", lambda: [])
    with pytest.raises(RuntimeError, match="0 distributions"):
        audit.check()

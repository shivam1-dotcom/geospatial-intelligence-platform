import re

import pytest

from infra.containers.bootstrap import LENGTHS, initialize


def prepare(root):
    for key in LENGTHS:
        (root / key).parent.mkdir(exist_ok=True)
    initialize(root)
    return {key: (root / key).read_text() for key in LENGTHS}


def test_local_bootstrap_is_random_per_install_and_stable_across_restarts(tmp_path):
    before = prepare(tmp_path)
    assert prepare(tmp_path) == before
    assert len(set(before.values())) == len(before)
    other = tmp_path / "other"
    other.mkdir()
    assert not set(prepare(other).values()) & set(before.values())
    for key, size in LENGTHS.items():
        assert re.fullmatch(f"[0-9a-f]{{{size * 2}}}", before[key])
    assert (
        "requirepass " + before["broker/password"] in (tmp_path / "broker/redis.conf").read_text()
    )
    assert not (tmp_path / "broker/redis.new").exists()


def test_local_bootstrap_leaves_damaged_credential_untouched(tmp_path):
    prepare(tmp_path)
    reader = tmp_path / "reader/password"
    reader.chmod(0o600)
    reader.write_text("invalid")
    with pytest.raises(ValueError, match="Restore"):
        initialize(tmp_path)
    assert reader.read_text() == "invalid"

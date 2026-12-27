"""One-shot, offline credentials for a new local Compose project."""

import os
import re
import secrets
from pathlib import Path

ROOT = Path("/run/geomind")
# Separate named volumes keep the owner credential out of application processes.
LENGTHS = {
    "owner/password": 32,
    "reader/password": 32,
    "broker/password": 32,
    "metrics/token": 32,
    "objects/access": 9,
    "objects/secret": 24,
}


def initialize(root: Path) -> None:
    for key, size in LENGTHS.items():
        path = root / key
        if not path.is_file():
            # Atomic create without ever replacing a living deployment's key.
            with path.open("x", encoding="ascii") as dst:
                dst.write(secrets.token_hex(size))
        if not re.fullmatch(f"[0-9a-f]{{{2 * size}}}", path.read_text("ascii")):
            raise ValueError(f"Unexpected format for {key}. Restore its original volume.")
        path.chmod(0o444)
    redis = root / "broker/redis.conf"
    password = (root / "broker/password").read_text("ascii")
    content = (
        "bind 0.0.0.0\nprotected-mode yes\nappendonly yes\nappendfsync everysec\n"
        f"dir /data\nrequirepass {password}\nmaxmemory 128mb\nmaxmemory-policy noeviction\n"
    )
    if not redis.is_file() or redis.read_text("ascii") != content:
        temporary = redis.with_suffix(".new")
        temporary.write_text(content, encoding="ascii")
        temporary.chmod(0o444)
        temporary.replace(redis)


if __name__ == "__main__":
    os.umask(0o077)
    initialize(ROOT)

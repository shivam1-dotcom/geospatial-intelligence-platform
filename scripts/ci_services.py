"""Run a command with private, disposable integration services on this Docker host."""

from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

from infra.containers.bootstrap import LENGTHS

HOST = "127.0.0.1"
ROOT = Path(__file__).resolve().parents[1]
SERVICES = ("warehouse", "broker", "storage", "kafka")


def port_address(binding: str) -> str:
    host, sep, port = binding.strip().partition(":")
    if host != HOST or not sep or not port.isdecimal() or not 0 < int(port) < 65536:
        raise ValueError("Expected a single ephemeral loopback binding")
    return f"{host}:{port}"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        return int(sock.getsockname()[1])


class Stack:
    """Only the project generated here can be torn down by this instance."""

    def __init__(self) -> None:
        self.project = "geomindci" + secrets.token_hex(10)
        self.env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("GEOMIND_", "COMPOSE_", "AWS_", "PG"))
        }
        self.env["GEOMIND_KAFKA_PORT"] = str(free_port())

    def compose(self, *args: str, capture: bool = False) -> str:
        cmd = [
            "docker",
            "compose",
            "--env-file",
            os.devnull,
            "-p",
            self.project,
            "-f",
            "compose.yaml",
            "-f",
            "infra/containers/verify.yaml",
            "--profile",
            "kafka",
            *args,
        ]
        return (
            subprocess.run(
                cmd,
                cwd=ROOT,
                env=self.env,
                check=True,
                text=True,
                stdout=subprocess.PIPE if capture else None,
            ).stdout
            or ""
        )

    def endpoint(self, service: str, port: int) -> str:
        return port_address(self.compose("port", service, str(port), capture=True))

    def settings(self) -> dict[str, str]:
        # The bootstrap image reads only one-use keys from this project's own volumes.
        script = (
            "import json,pathlib; root=pathlib.Path('/run/geomind');"
            f"print(json.dumps({{k:(root/k).read_text() for k in {list(LENGTHS)!r}}}))"
        )
        keys = json.loads(
            self.compose(
                "run",
                "--rm",
                "--no-deps",
                "-T",
                "credentials",
                "python",
                "-B",
                "-c",
                script,
                capture=True,
            )
        )
        for key, size in LENGTHS.items():
            value = keys[key]
            if len(value) != size * 2 or any(c not in "abcdef0123456789" for c in value):
                raise ValueError("Unexpected bootstrap credential format")
            if os.environ.get("GITHUB_ACTIONS") == "true":
                print("::add-mask::" + value, flush=True)
        pg = self.endpoint("warehouse", 5432)
        redis = self.endpoint("broker", 6379)
        return {
            "GEOMIND_DSN": f"postgresql://geomind:{keys['owner/password']}@{pg}/geomind",
            "GEOMIND_TEST_ANALYTICS_DSN": f"postgresql://geomind_reader:{keys['reader/password']}@{pg}/geomind",
            "GEOMIND_VERIFY_WAREHOUSE": "1",
            "GEOMIND_TEST_REDIS": f"redis://:{keys['broker/password']}@{redis}/0",
            "GEOMIND_TEST_S3": "http://" + self.endpoint("storage", 8333),
            "GEOMIND_TEST_BUCKET": "geomind-local",
            "GEOMIND_KAFKA_BOOTSTRAP": self.endpoint("kafka", 19092),
            "GEOMIND_TEST_KAFKA": "1",
            "AWS_ACCESS_KEY_ID": keys["objects/access"],
            "AWS_SECRET_ACCESS_KEY": keys["objects/secret"],
            "AWS_EC2_METADATA_DISABLED": "true",
            "AWS_DEFAULT_REGION": "us-east-1",
        }

    def run(self, command: list[str]) -> int:
        if not command:
            raise ValueError("Supply a test command")
        if os.environ.get("DOCKER_HOST", "").startswith(("tcp:", "ssh:")):
            raise ValueError("Run this check on the Docker host")
        print("Starting isolated CI project", self.project, flush=True)
        try:
            self.compose("up", "--wait", "--wait-timeout", "300", "--no-build", "-d", *SERVICES)
            self.compose("ps", "--format", "{{.Service}} {{.Health}}", *SERVICES)
            env = self.env | self.settings()
            subprocess.run(
                [sys.executable, "-m", "scripts.ci_services", "--seed"],
                env=env,
                cwd=ROOT,
                check=True,
            )
            return subprocess.run(command, env=env, cwd=ROOT).returncode
        finally:
            self.compose("down", "--volumes", "--timeout", "60")


def seed() -> None:
    """Create both warehouse datasets before any reader, schema or idempotency test."""
    import psycopg
    from psycopg.conninfo import conninfo_to_dict
    from pydantic import SecretStr
    from redis import Redis

    from backend.jobs.artifacts import Artifacts
    from geomind.config import Settings
    from geomind.copilot.database import verify_reader
    from geomind.copilot.reader import provision
    from geomind.lake.release import seed as seed_bundle
    from geomind.lake.warehouse import connect, load, migrate

    reader = os.environ["GEOMIND_TEST_ANALYTICS_DSN"]
    if any(
        conninfo_to_dict(url).get("host") != HOST for url in (reader, os.environ["GEOMIND_DSN"])
    ):
        raise ValueError("Only loopback databases may be used")
    if os.environ["GEOMIND_VERIFY_WAREHOUSE"] != "1":
        raise ValueError("Expected a disposable test database")
    with connect() as db:
        if db.execute("SELECT to_regnamespace('geo')").fetchone() != (None,):
            raise RuntimeError("Expected a fresh warehouse")
    migrate()
    snapshot = seed_bundle(Path("data/sample/nyc"))
    cfg = Settings(profile="dev")
    cfg.init()
    dev = load(cfg)
    with connect() as db:
        provision(db, SecretStr(conninfo_to_dict(reader)["password"]))
    with psycopg.connect(reader) as db:
        verify_reader(db)
    print("Seeded release and development study", snapshot["dataset"], dev["dataset"], flush=True)
    queue = Redis.from_url(
        os.environ["GEOMIND_TEST_REDIS"], socket_timeout=4, socket_connect_timeout=4
    )
    objects = Artifacts(
        Path("runs/ci/objects"), os.environ["GEOMIND_TEST_BUCKET"], os.environ["GEOMIND_TEST_S3"]
    )
    for attempt in range(30):
        try:
            if queue.ping():
                objects.client.head_bucket(Bucket=objects.bucket)
                return
        except Exception as exc:
            if attempt == 29:
                raise RuntimeError(f"Test storage unavailable ({type(exc).__name__})") from None
        time.sleep(2)
    raise TimeoutError("Test services never became ready")


if __name__ == "__main__":
    if sys.argv[1:] == ["--seed"]:
        seed()
    elif (ROOT / ".env").exists():
        raise SystemExit("Use a clean checkout without a project .env")
    else:
        raise SystemExit(Stack().run(sys.argv[1:]))

"""Read mounted credentials without putting secret values into Compose or argv."""

import json
import os
import sys
import time
from pathlib import Path
from typing import Literal

from infra.containers.bootstrap import ROOT


def read(key: str) -> str:
    return (ROOT / key).read_text(encoding="ascii").strip()


def reader_dsn() -> str:
    from psycopg.conninfo import make_conninfo

    return make_conninfo(
        host="warehouse",
        dbname="geomind",
        user="geomind_reader",
        password=read("reader/password"),
        connect_timeout=5,
    )


def prepare() -> None:
    import psycopg
    from pydantic import SecretStr

    from geomind.copilot.database import verify_reader
    from geomind.copilot.reader import ROLE, provision
    from geomind.lake.release import seed
    from geomind.lake.warehouse import connect, migrate

    os.environ.update(
        PGHOST="warehouse",
        PGUSER="geomind",
        PGDATABASE="geomind",
        PGPASSWORD=read("owner/password"),
    )
    applied = migrate()
    snapshot = seed(Path("data/sample/nyc"))
    with connect() as db:
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (ROLE,)).fetchone():
            provision(db, SecretStr(read("reader/password")))
    with psycopg.connect(reader_dsn()) as db:
        verify_reader(db)
        rows = db.execute(
            "SELECT count(*),sum(recorded) FROM geo.analytics_days WHERE dataset_id=%s",
            (snapshot["dataset"],),
        ).fetchone()
        if rows != (snapshot["zone_days"], snapshot["pickups"]):
            raise RuntimeError("Reader validation failed")
    print(json.dumps(dict(migrations=applied, snapshot=snapshot, reader_verified=True)))


def connect_services() -> None:
    os.environ.update(
        GEOMIND_REDIS_URL="redis://:" + read("broker/password") + "@broker:6379/0",
        GEOMIND_S3_ENDPOINT="http://storage:8333",
        GEOMIND_S3_BUCKET="geomind-local",
        AWS_DEFAULT_REGION="us-east-1",
        AWS_ACCESS_KEY_ID=read("objects/access"),
        AWS_SECRET_ACCESS_KEY=read("objects/secret"),
        AWS_EC2_METADATA_DISABLED="true",
    )


def verify() -> None:
    from redis import Redis

    from backend.jobs.artifacts import Artifacts

    connect_services()
    db = Redis.from_url(os.environ["GEOMIND_REDIS_URL"], socket_timeout=4, socket_connect_timeout=4)
    store = Artifacts(
        Path("/tmp"), os.environ["GEOMIND_S3_BUCKET"], os.environ["GEOMIND_S3_ENDPOINT"]
    )
    for attempt in range(30):
        try:
            if db.ping():
                store.client.head_bucket(Bucket=store.bucket)
                print(json.dumps({"redis": "ready", "bucket": "ready"}))
                return
        except Exception as exc:
            if attempt == 29:
                raise RuntimeError(f"Service check failed ({type(exc).__name__})") from None
        time.sleep(2)
    raise RuntimeError("Service readiness time limit exceeded")


def run(target: Literal["api", "worker"]) -> None:
    connect_services()
    if target == "api":
        os.environ["GEOMIND_ANALYTICS_DSN"] = reader_dsn()
        os.environ["GEOMIND_METRICS_KEY"] = read("metrics/token")
        for role in ("viewer", "operator"):
            key = Path("/run/secrets") / role
            if key.is_file():
                os.environ[f"GEOMIND_{role.upper()}_KEY"] = key.read_text(encoding="utf-8").strip()
        cmd = ["-m", "geomind.cli", "serve", "--host", "0.0.0.0", "--port", "8000"]
    else:
        cmd = ["-m", "backend.worker", *sys.argv[2:]]
    os.execv(sys.executable, [sys.executable, *cmd])


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["prepare"]:
            prepare()
        case ["verify"]:
            verify()
        case ["api"]:
            run("api")
        case ["worker", *_]:
            run("worker")
        case _:
            raise SystemExit("Choose prepare, verify, api or worker")

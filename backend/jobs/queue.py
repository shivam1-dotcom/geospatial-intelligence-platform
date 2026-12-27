"""Lease-based delivery. Workers must hold the current revision to commit results."""

import hashlib
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from time import time as timestamp
from typing import Any, Literal, Protocol
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

State = Literal["queued", "running", "succeeded", "failed", "cancelled"]
Kind = Literal["forecast", "simulation", "report"]
LIMIT = 3


class Result(BaseModel):
    sha256: str = Field(pattern="^[a-f0-9]{64}$")
    bytes: int = Field(ge=0, le=16_777_216)


class Summary(BaseModel):
    id: str
    kind: Kind
    dataset: str
    status: State
    attempts: int
    created: float
    updated: float
    next_at: float | None = None
    error: str | None = None
    result: Result | None = None


class Job(Summary):
    model_config = ConfigDict(extra="forbid")
    payload: dict
    revision: str

    def summary(self) -> Summary:
        return Summary.model_validate(self.model_dump())


class Store(Protocol):
    def read(self, key: str) -> Job | None: ...
    def swap(self, revision: str | None, job: Job) -> bool: ...
    def pending(self, now: float) -> list[str]: ...
    def recent(self, offset: int, limit: int) -> list[Job]: ...


class SQLiteStore:
    def __init__(self, db: Path):
        self.db = db
        db.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as conn:
            conn.executescript("""
            CREATE TABLE IF NOT EXISTS jobs(
             id TEXT PRIMARY KEY, revision TEXT NOT NULL, created REAL NOT NULL,
             next_at REAL, body TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS job_queue ON jobs(next_at,id);
            CREATE INDEX IF NOT EXISTS job_recency ON jobs(created,id);
            """)

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db, timeout=10)

    def read(self, key: str) -> Job | None:
        with closing(self.connect()) as db:
            row = db.execute("SELECT body FROM jobs WHERE id=?", (key,)).fetchone()
        return Job.model_validate_json(row[0]) if row else None

    def swap(self, revision: str | None, job: Job) -> bool:
        record = (job.revision, job.created, job.next_at, job.model_dump_json(), job.id)
        with closing(self.connect()) as db, db:
            if revision is None:
                op = db.execute(
                    "INSERT INTO jobs(revision,created,next_at,body,id) VALUES(?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
                    record,
                )
            else:
                op = db.execute(
                    "UPDATE jobs SET revision=?,created=?,next_at=?,body=? WHERE id=? AND revision=?",
                    (*record, revision),
                )
            return op.rowcount == 1

    def pending(self, now: float) -> list[str]:
        with closing(self.connect()) as db:
            return [
                r[0]
                for r in db.execute(
                    "SELECT id FROM jobs WHERE next_at<=? ORDER BY next_at,id LIMIT 32", (now,)
                )
            ]

    def recent(self, offset: int, limit: int) -> list[Job]:
        with closing(self.connect()) as db:
            return [
                Job.model_validate_json(r[0])
                for r in db.execute(
                    "SELECT body FROM jobs ORDER BY created DESC,id DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                )
            ]


class RedisStore:
    """Update an individual record and its two indexes in a single Redis operation."""

    SWAP = """
    local v = redis.call('HGET',KEYS[1],'revision')
    if (v or '') ~= ARGV[1] then return 0 end
    redis.call('HSET',KEYS[1],'revision',ARGV[2],'body',ARGV[3])
    redis.call('ZADD',KEYS[2],ARGV[4],ARGV[5])
    if ARGV[6] == '' then redis.call('ZREM',KEYS[3],ARGV[5])
    else redis.call('ZADD',KEYS[3],ARGV[6],ARGV[5]) end
    return 1
    """

    def __init__(self, url: str, namespace: str):
        from redis import Redis

        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", namespace):
            raise ValueError("Use a simple Redis namespace")
        self.prefix = "{geomind-" + namespace + "}:"
        self.redis: Any = Redis.from_url(
            url, decode_responses=True, socket_timeout=5, socket_connect_timeout=3
        )

    def read(self, key: str) -> Job | None:
        data = self.redis.hget(self.prefix + key, "body")
        return Job.model_validate_json(data) if data else None

    def swap(self, revision: str | None, job: Job) -> bool:
        return bool(
            self.redis.eval(
                self.SWAP,
                3,
                self.prefix + job.id,
                self.prefix + "recent",
                self.prefix + "pending",
                revision or "",
                job.revision,
                job.model_dump_json(),
                job.created,
                job.id,
                "" if job.next_at is None else job.next_at,
            )
        )

    def pending(self, now: float) -> list[str]:
        return self.redis.zrangebyscore(self.prefix + "pending", "-inf", now, start=0, num=32)

    def recent(self, offset: int, limit: int) -> list[Job]:
        keys = self.redis.zrevrange(self.prefix + "recent", offset, offset + limit - 1)
        with self.redis.pipeline(transaction=False) as pipe:
            for key in keys:
                pipe.hget(self.prefix + key, "body")
            return [Job.model_validate_json(data) for data in pipe.execute() if data]


def identity(kind: Kind, dataset: str, payload: dict) -> str:
    content = json.dumps(
        [1, kind, dataset, payload], allow_nan=False, sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(content.encode()).hexdigest()


class Conflict(Exception):
    """Optimistic update rejected or an invalid lifecycle action was requested."""


class Queue:
    def __init__(self, store: Store, lease_seconds: int = 180):
        if lease_seconds < 1:
            raise ValueError("A lease must be positive")
        self.store = store
        self.lease = lease_seconds

    def submit(self, kind: Kind, dataset: str, payload: dict) -> Job:
        now = timestamp()
        key = identity(kind, dataset, payload)
        task = Job(
            id=key,
            kind=kind,
            payload=payload,
            dataset=dataset,
            attempts=0,
            status="queued",
            created=now,
            updated=now,
            next_at=now,
            revision=uuid4().hex,
        )
        if self.store.swap(None, task):
            return task
        return self.get(key)

    def get(self, key: str) -> Job:
        if not re.fullmatch("[0-9a-f]{64}", key):
            raise KeyError(key)
        task = self.store.read(key)
        if not task:
            raise KeyError(key)
        if task.id != key or key != identity(task.kind, task.dataset, task.payload):
            raise ValueError("Job integrity failure")
        return task

    def change(self, old: Job, **updates: Any) -> Job:
        next_job = old.model_copy(update=dict(updated=timestamp(), revision=uuid4().hex, **updates))
        if not self.store.swap(old.revision, next_job):
            raise Conflict("The job changed. Refresh its status.")
        return next_job

    def claim(self) -> Job | None:
        now = timestamp()
        for key in self.store.pending(now):
            try:
                job = self.get(key)
                if (
                    job.status not in ("queued", "running")
                    or job.next_at is None
                    or job.next_at > now
                ):
                    continue
                if job.attempts >= LIMIT:
                    self.change(job, status="failed", error="Worker lease expired", next_at=None)
                    continue
                return self.change(
                    job,
                    status="running",
                    next_at=now + self.lease,
                    attempts=job.attempts + 1,
                    error=None,
                )
            except Conflict:
                continue
        return None

    def control(self, key: str, action: Literal["cancel", "retry"]) -> Job:
        job = self.get(key)
        if action == "cancel" and job.status in ("queued", "running"):
            return self.change(job, status="cancelled", next_at=None, error=None)
        if action == "retry" and job.status in ("failed", "cancelled"):
            return self.change(job, status="queued", attempts=0, next_at=timestamp(), error=None)
        raise Conflict(f"Cannot {action} a {job.status} job")

    def finish(
        self, job: Job, result: Result | None, error: str | None = None, transient: bool = False
    ) -> Job:
        if job.status != "running" or job.next_at is None or job.next_at <= timestamp():
            raise Conflict("Lease expired")
        if result is not None:
            return self.change(job, status="succeeded", result=result, next_at=None)
        retry = transient and job.attempts < LIMIT
        return self.change(
            job,
            status="queued" if retry else "failed",
            error=error or "Worker failed",
            next_at=timestamp() + 2**job.attempts if retry else None,
        )

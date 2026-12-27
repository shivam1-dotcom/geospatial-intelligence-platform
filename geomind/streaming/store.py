"""An append-only local broker and transactional consumer shared with Kafka."""

import hashlib
import re
import sqlite3
import time
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import batched, pairwise
from pathlib import Path
from typing import Literal, Self

from geomind.streaming.events import WINDOW, Event, parse, unix_us

NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,119}")
MAX_BATCH = 1000
MICRO = 1000000
SCHEMA = """
CREATE TABLE IF NOT EXISTS log(
  seq INTEGER PRIMARY KEY AUTOINCREMENT,topic TEXT NOT NULL, body BLOB NOT NULL
);
CREATE INDEX IF NOT EXISTS by_topic ON log(topic,seq);
CREATE TABLE IF NOT EXISTS consumers(
  reader TEXT PRIMARY KEY, lateness_s INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS offsets(
  reader TEXT, channel TEXT, position INTEGER NOT NULL,
  accepted INTEGER NOT NULL DEFAULT 0, duplicate INTEGER NOT NULL DEFAULT 0,
  late INTEGER NOT NULL DEFAULT 0, invalid INTEGER NOT NULL DEFAULT 0,
  conflict INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(reader,channel)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS identities(
  reader TEXT, identity TEXT, checksum TEXT NOT NULL, PRIMARY KEY(reader,identity)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS quarantine(
  reader TEXT,channel TEXT,position INTEGER,reason TEXT NOT NULL, checksum TEXT NOT NULL,
  PRIMARY KEY(reader,channel,position)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS watermarks(
  reader TEXT,channel TEXT,study TEXT,source TEXT,kind TEXT, watermark INTEGER NOT NULL,
  PRIMARY KEY(reader,channel,study,source,kind)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS windows(
  reader TEXT,channel TEXT,study TEXT,source TEXT,kind TEXT,
  start INTEGER, subject TEXT, measure TEXT,
  events INTEGER NOT NULL, amount REAL NOT NULL,
  PRIMARY KEY(reader,channel,study,source,kind,start,subject,measure)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS latest(
  reader TEXT,channel TEXT,study TEXT,source TEXT,kind TEXT,
  subject TEXT,measure TEXT, occurred INTEGER,identity TEXT, body BLOB NOT NULL,
  PRIMARY KEY(reader,channel,study,source,kind,subject,measure)
) WITHOUT ROWID;
"""
COUNTS = ("accepted", "duplicate", "late", "invalid", "conflict")


def check_name(text: str) -> None:
    if not NAME.fullmatch(text):
        raise ValueError(
            "Use a short topic or consumer name with letters, digits, periods, underscores or hyphens"
        )


@dataclass(frozen=True)
class Channel:
    topic: str
    transport: Literal["local", "kafka"] = "local"
    partition: int = 0

    def __post_init__(self) -> None:
        check_name(self.topic)
        if (
            self.transport not in ("local", "kafka")
            or self.partition < 0
            or (self.transport == "local" and self.partition)
        ):
            raise ValueError("Invalid transport or partition")

    @property
    def key(self) -> str:
        return f"{self.transport}:{self.topic}:{self.partition}"


@dataclass(frozen=True)
class Delivery:
    offset: int
    body: bytes


class Retryable(Exception):
    """A transient failure at the sink before committing local state."""


class Store:
    """Use one connection per worker. Concurrent writers serialize at BEGIN IMMEDIATE."""

    def __init__(self, path: Path | str = ":memory:"):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, isolation_level=None, timeout=2.0)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(SCHEMA)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        self.db.close()

    @contextmanager
    def transaction(self) -> Iterator[None]:
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def publish(self, topic: str, events: Iterable[Event | bytes]) -> int:
        """Append in bounded transactions. Later redelivery is safe for the same consumer."""
        check_name(topic)
        n = 0
        for chunk in batched(events, MAX_BATCH):
            items = [(topic, e if isinstance(e, bytes) else e.wire()) for e in chunk]
            if any(len(payload) > 65536 for _, payload in items):
                raise ValueError("Log payload is too large")
            with self.transaction():
                self.db.executemany("INSERT INTO log(topic,body) VALUES(?,?)", items)
            n += len(items)
        return n

    def consumer(self, name: str, *, lateness_s: int = 1800) -> "Consumer":
        return Consumer(self, name, lateness_s)


class Consumer:
    def __init__(self, store: Store, name: str, lateness_s: int = 1800):
        check_name(name)
        if not 0 <= lateness_s <= 7 * 86400:
            raise ValueError("Choose lateness between zero and one week in seconds")
        self.store, self.name, self.lateness = store, name, lateness_s
        with store.transaction():
            store.db.execute("INSERT OR IGNORE INTO consumers VALUES(?,?)", (name, lateness_s))
            current = store.db.execute(
                "SELECT lateness_s FROM consumers WHERE reader=?", (name,)
            ).fetchone()
            if current["lateness_s"] != lateness_s:
                raise ValueError("Changing lateness requires a fresh consumer identity")

    def checkpoint(self, channel: Channel) -> int:
        row = self.store.db.execute(
            "SELECT position FROM offsets WHERE reader=? AND channel=?", (self.name, channel.key)
        ).fetchone()
        return row[0] if row else -1

    def pending(self, topic: str, limit: int = 500) -> list[Delivery]:
        if not 1 <= limit <= MAX_BATCH:
            raise ValueError("Unsupported batch size")
        last = self.checkpoint(Channel(topic))
        return [
            Delivery(*row)
            for row in self.store.db.execute(
                "SELECT seq,body FROM log WHERE topic=? AND seq>? ORDER BY seq LIMIT ?",
                (topic, last, limit),
            )
        ]

    def drain(self, topic: str, batch_size: int = 500) -> dict[str, int]:
        totals: Counter[str] = Counter()
        while rows := self.pending(topic, batch_size):
            totals.update(self.apply(Channel(topic), rows))
        return dict(totals)

    def apply(
        self,
        channel: Channel,
        batch: Sequence[Delivery],
        *,
        attempts: int = 3,
        before_commit: Callable[[], None] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> dict[str, int]:
        """One ordered partition batch. Broker offsets need not be contiguous."""
        if not 1 <= len(batch) <= MAX_BATCH or not 1 <= attempts <= 8:
            raise ValueError("Invalid batch size or retry budget")
        if batch[0].offset < 0 or any(a.offset >= b.offset for a, b in pairwise(batch)):
            raise ValueError("Expected strictly increasing offsets in one partition")
        for attempt in range(attempts):
            try:
                with self.store.transaction():
                    result = self._batch(channel, batch)
                    if before_commit:
                        before_commit()
                return result | {"retries": attempt}
            except (Retryable, sqlite3.OperationalError) as exc:
                if isinstance(exc, sqlite3.OperationalError) and getattr(
                    exc, "sqlite_errorcode", None
                ) not in (
                    sqlite3.SQLITE_BUSY,
                    sqlite3.SQLITE_LOCKED,
                ):
                    raise
                if attempt + 1 == attempts:
                    raise
                sleep(0.025 * 2**attempt)
        raise RuntimeError("Exhausted consumer retries")

    def _batch(self, channel: Channel, batch: Sequence[Delivery]) -> dict[str, int]:
        db = self.store.db
        checkpoint = self.checkpoint(channel)
        counts: Counter[str] = Counter()
        for item in batch:
            if item.offset <= checkpoint:
                counts["recovered"] += 1
                continue
            status = self._consume(channel, item.body)
            counts[status] += 1
            if status in {"invalid", "conflict", "late"}:
                db.execute(
                    "INSERT INTO quarantine VALUES(?,?,?,?,?)",
                    (
                        self.name,
                        channel.key,
                        item.offset,
                        status,
                        hashlib.sha256(item.body).hexdigest(),
                    ),
                )
        if batch[-1].offset > checkpoint:
            db.execute(
                """INSERT INTO offsets VALUES(?,?,?,?,?,?,?,?)
                  ON CONFLICT(reader,channel) DO UPDATE SET
                  position=excluded.position,accepted=accepted+excluded.accepted,
                  duplicate=duplicate+excluded.duplicate,late=late+excluded.late,
                  invalid=invalid+excluded.invalid,conflict=conflict+excluded.conflict""",
                (self.name, channel.key, batch[-1].offset, *(counts[k] for k in COUNTS)),
            )
        return dict(counts)

    def _consume(self, channel: Channel, body: bytes) -> str:
        try:
            event = parse(body)
        except (ValueError, OverflowError):
            return "invalid"
        db = self.store.db
        key = event.identity()
        canonical = event.wire()
        digest = hashlib.sha256(canonical).hexdigest()
        old = db.execute(
            "SELECT checksum FROM identities WHERE reader=? AND identity=?", (self.name, key)
        ).fetchone()
        if old:
            return "duplicate" if old[0] == digest else "conflict"
        db.execute("INSERT INTO identities VALUES(?,?,?)", (self.name, key, digest))
        scope = (self.name, channel.key, event.study, event.source, event.data.kind)
        ts = unix_us(event.occurred_at)
        candidate = ts - self.lateness * MICRO
        watermark = db.execute(
            """INSERT INTO watermarks VALUES(?,?,?,?,?,?)
            ON CONFLICT DO UPDATE SET watermark=max(watermark,excluded.watermark)
            RETURNING watermark""",
            (*scope, candidate),
        ).fetchone()[0]
        if (event.window + WINDOW) * MICRO <= watermark:
            return "late"
        subject, measure, value = event.measurement()
        db.execute(
            """INSERT INTO windows VALUES(?,?,?,?,?,?,?,?,1,?)
            ON CONFLICT DO UPDATE SET events=events+1,amount=amount+excluded.amount""",
            (*scope, event.window, subject, measure, value),
        )
        db.execute(
            """INSERT INTO latest VALUES(?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT DO UPDATE SET occurred=excluded.occurred,identity=excluded.identity,body=excluded.body
            WHERE (excluded.occurred,excluded.identity)>(occurred,identity)""",
            (*scope, subject, measure, ts, key, canonical),
        )
        return "accepted"

    def seal(self, channel: Channel, until: datetime) -> int:
        """Explicit event-time boundary for a completed bounded replay, never wall time."""
        if until.tzinfo is None:
            raise ValueError("Use an aware UTC boundary")
        with self.store.transaction():
            return self.store.db.execute(
                "UPDATE watermarks SET watermark=max(watermark,?) WHERE reader=? AND channel=?",
                (unix_us(until), self.name, channel.key),
            ).rowcount

    def status(self) -> list[dict]:
        return [
            dict(r)
            for r in self.store.db.execute(
                "SELECT * FROM offsets WHERE reader=? ORDER BY channel", (self.name,)
            )
        ]

    def intervals(
        self, *, kind: str | None = None, limit: int = 500, offset: int = 0
    ) -> list[dict]:
        if not 1 <= limit <= 10000 or offset < 0:
            raise ValueError("Invalid bounds")
        items = self.store.db.execute(
            """SELECT w.*,m.watermark
             FROM windows w JOIN watermarks m USING(reader,channel,study,source,kind)
             WHERE w.reader=? AND (? IS NULL OR w.kind=?)
             ORDER BY start,channel,study,source,kind,subject,measure LIMIT ? OFFSET ?""",
            (self.name, kind, kind, limit, offset),
        )
        result = []
        for row in items:
            item = dict(row)
            item["closed"] = (item["start"] + WINDOW) * MICRO <= item["watermark"]
            item["start"] = datetime.fromtimestamp(item["start"], UTC).isoformat()
            item["watermark"] = datetime.fromtimestamp(item["watermark"] / MICRO, UTC).isoformat()
            result.append(item)
        return result

    def last(self, channel: Channel, event: Event) -> Event | None:
        subject, metric, _ = event.measurement()
        row = self.store.db.execute(
            """SELECT body FROM latest WHERE reader=? AND channel=?
            AND study=? AND source=? AND kind=? AND subject=? AND measure=?""",
            (self.name, channel.key, event.study, event.source, event.data.kind, subject, metric),
        ).fetchone()
        return parse(row[0]) if row else None

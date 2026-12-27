"""Local deployment state. MLflow aliases mirror this append-only change history."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from geomind.forecasting.features import Features
from geomind.lifecycle.gates import digest, gates
from geomind.lifecycle.package import load_package, verify

DDL = """
CREATE TABLE IF NOT EXISTS versions(
  id TEXT PRIMARY KEY, contract TEXT NOT NULL, name TEXT NOT NULL,
  version INTEGER NOT NULL CHECK (version>0), receipt TEXT NOT NULL, mae REAL NOT NULL,
  eligible INTEGER NOT NULL CHECK (eligible IN (0,1)), UNIQUE(name,version)
);
CREATE TABLE IF NOT EXISTS changes(
  generation INTEGER PRIMARY KEY, at_utc TEXT NOT NULL,
  action TEXT NOT NULL CHECK(action IN ('promote','rollback')),
  previous TEXT REFERENCES versions, active TEXT NOT NULL REFERENCES versions,
  actor TEXT NOT NULL, reason TEXT NOT NULL, verification_seconds REAL NOT NULL
);
CREATE TRIGGER IF NOT EXISTS prevent_history_update BEFORE UPDATE ON changes
BEGIN SELECT RAISE(ABORT,'Append only history'); END;
CREATE TRIGGER IF NOT EXISTS prevent_history_delete BEFORE DELETE ON changes
BEGIN SELECT RAISE(ABORT,'Append only history'); END;
CREATE TABLE IF NOT EXISTS mirrors(
  generation INTEGER PRIMARY KEY REFERENCES changes, at_utc TEXT NOT NULL,
  champion INTEGER NOT NULL, challenger INTEGER
);
"""


def now() -> str:
    return datetime.now(UTC).isoformat()


def head(db: sqlite3.Connection) -> tuple[int, str | None]:
    row = db.execute(
        "SELECT generation,active FROM changes ORDER BY generation DESC LIMIT 1"
    ).fetchone()
    return (int(row[0]), str(row[1])) if row else (0, None)


class Ledger:
    def __init__(self, home: Path):
        self.home = home
        home.mkdir(parents=True, exist_ok=True)
        self.path = home / "deployments.sqlite"
        with self.transaction() as db:
            db.executescript(DDL)

    @contextmanager
    def transaction(self, write: bool = False) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=30)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def record(self, receipt: dict) -> None:
        """Attach an MLflow catalog version and run ID to content verified after download."""
        identifier = receipt["id"]
        card, _ = load_package(self.home, identifier)
        if receipt["artifact_sha256"] != card["sha256"] or not receipt["run_id"]:
            raise ValueError("Unverified MLflow artifact")
        name, version = receipt["name"], receipt["version"]
        data = json.dumps(receipt, sort_keys=True, allow_nan=False)
        key = digest(card["contract"])
        result = card["validation"]
        eligible = all(gates(result).values())
        with self.transaction(True) as db:
            existing = db.execute("SELECT name,contract FROM versions LIMIT 1").fetchone()
            if existing and tuple(existing) != (name, key):
                raise ValueError("A ledger tracks exactly one registered name and contract")
            db.execute(
                """INSERT INTO versions VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING""",
                (
                    identifier,
                    key,
                    name,
                    version,
                    data,
                    result["selection"]["model"]["mae"],
                    int(eligible),
                ),
            )
            stored = db.execute(
                "SELECT receipt FROM versions WHERE id=?", (identifier,)
            ).fetchone()[0]
            if stored != data:
                raise ValueError("This package already has a tracking receipt")

    def status(self) -> dict:
        with self.transaction() as db:
            generation, active = head(db)
            return dict(
                generation=generation,
                active=active,
                versions=[
                    json.loads(r[0])
                    for r in db.execute("SELECT receipt FROM versions ORDER BY version")
                ],
                history=[dict(r) for r in db.execute("SELECT * FROM changes ORDER BY generation")],
                aliases=[dict(r) for r in db.execute("SELECT * FROM mirrors ORDER BY generation")],
            )

    def change(
        self,
        identifier: str,
        *,
        action: Literal["promote", "rollback"],
        expected: int,
        actor: str,
        reason: str,
        f: Features,
        minutes: int,
        threads: int = 1,
    ) -> dict:
        """Reproduce evidence outside the lock, then check generation and bytes under it."""
        from time import perf_counter

        if (
            action not in ("promote", "rollback")
            or not actor.strip()
            or not reason.strip()
            or len(actor) > 96
            or len(reason) > 500
        ):
            raise ValueError("Provide action, operator and a concise reason")
        if not actor.isprintable() or not reason.isprintable():
            raise ValueError("Invalid operator or reason")
        with self.transaction() as db:
            if not db.execute("SELECT 1 FROM versions WHERE id=?", (identifier,)).fetchone():
                raise ValueError("Unregistered candidate")
            if head(db)[0] != expected:
                raise ValueError("Stale deployment generation")
        start = perf_counter()
        checked = verify(self.home, identifier, f, minutes, threads)
        elapsed = round(perf_counter() - start, 6)
        with self.transaction(True) as db:
            generation, current = head(db)
            if generation != expected:
                raise ValueError("Stale deployment generation")
            if current == identifier:
                raise ValueError("Model already active")
            card, _ = load_package(self.home, identifier)
            if card != checked:
                raise ValueError("Package changed during validation")
            if action == "rollback":
                if not db.execute("SELECT 1 FROM changes WHERE active=?", (identifier,)).fetchone():
                    raise ValueError("Rollback requires a previously active model")
            elif current:
                prior, _ = load_package(self.home, current)
                if (
                    card["validation"]["selection"]["model"]["mae"]
                    > prior["validation"]["selection"]["model"]["mae"]
                ):
                    raise ValueError("Higher validation MAE requires a rollback")
            event = dict(
                generation=generation + 1,
                at_utc=now(),
                action=action,
                previous=current,
                active=identifier,
                actor=actor,
                reason=reason,
                verification_seconds=elapsed,
            )
            db.execute(
                "INSERT INTO changes VALUES(:generation,:at_utc,:action,:previous,:active,:actor,:reason,:verification_seconds)",
                event,
            )
        return event

    def targets(self) -> tuple[int, dict, dict | None]:
        """Return the desired MLflow aliases at one generation. The caller can retry safely."""
        with self.transaction() as db:
            generation, active = head(db)
            if not active:
                raise ValueError("No active version")
            champion = db.execute("SELECT receipt FROM versions WHERE id=?", (active,)).fetchone()
            alt = db.execute(
                """SELECT receipt FROM versions WHERE id<>? AND eligible=1
                              ORDER BY mae,version LIMIT 1""",
                (active,),
            ).fetchone()
            return generation, json.loads(champion[0]), json.loads(alt[0]) if alt else None

    def mirrored(self, generation: int, champion: int, challenger: int | None) -> None:
        with self.transaction(True) as db:
            if head(db)[0] != generation:
                raise ValueError("Deployment changed during reconciliation. Retry aliases.")
            db.execute(
                "INSERT OR REPLACE INTO mirrors VALUES(?,?,?,?)",
                (generation, now(), champion, challenger),
            )

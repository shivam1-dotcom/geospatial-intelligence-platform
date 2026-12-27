"""One-time owner workflow. This module is never imported by the chat service."""

from pathlib import Path

import psycopg
from psycopg import sql
from pydantic import SecretStr

ROLE = "geomind_reader"
GRANTS = Path(__file__).resolve().parents[2] / "database" / "queries" / "reader.sql"


def provision(db: psycopg.Connection, secret: SecretStr) -> None:
    """Create a new restricted role. Never alter an existing login or send plaintext in SQL."""
    password = secret.get_secret_value().encode()
    if len(password) < 24 or b"\x00" in password or len(password) > 1024:
        raise ValueError("Use a high-entropy reader credential between 24 and 1024 bytes")
    with db.transaction():
        if db.execute("SELECT 1 FROM pg_catalog.pg_roles WHERE rolname=%s", (ROLE,)).fetchone():
            raise ValueError(
                "The analytics login exists. Provisioning cannot change existing roles."
            )
        db.execute(GRANTS.read_text(encoding="utf-8"))
        db.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO geomind_reader").format(
                sql.Identifier(db.info.dbname)
            )
        )
        verifier = db.pgconn.encrypt_password(password, ROLE.encode(), b"scram-sha-256")
        db.execute(
            sql.SQL("ALTER ROLE geomind_reader PASSWORD {}").format(
                sql.Literal(verifier.decode("ascii"))
            )
        )

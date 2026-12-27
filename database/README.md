# Warehouse operations

From the repository root run `uv sync --extra warehouse`. Provide standard libpq settings (PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE) or set GEOMIND_DSN in your shell. Keep secrets out of Git. Use a separate database for development.

1. `geomind db migrate` runs the ordered SQL in a transaction protected by an advisory lock. The database owner must be able to enable PostGIS. The migration ledger rejects modified applied files.
2. After processing a profile, `geomind db load --profile dev` loads dimensions, a versioned panel, arrivals and OD facts. Add `--include-trips` to transfer per-trip observations. Set aside extra temporary disk and WAL space. Repeating skips published versions. A failed comparison with local counts rolls back the transaction.
3. `psql -v ON_ERROR_STOP=1 -f database/queries/analysis.sql` exercises area, bounding box, point containment, KNN, population weighting, aggregation and an actual query plan. Population stays empty until you load a compatible vintage.
4. `geomind db spatial-check --profile full --install` installs the signed DuckDB Spatial extension and independently validates geometry and totals. Omit --install on subsequent runs.

Read access should use a separate role granted CONNECT, USAGE on geo and SELECT on approved views only. Set default_transaction_read_only, a statement timeout and a search path excluding writable schemas. The web application reads local analytical snapshots by default, with no database password. Use forward-only migrations. Back up before upgrades with `pg_dump -Fc --file=backup.dump` and rehearse `pg_restore --exit-on-error --no-owner -d geomind_restore backup.dump` into a **fresh** PostGIS-capable database. Validate row totals and extension versions before switching clients.

## Entity relationships

Follow the [foreign-key diagrams and field reference](SCHEMA.md) for the complete schema. This overview traces the two supported paths into the daily reader view.

```mermaid
flowchart TD
  D[(dataset)] --> A[(fact_zone_demand)]
  A --> M[(daily_zone)]
  S[(snapshot)] --> B[(snapshot_days)]
  D -->|blocks matching compact IDs| F{Full load exists?}
  B --> F
  F -->|no| V[analytics_days]
  M --> V
  C[dim_date] --> V
```

Zone geometry is one common vintage in this schema. To change boundaries, create a new database or a migration that adds a vintage to zone keys before loading. The quarter dimension is wall time. The fact key includes a UTC instant so a repeated wall hour cannot collide.

## Restricted analytical login

Apply [migration 003](migrations/003_analytics.sql) after the standard schema and load the desired study. In a **dedicated** database, use an administrative account once to run `geomind db create-reader`. Supply a fresh secret through the hidden prompt or a secret store that injects `GEOMIND_READER_PASSWORD`. The CLI sends a client-generated SCRAM verifier in the role command and fails if the role already exists. Administrative statement logs may contain the verifier and must be protected. For manual administration, run [reader.sql](queries/reader.sql) in a transaction, grant CONNECT on the target database and use psql's password prompt. [PostgreSQL roles](https://www.postgresql.org/docs/17/sql-createrole.html)

Run the API in a **separate** process without administrative credentials. Set `GEOMIND_ANALYTICS_DSN` using a secret manager or a file accessible only to the server. Specify the user `geomind_reader` explicitly. Use a verified TLS connection for a remote server. No warehouse login is required in the offline demo.

| View | Grain | Exposed fields |
|---|---|---|
| `geo.analytics_days` | Dataset, local day and pickup zone | Counts, weekend flag and covered and expected quarters |
| `geo.analytics_zones` | NYC taxi zone | ID, borough, name, representative point and boundary |

The role receives SELECT on these two [owner-backed views](https://www.postgresql.org/docs/17/sql-createview.html). Inspect the effective privileges, including PUBLIC and any organization-wide grants, on each deployment. Use a trusted migration owner and prevent untrusted CREATE privileges in application and extension schemas. A read-only default can be changed by a session. The grants supply a second boundary. The server also sets transaction mode, a minimal search path, a statement timeout and a lock timeout. [Read-only transactions](https://www.postgresql.org/docs/17/sql-set-transaction.html) · [Session limits](https://www.postgresql.org/docs/17/runtime-config-client.html) · [Schema trust](https://www.postgresql.org/docs/17/ddl-schemas.html)

To verify locally, provide the administrative and reader connection strings to an isolated test process, set `GEOMIND_VERIFY_WAREHOUSE=1`, and run `pytest -q tests/test_warehouse.py tests/test_analytics_reader.py`. The integration fixtures expect both the January development and the full six-month panels.

## Serve the bundled release from PostGIS

For a fresh database, run `geomind db migrate`, `geomind db seed`, then `geomind db create-reader` once as an administrator. The seed command accepts `--bundle data/sample/nyc`. The full warehouse loader remains a separate operation. Use a dedicated PostGIS database per geometry vintage.

- Migration 004 adds a release ledger and daily rows. The loader verifies the published files, projects authoritative zone areas, checks anchors and polygons against any installed geography, and aggregates at local midnights. It preserves observation counts, including the 92 quarters on the March clock-change day.
- The transaction compares every exposed row against the release in both directions. Repeating the same input rechecks the data. Modified inputs with an existing version ID fail. Snapshots leave the fact tables and their version ledger untouched.
- When a full warehouse load publishes a dataset, the `geo.analytics_days` view returns its daily aggregates for that version and suppresses the compact copy. Refresh the materialized view in the same transaction as a full load. The restricted reader sees only the same two approved views in either case.

```mermaid
erDiagram
  snapshot ||--o{ snapshot_days : publishes
  dim_zone ||--o{ snapshot_days : locates
  dim_date ||--o{ snapshot_days : covers
  snapshot_days }o--o| analytics_days : fallback
  daily_zone }o--o| analytics_days : preferred
  dim_zone ||--|| analytics_zones : exposes
```

## Inspect the installed schema

The [column reference and ER diagrams](SCHEMA.md) describe each parent relation and declared primary and foreign key in `geo`. The [data dictionary](../DATA_DICTIONARY.md) identifies what the loaders populate.

Use `python -m scripts.catalog` to verify migration hashes and derived Markdown offline. With the warehouse extra, `python -m scripts.catalog --verify-live` opens a read-only repeatable-read transaction. It compares the applied ledger, columns and keys with [catalog.json](catalog.json). The account needs to see `public.geomind_migrations`. Keep that grant away from the restricted analytics login.

After a migration, update the descriptions in [scripts/catalog.py](../scripts/catalog.py), run `python -m scripts.catalog --refresh` against a clean migrated database and review both files before committing. This command exports metadata only.

## Audit a release without writing to the database

Run `geomind db audit` against a migrated test instance containing the bundled dataset. To include a second local profile and check the installed reader, run the command below. It uses the same administrator connection settings as the loader. Give the analytics service only its reader credentials.

```sh
geomind db audit --bundle data/sample/nyc --gold data/gold/dev --check-reader
```

The [audit](../geomind/lake/audit.py) opens one read-only repeatable-read transaction. It checks migration digests and builds SQLAlchemy metadata for the 34 parent tables, including [GeoAlchemy2 geometries](https://geoalchemy-2.readthedocs.io/en/latest/types.html). [Alembic's metadata comparison](https://alembic.sqlalchemy.org/en/latest/api/autogenerate.html) checks type, nullability and foreign-key changes. A separate inspector checks ordered primary keys. The code filters inherited copies identified by `pg_constraint.conparentid`, including child references created when the target is partitioned. It generates no migration and executes no DDL. Index definitions, check expressions, defaults, views and grants outside `geo` need separate review.

Zone checks cover SRID, validity, anchor containment and projected area, with a tolerance below 10 m². Each exposed day must match the local release in zone order, weekend flag, pickups and both coverage counts. An optional gold panel is independently rolled up with DuckDB. The reader probe checks effective table and column privileges on relations in `geo`, including partitions, and rejects schema creation privileges. It is a bounded deployment check. It does not assess privileges on functions, other schemas, other databases or infrastructure.

The [recorded audit](../reports/schema-audit.json) passed against the 263-zone full release and the 58-zone development panel. The [negative tests](../tests/test_schema_audit.py) introduce a field type change and missing parent reference in memory while leaving the real database read-only.

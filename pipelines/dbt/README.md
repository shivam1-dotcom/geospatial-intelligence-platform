# Reporting marts

The PostgreSQL adapter reads only `geo.analytics_days` and `geo.analytics_zones` from [warehouse migration 003](../../database/migrations/003_analytics.sql). Provision a separate restricted login called `geomind_transform` with no memberships or database creation permissions. Run [permissions.sql](permissions.sql) as the owner in a new reporting schema. Do not reuse the Copilot reader or an administrative login. The reporting role owns `geomind_mart` and can update its own outputs.

Use a local [dbt Postgres](https://pypi.org/project/dbt-postgres/) environment separate from the application. Set the standard PostgreSQL variables `PGHOST`, `PGPORT`, `PGDATABASE` and `PGSSLMODE` before running. Supply the reporting password through [`DBT_ENV_SECRET_PG_PASSWORD`](https://docs.getdbt.com/reference/dbt-jinja-functions/env_var) in the environment. The committed profile has no credentials. Use a verified TLS connection when connecting outside the local environment. Never publish raw compiled SQL, debug logs, profiles with values or connection strings.

From the project root with the warehouse populated and the main virtual environment active with the warehouse extra, run the following on Linux or WSL.

```bash
uv sync --project pipelines/dbt --locked
export DBT_PROFILES_DIR="$PWD/pipelines/dbt"
export DBT_TARGET_PATH="$PWD/runs/dbt"
export DBT_LOG_PATH="$PWD/runs/dbt-logs"
export DBT_SEND_ANONYMOUS_USAGE_STATS=false
pipelines/dbt/.venv/bin/dbt build --project-dir pipelines/dbt
cp runs/dbt/run_results.json runs/dbt-first.json
pipelines/dbt/.venv/bin/dbt build --project-dir pipelines/dbt
python -m scripts.check_dbt
```

On Windows use the equivalent environment variables and `pipelines/dbt/.venv/Scripts/dbt.exe`. A custom `UV_PROJECT_ENVIRONMENT` relocates the isolated dbt environment. The [reference results](../../reports/dbt-results.json) were generated from dbt Core 1.12.8 and dbt-postgres 1.11.0 on PostgreSQL 17.12 with PostGIS 3.7.

## Data contract

- `zone_dimensions` publishes zone ID, borough, name, representative point and geodesic square kilometres. This includes water in the TLC polygon. It is unsuitable for estimating habitable area.
- `zone_days` keeps one row per dataset, zone and civil day. It carries the count sum and both observed and expected quarters. A full-day value is null under incomplete coverage. Incremental builds compare existing rows to catch corrections to older days and apply delete-and-insert to changed keys only. A disappeared source row fails parity. Investigate it before any intentional reinitialization on a separate schema.
- `area_days` offers either borough totals or an all-zone study row. Filter to one level and one dataset. The development study contains a subset of zones, so its all-zone total has a different denominator.
- `weekly_change` matches seven civil dates earlier only within the same dataset and zone. Partial days, different expected lengths across daylight saving time and missing matches yield null differences. A zero denominator suppresses the percentage.

The tests check valid geometry, anchor membership, unique keys, relationships, observed support, independent New York midnight differences, exact equality to the public source, aggregation by area and week-change conditions. The separate verification script checks that the second build changed zero zone-day rows, validates restricted permissions and reconciles the installed full study to the published mobility snapshot.

```sql
select local_day, complete_pickups, completeness
from geomind_mart.area_days
where dataset_id = 'f9a0cfd4c17ed85c' and level_name = 'study'
order by local_day;
```

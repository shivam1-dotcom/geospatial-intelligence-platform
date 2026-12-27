# GeoMind Copilot

## Analytical execution boundary

The query vocabulary contains seven operations. An application decision becomes a [validated question](../geomind/copilot/queries.py) before generating any SQL. A caller can choose a named grouping and validated data values. Table names, expressions, predicates and sorting rules belong to the service. The engine regenerates the expected SQL **and** bindings and requires an exact match immediately before running it. A user, retrieved document or language model has no free-form SQL execution route.

| Operation | Answer | Scope |
|---|---|---|
| `total` | Recorded pickups, locations, days and temporal coverage | One or more taxi zones |
| `zones` | Busiest pickup zones, descending | Selected IDs or full study |
| `boroughs` | Totals by borough | EWR is a separate TLC category |
| `weekparts` | Weekend and weekday totals and day counts | Local calendar, Saturday and Sunday are weekends |
| `days` | Chronological counts | Local day boundaries, including daylight saving |
| `contains` | Every matching polygon up to the limit | Boundary points count, multiple matches are possible |
| `nearby` | Nearest taxi-zone anchors within an optional radius | Ellipsoidal straight-line distance in metres |

Dates include the start and exclude the end. The caller explicitly selects the dataset and allowed zone IDs. A count remains unknown if coverage is incomplete. Ranking ties are ordered by zone identifier or borough. A zone is a public reporting area. Its interior anchor is a proxy location. Neither the distance to an entrance nor an actual street route follows from a nearby-zone query.

### Engines

- **Local** · DuckDB views over registered in-memory Arrow tables. External access, extension installation and autoloading are disabled. Shapely computes coverage and PROJ computes WGS84 distances on the separately published [analytical geometry](../data/sample/nyc/README.md). An older snapshot may carry only simplified geometry. The analytical transaction runs read-only, in one thread with a 96 MB engine memory setting and an interrupt timer. The timer applies to SQL execution. It does not bound preprocessing, Arrow allocations or the entire HTTP request.
- **PostGIS** · Set up the [reader](../database/README.md#restricted-analytical-login). The server requires an explicit reader identity, checks effective geo privileges and role membership, sets a fixed search path and executes a read-only parameterized query. The spatial predicates use [ST_Covers](https://postgis.net/docs/ST_Covers.html) and [ST_DWithin](https://postgis.net/docs/ST_DWithin.html) with geography for metre distances. Keep the same snapshot version in both systems. A configured warehouse failure is surfaced without silently switching engines.

Both plans cap results at 300 rows. Query time is bounded at 2.5 s with a tighter 500 ms Postgres lock timeout. Database errors are replaced with a service-level message. Response evidence can include placeholder SQL, non-secret bindings and a template identifier. Connection details never belong in either prompts or evidence. [Psycopg parameters](https://www.psycopg.org/psycopg3/docs/basic/params.html) · [OWASP SQL guidance](https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html) · [OWASP prompt guidance](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html)

Run `pytest -q tests/test_copilot_queries.py` for offline checks. The optional paired test requires the provisioned reader, the loaded warehouse, `GEOMIND_ANALYTICS_DSN` and `GEOMIND_VERIFY_WAREHOUSE=1`. It exercises both time and geography, including points near and outside the city, the March clock change, radius filtering and complete ranking order.

# Status

Updated 2026-12-12. **Code complete. Never run end to end.** No container was started at any point
while this was written: not RustFS, Polaris, Trino, Superset, nor any compose command. Everything
below says exactly what was and was not exercised, so nothing here should be read as "it works"
beyond the offline items.

## What was actually run (offline only)

| Check | Result |
|---|---|
| `uv sync --all-groups`, `uv lock` | Resolves; dlt 1.33.0, pyiceberg 0.12.0, dbt-core 1.12.8, dbt-trino 1.12.0 together in one lock |
| `uv run pytest` | About 100 tests pass (parsers on real fixtures, config validation, incremental logic, offline dlt extract with a fake HTTP transport, Polaris bootstrap against a mock, compose static checks, dbt SQL syntax) |
| A real dlt load into a local Iceberg catalog (dlt's SQLite fallback, local disk, fake HTTP), twice | Tables created from the column hints; the second run adds no snapshot or weather rows. Polaris and S3 are the parts this does not cover |
| `uv run ruff check`, `ruff format --check` | Clean |
| `dbt deps` and `dbt parse` | Succeed without any warehouse connection |
| `sqlglot` parse of every dbt model rendered to Trino SQL | Passes (syntax only, not semantics or types) |
| Light HTTP probes of every data API | See `docs/data-sources.md`. Docker Hub tag metadata (not images) was read to confirm arm64 manifests |
| GitHub Actions | Green on commit 31796aa: lint, format check, `dbt parse`, tests, `docker compose config` with all profiles, and builds of the ingest, dbt and Superset images (so the Dockerfiles, the `dbt deps` at build time and the Superset `uv pip install` of trino, psycopg2 and fastmcp work), plus `lakehouse validate-config` inside the ingest image. CI never starts the stack |

## What has NOT been run

Everything that needs a running service:

- `compose up` of any service; the RustFS, Polaris, Trino, Superset and Postgres containers.
- The Polaris catalog creation, the grant, and credential vending against RustFS.
- dlt actually writing Iceberg tables through the Polaris REST catalog (only the config resolution
  and the extract step were tested offline).
- Trino reading and writing Iceberg through Polaris; the file-based access control rules.
- Any dbt model, test or `dbt source freshness` against Trino (only parse and SQL syntax).
- The Superset image build locally, `superset-init`, the bootstrap script, the MCP server.
- The Dublin history download (80 MB per month), memory use of a month load, the scheduler loop.
- The MCP clients (`mcp-trino`, `dbt-mcp`, Superset MCP) against the stack.
- Memory limits: sized from experience, not measured.

## Decisions settled in this pass

**dlt to Iceberg: direct into Polaris.** The dlt documentation (`dlt-ecosystem/destinations/iceberg`
and `filesystem`, dlt 1.33.0) describes `table_format="iceberg"` on the filesystem destination using
PyIceberg `load_catalog`, with REST catalogs supported through the `iceberg_catalog` config section,
upsert and insert-only merge, partitioning and namespace creation. I read the installed dlt source to
confirm the mechanics: it creates the namespace named by the dataset, builds the table location as
`<bucket_url>/<dataset>/<table>`, and calls PyIceberg `create_table`. So no landing bucket or
separate loader is built. The catalog section is injected programmatically
(`dlt_config.apply_catalog_config`); a test confirms dlt's `get_catalog()` hands our dictionary to
PyIceberg. The bucket URL is set to the catalog's base location so table locations sit inside
the namespace directory Polaris assigns.

**Met Eireann history.** `https://cli.fusio.net/cli/climate_data/webdata/hly532.zip` timed out
again on 2026-12-12 (one request, 150 s limit, connect failed after about 134 s). It is not
practical, and no parser was written for a file whose layout was never seen. The alternatives found:
the observations API answers `today` and `yesterday` (about 48 hours), so Dublin weather is
accumulated by polling at least daily, and Open-Meteo's archive (reanalysis, CC BY 4.0) backfills
history. Trade-off: the backfill is a model grid cell, not a station, and lags by a few days.
`weather_source_priority` makes Met Eireann win wherever both exist. If the hly file becomes
reachable, add a parser and give it priority 1.

**Open-Meteo also fills Canadian precipitation.** ECCC `PRECIP_AMOUNT` was null for all of
November 2026 at Toronto Intl A and Montreal Intl A (checked on the full month: 720 and 718 hourly
rows, zero values). The ECCC text field `WEATHER_ENG_DESC` is kept as `condition`.

## Assumptions to verify, and what to do if they are wrong

| Assumption | Where | If wrong |
|---|---|---|
| RustFS 1.0.7 uses the same env vars as 1.0.0-beta.8 in the Polaris guide (`RUSTFS_ACCESS_KEY`, `RUSTFS_SECRET_KEY`, `RUSTFS_VOLUMES`, `RUSTFS_ADDRESS`, `RUSTFS_CONSOLE_*`) and its image has `curl` for the health check | `compose.yaml` rustfs | Check `docker inspect`/release notes for renamed variables; replace the health check with a TCP probe |
| The RustFS container can write to a named volume as its non-root user under rootless Podman | `rustfs-data` volume | Add `user:`/`:U` volume option or chown |
| Polaris 1.9.1 accepts the JDBC env vars in the JDBC guide and finds `polaris_schema` (created by `docker/postgres/init.sql`, as in the guide) | `polaris`, `polaris-bootstrap` | Compare with `site/content/guides/jdbc` at tag `apache-polaris-1.9.1`; or drop to the in-memory variant by deleting the persistence variables and the bootstrap service and setting `POLARIS_BOOTSTRAP_CREDENTIALS` as the RustFS guide does |
| `apache/polaris-admin-tool:1.9.1` `bootstrap` is idempotent (documented) | `polaris-bootstrap` | If it exits non-zero on a second `up`, make polaris not depend on its success after the first run |
| `POLARIS_READINESS_IGNORE_SEVERE_ISSUES` is the right env name for `polaris.readiness.ignore-severe-issues` | `polaris` | If the health probe stays red, inspect `http://polaris:8182/q/health` output |
| The Polaris catalog payload (S3, `allowedLocations`, endpoint, `endpointInternal`, `pathStyleAccess`, no `roleArn`) is accepted for RustFS | `bootstrap.build_catalog_payload` | The official guide omits `allowedLocations`; remove it if rejected |
| Credential vending works with RustFS; Trino falls back to its static keys if not | `trino/etc/catalog/lakehouse.properties` | Set `iceberg.rest-catalog.vended-credentials-enabled=false` |
| dlt's table location `s3://warehouse/lakehouse/bronze/<table>` is accepted by Polaris as inside the namespace | `dlt_config.filesystem_destination` | Set `polaris.features."ALLOW_UNSTRUCTURED_TABLE_LOCATION"` to true on Polaris, or create the namespaces with explicit locations |
| pyiceberg's fsspec FileIO works against RustFS with path-style addressing | `dlt_config.pyiceberg_rest_config` | Drop `py-io-impl` to use the PyArrow FileIO |
| dlt's own state files (`_dlt_*`) sitting beside the Iceberg tables under `bronze/` are harmless to Polaris and Trino | design | Their location follows `bucket_url`, which also fixes table locations, so they cannot be moved; use the PyIceberg-loader fallback below |
| Trino 484 accepts `fs.s3.enabled`, `iceberg.rest-catalog.http-headers`, file-based `rules.json` as written | `trino/etc` | Trino logs the offending property at start-up; the config follows the 484 docs |
| Staging views work through the Polaris REST catalog | `dbt_project.yml` | Set `staging: +materialized: table` |
| Trino SQL used in the models (`max_by ... filter`, `unnest(sequence())`, `date_add`, `at_timezone`, `with_timezone`) behaves as intended | `dbt/models` | Syntax parses; semantics are untested |
| Superset 6.1.0: `superset mcp run`, `MCP_DEV_USERNAME`, `MCP_RBAC_ENABLED`, the `/mcp` path, the permission names in `MCP_PERMISSIONS` | `superset/` | Option names come from the 6.1.0 source (`superset/cli/mcp.py`, `mcp_service/mcp_config.py`) and the "Next" docs; the role bootstrap logs and skips unknown permissions, so inspect the role |
| The base `apache/superset:6.1.0` image has `uv` and the venv at `/app/.venv` for the `uv pip install` in `docker/superset/Dockerfile` | Dockerfile | CI builds this image; read the error there |
| Smart Dublin CSV `last_reported` is UTC | `cities/dublin.yaml` `timestamp_tz` | See step 7 below |
| Met Eireann observation times are UTC and `windSpeed` is km/h | `cities/dublin.yaml` | Change `timestamp_tz` / `wind_speed_unit`; compare to the Open-Meteo wind for the same hours |
| Met Eireann's licence for the observations API is CC BY 4.0 | README | The open data page says custom terms apply to some live data; confirm before publishing derived data |
| Toronto GBFS and BIXI terms allow this use | README | Both feeds state no licence; check the operators' terms |

If the direct dlt-to-Polaris path misbehaves, the fallback is the originally planned one: configure
dlt's filesystem destination with `table_format` unset (Parquet in a `landing` bucket), then add a
small PyIceberg loader that appends the new files into `bronze.*` tables created in Polaris. The
parsers, normalisation and incremental logic would not change.

## Verification checklist, in order

Run on a machine with about 10 GB free. Use `COMPOSE="docker compose"` or the default
`podman compose`. Stop at the first failure and fix before continuing.

1. **Preflight.** `podman compose version`; `free -g`; nothing else on ports 8080, 8181, 9000,
   9001, 8088, 5008.
2. **Core stack.** `make up`. Expect `rustfs` healthy, `polaris-bootstrap` exit 0, `polaris`
   healthy, `lakehouse-init` printing `{'bucket': 'created', 'catalog': 'created'}`, `trino` healthy.
   Run `make bootstrap` again: expect `exists` for both and a successful grant.
3. **Catalog check.** Token, then `GET /api/management/v1/catalogs/lakehouse` with
   `Polaris-Realm: POLARIS`; confirm `storageConfigInfo`.
4. **Trino and storage smoke test.** `make trino-cli`, then
   `SHOW CATALOGS;`, `CREATE SCHEMA lakehouse.smoke;`,
   `CREATE TABLE lakehouse.smoke.t AS SELECT 1 AS x;`, `SELECT * FROM lakehouse.smoke.t;`,
   `DROP TABLE lakehouse.smoke.t; DROP SCHEMA lakehouse.smoke;`. This proves Trino, Polaris
   and RustFS agree on credentials and endpoints.
5. **First ingest, without the big file.**
   `podman compose --profile jobs run --rm ingest ingest --cities dublin --parts station,status,weather`.
   Expect no `ERROR` lines. In Trino: `SELECT count(*) FROM lakehouse.bronze.station_status` (about
   115 rows for Dublin), `.station`, `.weather_hourly` (about 48 rows from Met Eireann plus the
   Open-Meteo backfill from 2026-01-01). In the RustFS console, confirm the table files are under
   `warehouse/lakehouse/bronze/` and the `_dlt_*` folders exist.
6. **Idempotent rerun.** Run step 5 again. Expect `station_status` count unchanged (cursors) and
   `weather_hourly` unchanged in rowcount (upsert). Check the log line "0 new of N snapshots".
7. **Dublin history and its timezone.** `make backfill` (one month, about 1 M rows; watch the ingest
   container memory, limit 2 GB). Then check the daily shape:
   ```sql
   SELECT hour(reported_at AT TIME ZONE 'Europe/Dublin') AS local_hour,
          sum(greatest(prev - bikes_available, 0)) AS taken
   FROM (SELECT reported_at, bikes_available,
                lag(bikes_available) OVER (PARTITION BY station_id ORDER BY reported_at) AS prev
         FROM lakehouse.bronze.station_status WHERE source = 'smartdublin_history')
   GROUP BY 1 ORDER BY 1;
   ```
   Commuter peaks should sit near 08:00 and 17:00 to 18:00 local on weekdays. If they sit an hour
   earlier in summer, the CSV is local time: set `timestamp_tz: Europe/Dublin` and reload that month.
8. **Toronto.** `make ingest CITIES=toronto`; check ECCC rows, that `precipitation_mm` comes only
   from `open_meteo_archive` (`SELECT source, count(precipitation_mm) FROM bronze.weather_hourly GROUP BY 1`).
9. **dbt.** `make transform`. Expect seeds, models and tests to run. Likely first-run problems:
   views through REST, the `drop` materialisation, and test thresholds. Then
   `podman compose --profile jobs run --rm dbt source freshness` (warn or error is expected if only
   history was loaded, since live data is old by then) and `make docs`.
10. **Access control.** `trino --user bi_reader`: `SELECT * FROM lakehouse.marts.dim_city` works;
    `SELECT * FROM lakehouse.bronze.station_status` is denied; `CREATE TABLE lakehouse.marts.x (a int)`
    and `DROP TABLE lakehouse.marts.dim_city` are denied.
11. **Superset.** `make up-bi`, then `make superset-bootstrap` after dbt. Log in at 8088 (admin /
    admin), check the "Lakehouse (Trino, read-only)" database, the five marts as datasets, and the role
    `MCP Dashboard Builder`. Run a query in SQL Lab on `marts.mart_usage_vs_weather`.
12. **MCP.** Copy `.mcp.json.example` to `.mcp.json`. Ask each of the example prompts in
    `docs/mcp.md`; confirm the Superset MCP server lists tools, that a chart is created as
    `mcp_agent`, and that the Trino server cannot read bronze.
13. **Scheduler.** `make schedule`, wait an hour: new `station_status` rows each five minutes,
    weather hourly. Count Iceberg data files per table and note the small-file growth.
14. **Memory.** `podman stats --no-stream` with everything up; adjust `mem_limit` values.
15. **Close out.** Replace the banner in the README, trim this file to the facts that remain
    unverified, and mark the PR ready for review.

## Known weak spots to look at first

1. Polaris persistence and readiness settings (step 2).
2. Iceberg table location validation for dlt-created tables (step 5).
3. Credential vending against RustFS (step 4).
4. Superset's permission names and the MCP path (steps 11 and 12).
5. Memory of the monthly Dublin load (step 7).

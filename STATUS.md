# Status

Updated 2026-12-13. **Code complete. Never run end to end.** No container was started and the full
trip files were not downloaded at any point while this was written: not RustFS, Polaris, Trino,
Superset, nor any compose command. Everything below says exactly what was and was not exercised,
so nothing here should be read as "it works" beyond the offline items.

## What was actually run (offline only)

| Check | Result |
|---|---|
| `uv sync --all-groups`, `uv lock` | Resolves; dlt 1.33.0, pyiceberg 0.12.0, dbt-core 1.12.8, dbt-trino 1.12.0, duckdb 2.0.1 (tests only) in one lock |
| `uv run pytest` | About 160 tests pass: trip, counter and weather parsers on synthetic fixtures, city configuration, incremental logic, offline dlt extract and full local Iceberg loads with a fake HTTP transport, Polaris bootstrap against a mock, compose static checks, dbt SQL syntax, and the dbt models and tests run on DuckDB |
| The dbt models and every dbt test in the project, on DuckDB over the fixtures | Pass (`tests/dbt_duckdb.py`: Jinja render, sqlglot Trino-to-DuckDB translation). Proves the SQL logic (joins, de-duplication, reconciliation, local time, seasons, zero-filling). It does not prove Trino's behaviour on the same SQL, nor Iceberg |
| A real dlt load into a local Iceberg catalog (dlt's SQLite fallback, local disk, fake HTTP), twice | Tables created from the column hints (station status, trips, cycle counts, weather); the second run adds no rows. Polaris and S3 are the parts this does not cover |
| `uv run ruff check`, `ruff format --check` | Clean |
| `dbt deps` and `dbt parse` | Succeed without any warehouse connection |
| `sqlglot` parse of every dbt model rendered to Trino SQL | Passes (syntax only) |
| HTTP probes (HEAD, listings, first rows) of every trip, counter and station URL in `cities/*.yaml` | All answer 200 with the sizes in `docs/data-sources.md`. Nothing larger than the GBFS lists and a counter header was downloaded |
| GitHub Actions on the PR | See the PR; CI never starts the stack |

## What has NOT been run

Everything that needs a running service or the real data:

- `compose up` of any service; the RustFS, Polaris, Trino, Superset and Postgres containers.
- The Polaris catalog creation, the grant, and credential vending against RustFS.
- dlt actually writing Iceberg tables through the Polaris REST catalog (only the config resolution,
  the extract step and a local Iceberg load were tested offline).
- **The real trip files.** No real Toronto, Oslo or Buenos Aires file was parsed end to end. The
  parsers are written from the headers and first rows seen in the research probes, so a column or
  date format that only appears later in a file (or in 2024) is not covered. The first real load
  is the test of the parsers, and `stats["skipped"]` in the log says how many rows they could not
  read. Zip download to disk, the 200 MB memory behaviour and load time of a 7.8-million-row year are
  unmeasured.
- The real Dublin cycle-counter files for 2024 and 2025 (only the 2026 header layout was seen).
- Trino reading and writing Iceberg through Polaris; the file-based access control rules; any dbt
  model or test against Trino (the DuckDB run is a substitute for the logic, not for the dialect).
- The Superset image build locally, `superset-init`, the bootstrap script, the MCP server.
- The Dublin history download (80 MB per month), memory use of a month load, the scheduler loop.
- The MCP clients (`mcp-trino`, `dbt-mcp`, Superset MCP) against the stack.
- Memory limits: sized from experience, not measured. Trips add the largest tables (about 25
  million raw rows for 2024 and 2025 across three cities, plus Dublin's 24 million snapshots).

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

**Four cities, one weather source, 2024 to 2025.** The owner approved the redesign in
`docs/research/trip-data.md`: Toronto, Oslo and Buenos Aires from measured trips, Dublin estimated
from availability plus the city's cycle counters, Open-Meteo ERA5 for all of them. Vancouver,
Calgary, Austin, Montreal and the systems without a licence stay out. The licence review is in the
README: no licence blocks the design, and no raw trip file is committed.

**Trips are appended, not upserted.** See the README. A failed period can load twice, and
`stg_trip` de-duplicates on `(city, source, trip_id)`. If a Toronto or Buenos Aires year must be
reloaded on purpose, delete its rows from `bronze.trip` and remove its entry from the
`completed_periods` state (or `dlt pipeline urban_mobility drop-pending-packages` and reset the
state) first.

**Oslo trip ids are synthetic.** The file has none. The id is a hash of start time, end time and
both station ids, plus the count of identical trips seen before it in the same monthly file. It is
stable as long as the file's row order is, and Oslo says its current month is updated daily, so the
current month must not be loaded until it is final (the window ends in December 2025, so this does
not matter for 2024 and 2025).

**Weather is ERA5 everywhere, and precipitation is modelled.** ECCC and Met Eireann parsers,
fixtures, the weather source priority seed and the `int_weather_hourly` merge are gone.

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
| Trino SQL used in the models (`count_if`, `unnest(sequence())`, `date_add`, `date_diff`, `at_timezone`, `with_timezone`, `day_of_week`, window functions over a few million rows) behaves as intended | `dbt/models` | Syntax parses and the logic is tested on DuckDB; Trino behaviour is untested. Window functions over `bronze.trip` (de-duplication) are the heaviest step: watch memory and consider materialising `stg_trip` |
| Superset 6.1.0: `superset mcp run`, `MCP_DEV_USERNAME`, `MCP_RBAC_ENABLED`, the `/mcp` path, the permission names in `MCP_PERMISSIONS` | `superset/` | Option names come from the 6.1.0 source (`superset/cli/mcp.py`, `mcp_service/mcp_config.py`) and the "Next" docs; the role bootstrap logs and skips unknown permissions, so inspect the role |
| The base `apache/superset:6.1.0` image has `uv` and the venv at `/app/.venv` for the `uv pip install` in `docker/superset/Dockerfile` | Dockerfile | CI builds this image; read the error there |
| Toronto trip times are local Eastern time, in one of the formats `YYYY-MM-DD HH:MM:SS` or `m/d/YYYY HH:MM` | `cities/toronto.yaml` `timestamp_tz`, `sources/trips.py` | Check `assert_trip_ends_after_it_starts` and `assert_trip_duration_matches_times`: a wrong zone shifts every start by hours and the duration test fails. Unparsed rows are counted as skipped in the log |
| Toronto 2024 and 2025 zips hold monthly CSVs with the 2025 header (`Trip_Id`, `Start_Time`, ...) | `sources/trips.py` | The row mapper reads only those headers; a different spelling gives zero readable rows and the period is reported as failed and left pending |
| Buenos Aires trip times are local (UTC-3, no daylight saving) and each zip holds CSVs with the header seen in the 2024 file | `cities/buenos_aires.yaml` | Same checks as Toronto |
| Oslo trips: the December 2025 file layout holds for 2024 | `cities/oslo.yaml` | Same checks; Oslo has no duration column check beyond the generic test |
| The 2024 and 2025 Dublin cycle-count CSVs have the same layout as the 2026 file seen (BOM, `dd/mm/yyyy HH:MM` local, wide) | `sources/counters.py` | The parser identifies a counter by its header; look at `SELECT DISTINCT site FROM stg_cycle_count` |
| Station ids in trips equal the GBFS `station_id` | `assert_trip_stations_exist_in_live_feed` | Fails when more than 10 percent of the stations seen in a city's trips are missing from its live feed |
| ERA5 at the chosen grid cell stands for the city | `cities/*.yaml` latitude, longitude | Open-Meteo snaps to the nearest 0.25 degree cell; compare against the cell it reports |
| Open-Meteo's free tier is acceptable for a public portfolio repository with no advertising | README | Their terms say non-commercial use; I did not ask them about this project |
| The live GBFS station lists (Toronto, Oslo, Buenos Aires) may be used for station metadata | README | None of the three states a licence in the feed; check the operators' terms |
| Smart Dublin CSV `last_reported` is UTC | `cities/dublin.yaml` `timestamp_tz` | See step 7 below |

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
5. **First ingest, without the big files.**
   `podman compose --profile jobs run --rm ingest ingest --cities dublin --parts station,status,counters,weather`.
   Expect no `ERROR` lines. In Trino: `SELECT count(*) FROM lakehouse.bronze.station_status` (about
   115 rows for Dublin), `.station`, `.cycle_count_hourly` (a few hundred thousand rows for 2024 and
   2025) and `.weather_hourly` (17 544 rows: 2 years of hours). In the RustFS console, confirm the
   table files are under `warehouse/lakehouse/bronze/` and the `_dlt_*` folders exist.
6. **Idempotent rerun.** Run step 5 again. Expect `station_status` count unchanged (cursors),
   `cycle_count_hourly` unchanged (finished files are skipped) and `weather_hourly` unchanged in
   rowcount (upsert; the last ten days are fetched again). Check the log line "0 new of N snapshots".
7. **Dublin history and its timezone.** `make backfill` (three months, about 3 M rows; watch the
   ingest container memory, limit 2 GB; repeat until 24 months are in). Then check the daily shape:
   ```sql
   SELECT hour(reported_at AT TIME ZONE 'Europe/Dublin') AS local_hour,
          sum(greatest(prev - bikes_available, 0)) AS taken
   FROM (SELECT reported_at, bikes_available,
                lag(bikes_available) OVER (PARTITION BY station_id ORDER BY reported_at) AS prev
         FROM lakehouse.bronze.station_status WHERE source = 'smartdublin_history')
   GROUP BY 1 ORDER BY 1;
   ```
   Commuter peaks should sit near 08:00 and 17:00 to 18:00 local on weekdays. If they sit an hour
   earlier in summer, the CSV is local time: set `timestamp_tz: Europe/Dublin` and reload those months.
8. **Trip cities, one at a time, smallest first.** `make ingest CITIES=oslo` (about 230 MB for the
   two years, two runs of twelve months), then `buenos_aires` and `toronto` (one year per run, two
   runs each, 200 MB downloads to a temporary file; watch the ingest container's memory and `/tmp`).
   Read the log line per period ("N trips, M unreadable rows skipped"): M should be a tiny share.
   Then in Trino:
   ```sql
   SELECT city, year(started_at) AS y, count(*) AS trips, count(DISTINCT trip_id) AS ids
   FROM lakehouse.bronze.trip GROUP BY 1, 2 ORDER BY 1, 2;
   ```
   Expect about 7 to 8 million Toronto trips a year, 1 million Oslo, 3.6 and 4.2 million Buenos Aires
   (research estimates), `trips = ids` per city, and no 2023 or 2026 stray rows beyond a handful.
9. **dbt.** `make transform`. Expect seeds, models and tests to run. Likely first-run problems:
   views through REST, the `drop` materialisation, and test thresholds. Then
   `podman compose --profile jobs run --rm dbt source freshness` (warn or error is expected, since
   live availability is old by then) and `make docs`. Check first that `assert_trip_*` pass, in
   particular the station-id match against the live feeds and the hourly reconciliation, then
   compare the first rows of `mart_usage_vs_weather` per city with the numbers in step 8.
10. **Access control.** `trino --user bi_reader`: `SELECT * FROM lakehouse.marts.dim_city` works;
    `SELECT * FROM lakehouse.bronze.station_status` is denied; `CREATE TABLE lakehouse.marts.x (a int)`
    and `DROP TABLE lakehouse.marts.dim_city` are denied.
11. **Superset.** `make up-bi`, then `make superset-bootstrap` after dbt. Log in at 8088 (admin /
    admin), check the "Lakehouse (Trino, read-only)" database, the seven marts as datasets, and the role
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
6. The trip parsers against the real files (step 8): no real file has been parsed end to end.
7. Memory and time of a yearly Toronto zip (about 7.8 million rows) and of the `stg_trip` window
   function over all trips in Trino (step 9).

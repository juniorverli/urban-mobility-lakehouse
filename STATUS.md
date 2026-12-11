# Status

Parked on 2026-12-11. **No application code has been written yet.** This branch holds only the
results of light research probes and a few tiny test fixtures. Nothing has been run end to end,
no container was started, and nothing in this file is a claim that a stack works.

## Done

- Light HTTP probes of the public data endpoints (results below).
- Tiny fixtures captured from those endpoints in `tests/fixtures/` (3 stations or a few rows each).

## Not done (everything else in the brief)

Project scaffolding (`pyproject.toml`, `uv.lock`, `Dockerfile`), the dlt pipeline and city configs,
the pyiceberg loader, `compose.yaml` (RustFS, Polaris, Trino, Superset), Polaris/Trino/Superset
bootstrap, dbt models and tests, MCP docs, Makefile/CLI, CI, README rewrite, pytest suite.
The old skeleton (MinIO compose file, default dbt example) was removed in this branch; the README is a placeholder.

## Probe findings (2026-12-11, all HTTP 200 unless noted)

| City | Source | Endpoint | Licence / terms found |
|---|---|---|---|
| Dublin | Dublinbikes GBFS 2.3 (JCDecaux) | `https://api.cyclocity.fr/contracts/dublin/gbfs/gbfs.json` -> `v2/station_status.json`, `v2/station_information.json` | `system_information.license_url` = JCDecaux Open Licence (`developer.jcdecaux.com/files/Open-Licence-fr.pdf`). The Smart Dublin dataset page says CC-BY. |
| Dublin | Smart Dublin CKAN, historical 5-minute station status, one CSV per month (Jul 2018 to Jun 2026) | `https://data.smartdublin.ie/api/3/action/package_show?id=dublinbikes-api` lists the resources | `license_id: cc-by` (dataset `dublinbikes-api`). One month is about 78 MB, so stream it, do not download whole files in tests. |
| Dublin | Met Eireann observations JSON (last ~24 h only) | `https://prodapi.metweb.ie/observations/dublin/today` (hourly rows: temperature, windSpeed, rainfall, humidity, pressure; `date` dd-mm-yyyy, `reportTime` HH:MM; values are strings, some padded with spaces, `-` for missing) | Met Eireann custom open data licence (CC-BY 4.0 compatible per data.gov.ie record `me-custom`). Confirm the exact terms before citing. |
| Dublin | Met Eireann climate hourly station files | `https://cli.fusio.net/cli/climate_data/webdata/hly532.zip` | **Connection timed out** in one probe. Unverified. Re-probe; if it stays down, use the `today` JSON and accumulate by polling. |
| Toronto | Bike Share Toronto GBFS | `https://tor.publicbikesystem.net/ube/gbfs/v1/` (discovery) -> `https://toronto.publicbikesystem.net/customer/ube/gbfs/v1/en/station_status` and `.../station_information` | `system_information` carries no licence field. The City of Toronto open data licence applies to the ridership files; confirm for the live feed. Timezone `America/Toronto`. |
| Toronto | Weather: ECCC `climate-hourly` OGC API | `https://api.weather.gc.ca/collections/climate-hourly/items?f=json&CLIMATE_IDENTIFIER=6158731` (Toronto Intl A) | ECCC open data terms (Open Government Licence - Canada). Fields: `UTC_DATE`, `TEMP`, `PRECIP_AMOUNT`, `WIND_SPEED`, `WIND_DIRECTION`, `RELATIVE_HUMIDITY`, `*_FLAG`. No snow field in the hourly items probed; precipitation is often null. Use `datetime=` and `sortby=UTC_DATE` for incremental pulls (not yet tested). `climate-stations` collection exists for station lookup. |
| Montreal | BIXI GBFS 2.2 | `https://gbfs.velobixi.com/gbfs/2-2/gbfs.json` (the host `gbfs.bixi.com` does not resolve) | `license_url` is empty in `system_information`. Terms must be checked on the BIXI open data page. Timezone `America/Montreal`. |
| Montreal | Weather | ECCC `climate-hourly` (Montreal station, id not yet chosen) | As Toronto. |

Observations that affect the design:

- All three bike feeds are GBFS snapshots with a `last_reported` epoch per station, not trips. Usage must be
  derived from changes in `num_bikes_available`. Live feeds only give "now", so history comes from polling
  (compose scheduled profile) or, for Dublin, from the monthly CSV backfill.
- The Dublin CSV `last_reported` is a naive local-looking string (`2026-06-01 00:05:00`). Whether it is UTC or
  Europe/Dublin is **unverified**; make it a per-city config value and check against the live GBFS epoch.
- Dublin CSV rows are not sorted by time or station within a file.
- Toronto station_status has no top-level `version`; integers `is_renting` are 0/1 rather than booleans
  (Dublin uses booleans). BIXI has `num_ebikes_available`. The parser must normalise these.
- The Dublin GBFS station_information has `capacity`; Toronto and BIXI station_information was not probed yet.

## Decisions taken so far (not yet implemented)

- Storage RustFS 1.0.7, catalog Apache Polaris, Iceberg, Trino, dlt, dbt-trino, Superset: as in the brief.
- dlt to Iceberg: **not yet decided from docs.** My expectation, to be verified: open-source dlt has an
  `iceberg` table format for the filesystem destination via pyiceberg, and a REST-catalog route
  (`iceberg_rest`) that needs checking. If it is not production-ready, land Parquet in a RustFS landing bucket
  and append with a small pyiceberg loader into Polaris. Check the dlt docs before writing code.

## Resume checklist (in order)

1. `git checkout feat/lakehouse`; add `pyproject.toml` (uv, Python 3.12), `ruff`, `pytest`.
2. Read the dlt docs on Iceberg and decide; record the reason in the README.
3. Write the pure-Python parts first, with tests against `tests/fixtures/`: city config schema
   (`cities/dublin.yaml`, `toronto.yaml`, `montreal.yaml`), GBFS parser, Dublin CSV parser, Met Eireann and ECCC parsers,
   normalisation to `station`, `station_status`, `weather_hourly`, incremental state logic. Run `uv sync`, `ruff`, `pytest`.
4. Add the dlt pipeline and loader; `Dockerfile`; Makefile or uv CLI (`ingest`, `transform`, `bootstrap`).
5. Write `compose.yaml` following https://polaris.apache.org/guides/trino/ . Check image tags publish arm64 before pinning
   (RustFS 1.0.7, a Polaris release, Trino, Superset with the MCP server, Postgres). Memory limits for 16 GB.
6. dbt project (staging, intermediate, marts, tests, freshness); run `dbt parse` offline.
7. Superset bootstrap and MCP configuration per the Superset MCP docs; `docs/mcp.md` and `.mcp.json.example`.
8. GitHub Actions: ruff, pytest, dbt parse.
9. README with Mermaid, versions table, licences, limits; MIT `LICENSE`.
10. Later, on a machine with free memory: bring the stack up and verify each service, then tick off the
    "not run" list that this file will carry.

## Assumptions to verify later

- RustFS 1.0.7 image exists for arm64 and the tag name; S3 path-style access works with Polaris and Trino.
- Polaris release version, its Trino/RustFS guide still matches the current release.
- Superset version that ships the MCP server and the config option names.
- Whether `hly532.zip` (Dublin Airport) is reachable and its column layout.

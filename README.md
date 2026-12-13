# urban-mobility-lakehouse

An Apache Iceberg lakehouse on open bike-share and weather data from four cities, built to answer
one question: **how does weather change bike-share usage, and does it differ between cities?**

| City | Climate role | Usage data | One weather source |
|---|---|---|---|
| Toronto | cold, snowy | measured trips (7.8 million a year) | Open-Meteo ERA5 |
| Oslo | cold, wet | measured trips (1.2 million a year) | Open-Meteo ERA5 |
| Dublin | mild, rainy | **estimated** from station availability, plus measured cycle counters | Open-Meteo ERA5 |
| Buenos Aires | warm, sunny, southern hemisphere | measured trips (4 million a year) | Open-Meteo ERA5 |

Common window: 2024-01-01 to 2025-12-31, the two years that are complete in every city.

> **Status: code complete, not yet run end to end.** The Python code, the dbt project and the
> tests run offline and pass in CI. The container stack has never been started and the full trip
> files (about 1.3 GB) have never been downloaded; every service version, option name and endpoint
> below comes from documentation and light probes. What is verified and what is not is listed in
> [STATUS.md](STATUS.md).

## Why

Weather is the obvious driver of casual cycling, and every city's open data looks different:
Toronto, Oslo and Buenos Aires publish real trip files with different columns, time zones and
quirks; Dublin publishes no trips at all, only five-minute station availability. The interesting
part is making them comparable. The project treats a city as configuration (`cities/*.yaml`),
normalises every feed to one model at the edge, keeps everything downstream city-agnostic, and
labels what is measured and what is estimated. It also puts an AI-friendly surface on the result:
questions and dashboards through MCP, with a read-only warehouse role underneath.

What it can honestly say: how **hourly trip starts** move with temperature, rain and wind within
each city, after allowing for hour of day, weekday and month, and whether the size of that response
differs between cities. What it cannot say is in [Limits](#limits).

## Architecture

```mermaid
flowchart LR
  subgraph Sources
    TRIPS["Trip files<br/>Toronto zip, Oslo CSV,<br/>Buenos Aires zip"]
    DUB["Dublin availability<br/>(5-minute CSV + GBFS)<br/>and cycle counters"]
    GBFS["GBFS station lists"]
    OM["Open-Meteo<br/>ERA5 archive"]
  end

  subgraph Ingest["Python jobs (uv, dlt)"]
    ING["one pipeline,<br/>cities/*.yaml"]
  end

  subgraph Lakehouse
    POL["Apache Polaris<br/>Iceberg REST catalog"]
    PG[("Postgres<br/>catalog metadata")]
    S3[("RustFS<br/>S3 storage")]
    TR["Trino<br/>Iceberg connector"]
    DBT["dbt-trino<br/>staging, intermediate, marts"]
  end

  subgraph Consumers
    SS["Apache Superset"]
    MCP1["Trino MCP (read-only)<br/>+ dbt MCP (model context)"]
    MCP2["Superset MCP<br/>charts and dashboards"]
  end

  TRIPS --> ING
  DUB --> ING
  GBFS --> ING
  OM --> ING
  ING -- "Iceberg tables, bronze" --> POL
  POL --- PG
  POL -- "table metadata" --> S3
  ING -- "data files" --> S3
  TR -- "REST catalog" --> POL
  TR -- "reads and writes" --> S3
  DBT --> TR
  SS -- "bi_reader, SELECT on marts" --> TR
  MCP1 -- "bi_reader" --> TR
  MCP2 --> SS
```

Data flows in three layers, all Iceberg tables in one Polaris catalog (`lakehouse`):

| Layer | Written by | Contents |
|---|---|---|
| `bronze` | dlt | `station`, `trip`, `station_status` (Dublin only), `cycle_count_hourly` (Dublin only), `weather_hourly`, already in one common model with `city`, `source` and UTC timestamps |
| `staging`, `intermediate` | dbt | typed views, trip de-duplication, hourly trips per station, availability-based usage estimate for Dublin |
| `marts` | dbt | `dim_city`, `dim_station`, `fct_station_activity_hourly`, `fct_weather_hourly`, `fct_cycle_count_hourly`, `mart_usage_vs_weather`, `mart_dublin_proxy_vs_counters` |

The comparison itself is `mart_usage_vs_weather`: one row per city and UTC hour with trips, the
number of active stations, local time, a **hemisphere-aware season**, ERA5 weather, and a
`usage_index` against the same city's dry hours at the same local hour, weekday type and month.
Its `measurement` column says `trips` or `estimated_from_availability`.

## Components

| Component | Version | Role |
|---|---|---|
| [RustFS](https://github.com/rustfs/rustfs) | `1.0.7` | S3-compatible object storage |
| [Apache Polaris](https://polaris.apache.org) | `1.9.1` | Iceberg REST catalog (metadata in Postgres) |
| PostgreSQL | `17.6` | Polaris metadata store and Superset metadata |
| [Apache Iceberg](https://iceberg.apache.org) | via Trino 484 and PyIceberg 0.12.0 | Table format |
| [Trino](https://trino.io) | `484` | Query engine; file-based access control |
| [dlt](https://dlthub.com) | `1.33.0` | Ingestion, incremental state, Iceberg writes |
| dbt-core / dbt-trino | `1.12.8` / `1.12.0` | Transformations, tests, docs |
| dbt_utils | `1.4.2` | Generic tests |
| [Apache Superset](https://superset.apache.org) | `6.1.0` | BI, built-in MCP server |
| mcp-trino / dbt-mcp | `v4.3.1` / `2.10.4` | MCP servers for questions and model context |
| Python / uv | `3.12` / `0.13.14` | Jobs and tooling |

Every image tag was checked to publish a `linux/arm64` build. Nothing is tagged `latest`.

**Why RustFS and not MinIO.** The MinIO community edition went into maintenance mode and stopped
publishing images, so this project uses RustFS 1.0.7, the storage layer I standardise on.

## Data sources and licences

The project uses four cities and one weather source, over one common window (2024-01-01 to
2025-12-31, the two years that are complete in every city). Probe notes are in
[docs/data-sources.md](docs/data-sources.md); the reasoning is in
[docs/research/trip-data.md](docs/research/trip-data.md).

| City | Role | Usage data | Measured? | Weather |
|---|---|---|---|---|
| Toronto | cold, snowy | Bike Share Toronto ridership, yearly zip of monthly CSVs | trips | Open-Meteo ERA5 |
| Oslo | cold, wet | Oslo Bysykkel monthly trip CSVs | trips | Open-Meteo ERA5 |
| Dublin | mild, rainy | Dublinbikes 5-minute availability (Smart Dublin), plus Dublin City Council cycle counters | **estimated** from availability; counters measure all cyclists, not bike share | Open-Meteo ERA5 |
| Buenos Aires | warm, sunny, southern hemisphere | Ecobici trips, one zip per year | trips | Open-Meteo ERA5 |

Vancouver, Calgary, Austin, Montreal and every system without a licence that allows this use stay
out (see the research note).

### Licence review, and what each source requires

I read the full licence text or terms of each source before writing any ingestion code. The result
is that **no licence blocks the design**. None of this is legal advice.

| Source | Licence | Raw trips may be republished? | Attribution required (use this text) |
|---|---|---|---|
| Toronto trips (City of Toronto Open Data, publisher Toronto Parking Authority) | [Open Government Licence - Toronto](https://open.toronto.ca/open-data-licence/): copy, modify, publish, distribute, any lawful purpose | Yes, with attribution. Personal information and logos/trademarks are not covered by the licence; the trip rows are anonymous | "Contains information licensed under the Open Government Licence – Toronto." Link the licence where possible |
| Oslo trips (Oslo Bysykkel, operated by UIP Bauer Media Outdoor Norge AS) | [NLOD 2.0](https://data.norge.no/nlod/en/2.0): any use, including commercial | Yes, with attribution | "Contains data under the Norwegian licence for Open Government data (NLOD) distributed by Oslo Bysykkel." Link the licence, link the source, and state that the data was changed (we aggregate it). Do not present the result as endorsed by the licensor or as unchanged data |
| Buenos Aires Ecobici trips (Gobierno de la Ciudad de Buenos Aires, Secretaria de Transporte y Obras Publicas, dataset "Bicicletas Publicas") | [CC BY 2.5 AR](https://creativecommons.org/licenses/by/2.5/ar/) (Creative Commons Reconocimiento 2.5 Argentina), as stated in the dataset metadata and in the portal footer | Yes, with attribution; adaptations must say that the work was used | "Ecobici trips (Bicicletas Publicas), Gobierno de la Ciudad de Buenos Aires, Secretaria de Transporte y Obras Publicas, https://data.buenosaires.gob.ar/dataset/bicicletas-publicas, licensed CC BY 2.5 AR. Aggregated and joined to weather by this project." The licence also asks that the credit sits where comparable credits sit and is as prominent as them |
| Dublinbikes availability and Dublin City Council cycle counters (Smart Dublin) | CC BY (dataset metadata) | Yes, with attribution | "Contains data from Smart Dublin and Dublin City Council (dublinbikes-api, Cycle Counts DCC), licensed CC BY." The live GBFS feed is JCDecaux's Open Licence and is used for station metadata only |
| Weather (Open-Meteo, ERA5 reanalysis, `models=era5`) | [CC BY 4.0](https://open-meteo.com/en/licence) for the data; the free API is for non-commercial use | Derived data may be shared | "Weather data by [Open-Meteo.com](https://open-meteo.com/), contains modified Copernicus ERA5 data." A link to Open-Meteo must sit next to any displayed data. Fewer than 10 000 calls a day (this project makes a handful) |

Two things I could not complete, said plainly:

- The Buenos Aires portal's own terms page (`buenosaires.gob.ar/terminos-y-condiciones`) answered
  HTTP 403 and serves its text only through JavaScript, so I could not read it directly. I read the
  English version of the City's terms mirrored at `study.buenosaires.gob.ar`, the portal footer
  licence statement and the dataset's CKAN metadata, which all point to CC BY 2.5 AR. **Check the
  terms page by hand before publishing a dashboard.**
- The Toronto OGL and the Oslo and Buenos Aires statements describe rights over the data. They
  do not cover third-party content inside it (for example station names), and I did not research
  that.

**What this repository does with the data.** Raw trip files are **not committed**. The licences
would allow it (all three require only attribution), but 1.3 GB of CSV does not belong in git. Tests
use small synthetic files shaped like the real ones, including their quirks. The ingestion drops
Buenos Aires `id_usuario` (a user id) and `genero` (gender) at the edge, before anything is written,
because they describe riders and the project does not need them. Toronto `Bike_Id` and every
other column are kept. A published dashboard or export must carry the five attribution lines above.

Sources:
[Bike Share Toronto ridership data](https://open.toronto.ca/dataset/bike-share-toronto-ridership-data/),
[Oslo Bysykkel open data](https://oslobysykkel.no/en/open-data/historical),
[Buenos Aires Bicicletas Publicas](https://data.buenosaires.gob.ar/dataset/bicicletas-publicas),
[Smart Dublin dublinbikes dataset](https://data.smartdublin.ie/dataset/dublinbikes-api),
[Cycle Counts DCC](https://data.smartdublin.ie/dataset/dublin-city-centre-cycle-counts),
[JCDecaux open data](https://developer.jcdecaux.com),
[Open-Meteo](https://open-meteo.com/en/licence).

## Quickstart

Needs a container runtime with a compose implementation (rootless Podman or Docker), `make`, about
10 GB of free memory for the default services plus Superset, and about 1.3 GB of downloads for the
trip files. The Python tooling needs [uv](https://docs.astral.sh/uv/).

```sh
# 1. Core services: RustFS, Postgres, Polaris, bucket and catalog bootstrap, Trino
make up                       # COMPOSE="docker compose" make up   for Docker

# 2. Load data in bounded steps: one yearly zip per run for Toronto and Buenos Aires (200 MB each),
#    twelve months per run for Oslo, three history months per run for Dublin. Repeat a command
#    until its log shows no trips or history left to load; finished periods are never reloaded.
make ingest CITIES=oslo       # stations, 12 months of trips per run, ERA5 weather
make ingest CITIES=toronto    # stations, one year of trips per run, ERA5 weather
make ingest CITIES=buenos_aires
make ingest CITIES=dublin     # stations, live status, history months, cycle counters, weather
make backfill                 # the next Dublin availability months

# 3. Build and test the models
make transform                # dbt deps, seed, build (models and tests)

# 4. Optional: keep polling Dublin's live availability
make schedule                 # status every 5 minutes, the rest every hour (a no-op once loaded)

# 5. Superset and its MCP server
make up-bi
make superset-bootstrap       # registers the marts once dbt has built them
```

Endpoints (all bound to `127.0.0.1`): Trino `http://localhost:8080`, Polaris
`http://localhost:8181`, RustFS console `http://localhost:9001`, Superset `http://localhost:8088`
(admin / admin, local only), Superset MCP `http://localhost:5008`.

Query it:

```sh
make trino-cli
trino> SELECT city, season, precipitation_category,
              round(avg(usage_index), 2) AS usage_index, count(*) AS hours
       FROM lakehouse.marts.mart_usage_vs_weather
       WHERE precipitation_category <> 'unknown' AND usage_index IS NOT NULL
       GROUP BY 1, 2, 3 ORDER BY 1, 2, 3;
```

Without containers, `make check` runs ruff, the unit tests and `dbt parse`.

All default credentials (`rustfsadmin`, `root` / `s3cr3t`, `postgres`, the Superset admin) are
local-development demo values, marked as such in `compose.yaml`. Override them through `.env`
(see `.env.example`). Nothing secret is committed.

## MCP

Two servers with separate jobs, plus a third for BI. Details, example prompts and the guardrails
are in [docs/mcp.md](docs/mcp.md); a client config without secrets is `.mcp.json.example`.

- **Questions:** `mcp-trino` as the read-only `bi_reader` user, with `dbt-mcp` supplying model
  context (descriptions, columns, lineage).
- **Dashboards:** Superset's built-in MCP server, running as a limited `mcp_agent` user whose role
  can build charts and dashboards on the marts and nothing else.
- **Guardrails:** Trino access control makes `bi_reader` read-only on `marts` (this holds whatever
  any client sends), the dbt allowlist excludes `build`, `run`, `test` and `show`, Superset caps
  rows at 10 000, and every port is loopback-only.

## Design decisions and trade-offs

**dlt writes Iceberg straight into Polaris.** dlt's documentation describes the `filesystem`
destination with `table_format="iceberg"` using PyIceberg's `load_catalog`, with explicit support
for REST catalogs (`iceberg_catalog` section: `type = rest`, `uri`, `warehouse`). That makes the
planned two-step design (land Parquet in a bucket, then append with a PyIceberg loader) unnecessary:
dlt already does the equivalent, including table creation, schema evolution, and upserts. The cost
is that dlt's own state tables (`_dlt_loads`, `_dlt_pipeline_state`, `_dlt_version`) are written as
plain files beside the Iceberg tables in the same prefix. The fallback, if the Polaris integration
misbehaves when first run, is in STATUS.md.

**City is configuration.** One pipeline loops over `cities/*.yaml`. Each file names its bike-share
sources (trip files, a GBFS station list, optionally Dublin's availability history), optional cycle
counters and its one weather source. A pydantic model validates every file (timezones, https URLs,
unique source names, discriminated source types, hemisphere against latitude, every source carrying
its licence and attribution text), and unit tests pin that down. Adding a city means adding a
file, and a trip layout only if its columns are new.

**Normalise at the edge.** Parsers turn each feed into the same bronze models (`station`, `trip`,
`station_status`, `cycle_count_hourly`, `weather_hourly`) with explicit column hints so the Iceberg
schema is stable. Quirks are handled and tested there, on synthetic files shaped like the real
ones: Toronto's float station ids, three date formats and renamed headers; Oslo's UTC offsets and
missing trip id (synthesised from the trip plus a counter, so it is stable across runs); Buenos
Aires' byte order mark, Spanish headers and rider columns (never read); Dublin's counter headers
that change when a counter is replaced, and the repeated clock hour in October. dbt staging is
then per bronze table rather than per feed.

**Trips are landed raw, usage is derived in dbt.** Trips are appended once per finished file
period, not upserted: a year of Toronto is millions of rows, and a list of completed periods in dlt
state already makes a rerun a no-op. The cost is that a period that fails half way stays pending
and may load twice; `stg_trip` de-duplicates on (city, source, trip_id), and a dbt test checks the
result. Yearly zips are saved to a temporary file and read one CSV member at a time; monthly CSVs
are streamed. Rows are never held in memory all at once.

**One weather source.** Every city uses Open-Meteo's archive pinned to `models=era5` (not the
default `best_match`, which silently changes model for recent days). One method, one unit
convention and one licence mean the cities are comparable; mixing national gauges and forecast
products would make the comparison depend on each city's weather service. The price is that
precipitation is modelled everywhere (see Limits). The request window closes at the end of the
analysis window and the last ten days are re-fetched on every run, because ERA5 values are revised
after a few weeks.

**Local time and seasons.** Everything is stored in UTC. The weather fact converts to the city's
time zone (so daylight saving is right: Toronto's March change, Buenos Aires with none), and
`season` is the meteorological season of the city's hemisphere, December to February being summer
in Buenos Aires. The dry baseline behind `usage_index` is per city, calendar month, local hour and
weekday type, so growth between years and months does not read as a weather effect. A dry hour is
one with under 0.1 mm of modelled rain, because ERA5 reports trace rain in many hours.

**Measured and estimated usage stay apart.** `fct_station_activity_hourly` carries a `measurement`
column. For Toronto, Oslo and Buenos Aires `trips_started` is a count of real trips. For Dublin it
is the sum of drops in the number of bikes at a station between 5-minute snapshots: changes inside
an interval net out, changes of 10 bikes or more are treated as van rebalancing, gaps are ignored,
and out-of-service stations are skipped. Dublin's cycle counters are a separate measured series
(all cyclists on a few routes, not bike share), and `mart_dublin_proxy_vs_counters` lines the two
up so the estimate can be checked.

**Incremental by construction.** Dublin's live snapshots keep a per-station cursor in dlt state, so
polling an unchanged feed loads nothing. Dublin history, trip files and counter files keep a list of
completed periods and load a bounded number per run. Weather resumes from the last loaded hour minus
the overlap and loads with an upsert on its natural key. State lives in the destination, so the
ingest container is stateless.

**One Postgres, persistent Polaris.** The official Polaris guide uses an in-memory metastore, which
forgets the catalog on every restart while the data stays in the bucket. This project uses the
guide's JDBC and Postgres variant instead, with the bootstrap command the docs describe as
idempotent.

**Trino as the only door.** Ingest writes through Polaris and RustFS; everything else reads and
writes through Trino, whose file-based rules give `dbt` and `admin` full access and `bi_reader`
`SELECT` on `marts`. dbt materialises staging as views and everything else as tables with
`on_table_exists: drop`, which avoids relying on table renames through the REST catalog.

**No Airflow.** Orchestration is a Makefile, the `lakehouse` CLI (`bootstrap`, `ingest`,
`transform`) and a compose `schedule` profile that loops. For five tables and one pipeline that is
enough, and it keeps the failure surface small.



## Limits

State these next to any chart built on this data.

- **Precipitation is modelled, not measured.** ERA5 is a 0.25 degree grid (about 25 km), so each
  city gets the value of the cell nearest its centre, not a gauge reading. It smooths showers and
  reports light rain too often. In the sunny city, where rain is mostly short convective storms
  that reanalysis places badly, expect the rain effect to look weaker and noisier than it is. The
  hour-by-hour effect of rain is therefore a statement about the model's rain. Temperature is the
  more reliable variable. Nothing here has been checked against gauges.
- **Buenos Aires data arrives once a year.** The City publishes one zip per year, in January for
  the year before. 2024 and 2025 are complete; there is no 2026 until about January 2027, and the
  project does not poll that city's trips.
- **Seasons are reversed.** Compare `season`, never calendar month, across hemispheres. Buenos
  Aires has a mild winter and a hot summer, so its response to temperature sits in a different
  range from Toronto's and Oslo's.
- **Dublin is estimated.** There are no Dublinbikes trip files. The availability-based estimate
  nets out rides inside five minutes, so busy stations are undercounted, and rebalancing below the
  threshold is counted as riders. Never read Dublin's level against the other cities' trips.
- **Dublin's cycle counters measure all cyclists** on a handful of routes, not bike-share users.
  Several counters have long gaps and were replaced during 2026, so counter names change; the
  parser identifies a counter by its site and direction. Only site totals are used.
- **Dublin history timezone is unconfirmed.** The Smart Dublin CSV `last_reported` strings carry no
  zone. The config assumes UTC (`timestamp_tz`); the check against local commuter peaks is in
  STATUS.md.
- **Trips are demand that was met.** An empty station suppresses rides, and rain also changes
  whether bikes are rebalanced. The data is observational: events, holidays, transit disruption,
  school terms and system growth sit behind both weather and trips. The analysis window leaves out
  2020 and 2021 on purpose.
- **A case, not a sample.** Four systems with different operators, fleets (e-bikes), fares and
  station layouts. One sunny city is a case, not a class of cities.
- **Local-time quirks.** Toronto and Buenos Aires trip times have no offset. They are read in the
  city's zone; the one repeated hour in October is ambiguous and resolves to its first occurrence.
  Toronto's older files write dates like `01/01/2022`, read here as month first (not checked against a day above 12). Oslo has no member or casual flag.
- **Toronto GBFS and Oslo GBFS terms** for the live station lists were not reviewed; they are used
  only for station names, positions and capacity. Trip files, not the feeds, carry the licences
  listed above.
- **No small-file maintenance.** Polling every five minutes creates many small Iceberg files. Run
  `ALTER TABLE ... EXECUTE optimize` and snapshot expiry through Trino for anything long running;
  not automated here.
- **Local security model.** No authentication on Trino or the MCP endpoint; users are selected by
  name and only the loopback binding protects them. See [docs/mcp.md](docs/mcp.md).
- **Not run end to end.** See STATUS.md.

## Tests

```sh
uv sync --all-groups
uv run pytest        # about 160 tests, a few seconds, no network, no containers
uv run ruff check . && uv run ruff format --check .
uv run dbt deps --project-dir dbt --profiles-dir dbt && uv run dbt parse --project-dir dbt --profiles-dir dbt
```

What the unit tests cover:

- trip parsers on synthetic files shaped like the real ones (Toronto in its 2022 and 2025 layouts
  with float ids and a missing end station; Oslo with UTC offsets and identical trips; Buenos Aires
  with a byte order mark and rider columns that must not reach the model), including time zones
  across a clock change, zip members and unreadable rows;
- the cycle-counter parser on a wide file with changing headers, gaps and both clock changes;
- city configuration validation (timezones, URLs, duplicate sources, hemisphere against latitude,
  one weather source, ERA5 only, attribution present, the common window, trip period expansion);
- incremental logic: station cursors, completed periods, weather windows, overlap, closing date;
- offline dlt runs with fake HTTP for every resource: a second run extracts nothing new, a failing
  source is reported and retried without stopping the others, a weather rerun fetches only the
  overlap, and a full load into a local Iceberg catalog (dlt's SQLite fallback, no Polaris) proves
  the tables are valid and reruns add no rows;
- Polaris bootstrap payloads and idempotency against a mock server, and dlt's catalog config
  resolution;
- the dbt project: every model renders and parses as Trino SQL (sqlglot), seeds match the city
  configs, every model is documented, `dbt parse` succeeds without a warehouse, and **the models
  run on DuckDB over the fixtures** (`tests/dbt_duckdb.py`): every singular and generic dbt test in
  the project is executed and must pass, a station-id mismatch between trips and the live feed must
  trip its test, and specific facts are asserted (trips reconcile with the raw rows, local hour and
  season in each city, zero-filled hours, the dry threshold);
- `compose.yaml`: pinned images, loopback ports, memory limits, health checks, no committed secrets,
  and the Trino rules keep `bi_reader` read-only.

The DuckDB run proves the SQL logic, not the Trino dialect's behaviour or the Iceberg stack.

CI (`.github/workflows/ci.yml`) runs lint, format check, `dbt parse` and the tests, then validates
the compose file and builds the three images. It does not start the stack.

## Licence

MIT, see [LICENSE](LICENSE). The data keeps its own licences, listed above; a published dashboard
or export must carry the attribution lines in that section.

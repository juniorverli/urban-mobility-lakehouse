# urban-mobility-lakehouse

An Apache Iceberg lakehouse on open bike-share and weather data from Dublin, Toronto and Montreal,
built to answer one question: how does weather change bike-share usage, and does it differ between
cities?

> **Status: code complete, not yet run end to end.** The Python code, the dbt project and the
> tests run offline and pass in CI. The container stack has never been started; every service
> version, option name and endpoint below comes from documentation and light probes. The precise
> list of what is unverified, and the checklist to verify it, is in [STATUS.md](STATUS.md).

## Why

Weather is the obvious driver of casual cycling, and every city's open data looks different:
Dublin publishes five-minute history, Toronto and Montreal only live availability, and each has its
own weather source with its own units and gaps. The interesting part is making them comparable. The
project treats a city as configuration (`cities/*.yaml`), normalises every feed to one model at
the edge, and keeps everything downstream city-agnostic. It also puts an AI-friendly surface on the
result: questions and dashboards through MCP, with a read-only warehouse role underneath.

## Architecture

```mermaid
flowchart LR
  subgraph Sources
    GBFS["GBFS feeds<br/>Dublin, Toronto, BIXI"]
    HIST["Smart Dublin<br/>monthly CSV history"]
    MET["Met Eireann<br/>observations API"]
    ECCC["ECCC climate-hourly"]
    OM["Open-Meteo archive<br/>(gap fill)"]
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

  GBFS --> ING
  HIST --> ING
  MET --> ING
  ECCC --> ING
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
| `bronze` | dlt | `station`, `station_status`, `weather_hourly`, already in one common model with `city`, `source` and UTC timestamps |
| `staging`, `intermediate` | dbt | typed views, de-duplication, usage derivation, weather merged across sources |
| `marts` | dbt | `dim_city`, `dim_station`, `fct_station_activity_hourly`, `fct_weather_hourly`, `mart_usage_vs_weather` |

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

Needs a container runtime with a compose implementation (rootless Podman or Docker), `make`, and
about 10 GB of free memory for the default services plus Superset. The Python tooling needs
[uv](https://docs.astral.sh/uv/).

```sh
# 1. Core services: RustFS, Postgres, Polaris, bucket and catalog bootstrap, Trino
make up                       # COMPOSE="docker compose" make up   for Docker

# 2. Load data. Dublin history arrives one month per run; repeat to catch up.
make ingest CITIES=dublin     # stations, live status, one history month, weather
make ingest CITIES=toronto    # stations, live status, weather
make backfill                 # one more Dublin month

# 3. Build and test the models
make transform                # dbt deps, seed, build (models and tests)

# 4. Keep polling the live feeds (Toronto and BIXI only have "now")
make schedule                 # status every 5 minutes, the rest hourly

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
trino> SELECT city, precipitation_category, round(avg(usage_index), 2) AS usage_index, count(*) AS hours
       FROM lakehouse.marts.mart_usage_vs_weather
       WHERE precipitation_category <> 'unknown' AND usage_index IS NOT NULL
       GROUP BY 1, 2 ORDER BY 1, 2;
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

**City is configuration.** One pipeline loops over `cities/*.yaml`. Each file names its bike feed
(GBFS or a history CSV), its weather sources and their priority. A pydantic model validates every
file (timezones, https URLs, unique source names, discriminated source types), and unit tests
pin that down. Adding a city means adding a file, and a weather or bike parser only if the feed
shape is new.

**Normalise at the edge.** Parsers turn each feed into the same three bronze models
(`station`, `station_status`, `weather_hourly`) with explicit column hints so the Iceberg schema is
stable. Feed oddities (0/1 versus true/false flags, e-bike counts in three places, wind direction
in tens of degrees, pressure in kPa, padded strings) are handled and tested there. dbt staging is
then per bronze table rather than per feed.

**Incremental by construction.** Live snapshots keep a per-station cursor in dlt state, so
polling an unchanged feed loads nothing. Dublin history keeps a list of completed months and loads
a bounded number per run. Weather resumes from the last loaded hour with a small overlap and loads
with an upsert on its natural key, so overlap is harmless. State lives in the destination, so the
ingest container is stateless. Reruns are idempotent, and dbt de-duplicates as a second line.

**Weather sources have priorities.** ECCC's hourly precipitation amount was null for the whole
of November 2026 at both Canadian airports. Rather than analyse a column of nulls, each source
has a priority and `int_weather_hourly` takes each column from the best source that has a value.
Station observations win; Open-Meteo reanalysis fills gaps, and `precipitation_source` records which
one was used. For Toronto and Montreal that means precipitation is reanalysis, not a gauge.

**Usage is a proxy.** The feeds are availability snapshots. `bikes_taken` is the sum of drops in
`bikes_available` between consecutive snapshots of a station; `bikes_returned` the sum of rises. The
model ignores gaps longer than the cadence in fixed-interval history, ignores changes of 10 bikes or
more (assumed operator rebalancing), and ignores out-of-service stations. A day counts as covered
when it has enough snapshots; its quiet hours are zero-filled, because live feeds only emit a row
when a station reports again. `usage_index` compares an hour to the same city's dry hours at the
same local hour and weekday type, which removes most of the time-of-day effect.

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

- **Not a trip count.** Changes inside one snapshot interval net out, so busy stations are
  undercounted, and rebalancing below the threshold is counted as riders.
- **History depth differs by city.** Dublin has monthly history from Smart Dublin. Toronto and
  Montreal only expose the current state, so their series start when you start polling. Bike Share
  Toronto's trip files are not used. Cross-city comparisons need a few weeks of polling.
- **Dublin history timezone is unconfirmed.** The CSV `last_reported` strings carry no zone. The
  config assumes UTC (`timestamp_tz`); a check against the local commuter peaks is in STATUS.md.
- **Weather quality varies.** Dublin comes from one station plus a reanalysis grid cell; ECCC has no
  snow field and null precipitation; Open-Meteo trails real time by about six days, so the most recent
  days of Canadian precipitation are `unknown`. Met Eireann's historical station file would be the
  better Dublin source but its server timed out in every probe.
- **No small-file maintenance.** Polling every five minutes creates many small Iceberg files. Run
  `ALTER TABLE ... EXECUTE optimize` and snapshot expiry through Trino for anything long running; not
  automated here.
- **Local security model.** No authentication on Trino or the MCP endpoint; users are selected by name
  and only the loopback binding protects them. See [docs/mcp.md](docs/mcp.md).
- **Not run end to end.** See STATUS.md.

## Tests

```sh
uv sync --all-groups
uv run pytest        # about 100 tests, a few seconds, no network, no containers
uv run ruff check . && uv run ruff format --check .
uv run dbt deps --project-dir dbt --profiles-dir dbt && uv run dbt parse --project-dir dbt --profiles-dir dbt
```

What the unit tests cover:

- feed parsers against fixture samples captured from the real endpoints (Dublin, Toronto and BIXI
  GBFS; the Smart Dublin CSV; Met Eireann; ECCC), including unit conversions and missing values;
- city configuration validation (timezones, URLs, duplicate sources, filename match, wave filter);
- normalisation: the three cities produce the same status shape, and column hints match the models;
- incremental logic: station cursors, completed months, weather windows, overlap;
- offline dlt runs with fake HTTP: an extract proving a second run loads nothing new and a failing
  feed is reported without stopping the others, and a full load into a local Iceberg catalog
  (dlt's SQLite fallback, no Polaris) proving the tables are valid and reruns add no rows;
- Polaris bootstrap payloads and idempotency against a mock server, and dlt's catalog config
  resolution;
- the dbt project: every model renders and parses as Trino SQL (sqlglot), seeds match the city
  configs, every model is documented, and `dbt parse` succeeds without a warehouse;
- `compose.yaml`: pinned images, loopback ports, memory limits, health checks, no committed secrets,
  and the Trino rules keep `bi_reader` read-only.

CI (`.github/workflows/ci.yml`) runs lint, format check, `dbt parse` and the tests, then validates
the compose file and builds the three images. It does not start the stack.

## Licence

MIT, see [LICENSE](LICENSE). The data keeps its own licences, listed above.

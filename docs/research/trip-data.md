# Can the project stand on measured trip data?

Research note, 2026-12-12. Branch `feat/lakehouse`. No pipeline code was changed and no container was
started. Everything below comes from a few plain HTTP requests (headers, file listings, byte ranges
of zip files, first rows) plus the vendors' own pages. Where I did not check something it is listed
in [What I could not verify](#what-i-could-not-verify). Row counts are **estimates** (file size
divided by the average row length of a sample), not counts.

## Short answer

- **Yes for Toronto and Oslo.** Both publish real trip files (start and end time, start and end
  station, duration) under licences that allow reuse with attribution. Station ids in the trip
  files match the live GBFS ids (Toronto exactly in every id I checked; Oslo for 244 of the 246 stations that appear in December 2025 trips).
- **Montreal (BIXI) has the data but not a usable licence.** The files are good, but they carry no
  station id, no member type and no licence statement. I would keep it out until BIXI confirms in
  writing.
- **Dublin has no trip data.** I found none on Smart Dublin or data.gov.ie. Dublin can stay as an
  availability-only city, labelled as estimated, and it can gain a measured series: Dublin City
  Council's hourly cycle counters (CC BY). Those count all cyclists, not bike-share.
- **Weather: one source, Open-Meteo's archive pinned to ERA5**, for every city. Meteostat looks like
  a station source but, for Dublin and Toronto, its precipitation is a forecast model (see below).
  Precipitation will be reanalysis everywhere; say so on the dashboard.
- **The change is large for the fact table and small elsewhere.** New trip sources and a new
  hourly-trips fact; the weather side gets simpler; the platform (Polaris, Trino, Superset, MCP)
  does not change.

## 1. Trip files, city by city

### Toronto: Bike Share Toronto ridership data

| | |
|---|---|
| Where | [open.toronto.ca/dataset/bike-share-toronto-ridership-data](https://open.toronto.ca/dataset/bike-share-toronto-ridership-data/); CKAN `package_show?id=bike-share-toronto-ridership-data` on `ckan0.cf.opendata.inter.prod-toronto.ca`. Files at `https://opendata.toronto.ca/toronto.parking.authority/bike-share-toronto-ridership-data/bikeshare-ridership-<year>.zip` |
| Format | One zip per year. 2025: 12 monthly CSVs inside (`bikeshare_2025_01.csv` ...). 2026: one CSV (`bikeshare-ridership-2026.csv`, 945 MB unzipped). 2014 to 2019 were quarterly, from 2020 monthly. Earlier years are XLSX or differently laid out |
| Fields (2025, 2026) | `Trip_Id, Trip_Duration` (seconds), `Start_Station_Id, Start_Time, Start_Station_Name, End_Station_Id, End_Time, End_Station_Name, Bike_Id, User_Type` (`Member` / `Casual`), `Bike_Model` (`ICONIC` / `EFIT`). Times are local, no offset |
| Schema drift | The 2022 file has `Trip  Duration` with two spaces, times as `01/01/2022 00:02`, user types `Annual Member` / `Casual Member`, and no `Bike_Model`. The 2026 file writes `End_Station_Id` as a float (`7037.0`). The parser has to cope with all of these |
| Period | 2014 to now. The 2026 zip was last modified 2026-12-08 |
| Cadence | "Monthly" in the dataset metadata; `last_refreshed` 2026-12-08; the 2024, 2025 and 2026 zips all changed that day |
| Sizes | Zips: 2022 117 MB, 2023 143 MB, 2024 206 MB, 2025 227 MB, 2026 204 MB. 2025 unzipped: 1.07 GB (summed from the zip directory) |
| Licence | Open Government Licence - Toronto (dataset metadata `license_id: open-government-licence-toronto`). Allows copying, modifying, distributing, commercial use. Attribution: [`Contains information licensed under the Open Government Licence – Toronto`](https://open.toronto.ca/open-data-licence/) unless the provider names another statement. Publisher: Toronto Parking Authority |
| Station ids vs GBFS | Match. GBFS `station_id` is `"7000"` etc.; the 8 trip ids I looked up (7772, 8147, 7007, 7003, 8001, 7945, 7997, 7434) all exist in the live `station_information` |
| Not in the file | Weather, trip purpose, route. No GPS in the trip rows (station names only) |

Rows per year (estimate): about **7.8 million** for 2025 (1.07 GB divided by 137 bytes per row in a
13 663-row sample). 2026 to date: about 6.8 million.

### Montreal: BIXI open data

| | |
|---|---|
| Where | [bixi.com/en/open-data](https://bixi.com/en/open-data). Files on `cdn.bixi.com/wp-content/uploads/...`, for example `2026/02/DonneesOuvertes2025_010203040506070809101112.zip` |
| Format | One zip per year, one CSV inside. 13 years listed, 2014 to 2026. The 2014 to 2021 files are named `Historique-BIXI-<year>.zip` and I did not open them |
| Fields (2023 to 2026) | `STARTSTATIONNAME, STARTSTATIONARRONDISSEMENT, STARTSTATIONLATITUDE, STARTSTATIONLONGITUDE, ENDSTATIONNAME, ENDSTATIONARRONDISSEMENT, ENDSTATIONLATITUDE, ENDSTATIONLONGITUDE, STARTTIMEMS, ENDTIMEMS`. Times are epoch milliseconds (so UTC, unambiguous). **No station id, no member/casual flag, no duration column (derive it), no bike type** |
| Gaps in the sample | In the first 14 527 rows of the 2025 file, 6 008 (41 percent) have an empty end station and end time. The file is not time-sorted, so this prefix may not be representative. I did not read the whole file to find out |
| Period | 2014 to 2026-10 (the 2026 zip, modified 2026-11-30, has 10 months in its name) |
| Cadence | The current year is replaced as a whole (2026 file 2026-11-30; 2025 file 2026-02-09) |
| Sizes | 2023: 372 MB zip, 1.96 GB CSV. 2024: 500 MB zip, 2.59 GB. 2025: 317 MB zip, 2.80 GB. 2026 (Jan to Oct): 277 MB zip, 2.60 GB |
| Licence | **Not stated.** The open-data page has no licence text. BIXI's [website terms](https://bixi.com/en/website-terms/) (Article 4) allow reproducing and using "Website Content" only for non-commercial purposes, unmodified, crediting BIXI, and require BIXI's written consent for anything else. Whether the data files count as Website Content is not stated. Aggregating to hourly counts is a modification |
| Station ids vs GBFS | **There are no ids.** Join by station name or by coordinates to the GBFS `station_information` (`station_id`, `short_name`, `name`, `lat`, `lon`). In a sample of 6 names, 5 exist in the live GBFS; the one that does not (`Parc Émilie-Gamelin (St-Hubert / de Maisonneuve sud)`) looks renamed or retired, so a name join loses some trips and needs a coordinate fallback |

Rows per year (estimate): **14 to 17 million**. The 2025 file is 2.80 GB; the average row in my
sample is 161 bytes, but that sample is skewed by the empty-end rows (rows with an end are about 190
bytes).

### Dublin: no trip files

I queried the Smart Dublin CKAN API (`package_search` for `dublinbikes`, `bike`, `bikes`, `cycle`,
`trip`, `journey`) and the data.gov.ie CKAN API (`dublinbikes`, `bike share`). Findings:

| Dataset | What it is | Licence |
|---|---|---|
| [`dublinbikes-api`](https://data.smartdublin.ie/dataset/dublinbikes-api) | Live GBFS plus monthly **station availability** history (5-minute rows), 74 resources, July 2018 to June 2026. This is what the repo already uses. No trips | CC BY |
| [`dublin-city-centre-cycle-counts`](https://data.smartdublin.ie/dataset/dublin-city-centre-cycle-counts) ("Cycle Counts DCC") | **Measured hourly counts of cyclists** from Dublin City Council and NTA counters. One CSV per year (2019 to 2025) plus a 2026 file that is replaced as the year goes on. See below | CC BY |
| `bike_share_figures_2022_2024_fcc`, `bike_share_figures_2025_2028_fcc` | Fingal County Council counts of rentals for the dockless Bleeper and Tier schemes (ArcGIS Hub CSV). Fingal only, not Dublinbikes. I did not open the CSV | CC BY 4.0 |
| `bleeperbike`, `moby-bikes` | Dockless bike GBFS plus monthly bike *location* history. No trips | CC BY |
| NTA169 to NTA171 on data.gov.ie | Survey tables on whether people who cycle use a shared bike scheme. Not usable as hourly data | CC BY 4.0 |

I found no Dublinbikes trip, journey or per-station usage file. This is a negative result from the
search terms above, not proof that none exists elsewhere (for example in council reports or on
request).

**The Dublin City Council cycle counters, in detail.** `Cycle Counts 1 Jan - 2 Oct 2026` (CSV,
598 KB, last changed 2026-10-12; a later XLS to 2 Nov exists): wide format, one row per hour
(`Time` as `01/01/2026 00:00`, local), 27 columns of counters and directions, 7 344 hourly rows for
1 January to 2 November. The locations file lists 8 counter sites (Guild Street, Grove Road Totem,
Clontarf James Larkin Rd, Clontarf Pebble Beach, College Green, Griffith Avenue, Richmond Street,
and others). Quality is uneven: in the 2026 file Richmond Street Outbound has data for 1 752 of
7 344 hours, North Strand N/B for 3 904, Drumcondra for 5 736; Clontarf and Grove Road are near
complete. Column names change when a counter is replaced (the 2026 names contain "Replacement
Counter Required 03.09.26"), so a parser must map by counter, not by header text. These count all
cyclists on the route, not bike-share users.

## 2. If Dublin has no trip data: the options

| Option | What you get | Cost | My view |
|---|---|---|---|
| **A. Dublin stays, availability-only, labelled estimated** | The owner's own city stays. The proxy already exists (`int_station_usage`) | The weakest numbers sit in the home city. Rebalancing, and the netting-out of rides within a 5-minute interval, stay as caveats | Keep, but never plot it as if it were trips |
| **A+. As A, plus the DCC cycle counters as a measured Dublin series** | A measured Dublin series that is weather-sensitive. Lets the project check the proxy against a measurement (correlate the estimated bike-share usage with nearby counters hour by hour) | One more small source (about 1 MB per year, CSV wide format, awkward headers) and one more fact table at a different grain (counter-hour, not station-hour) | **Recommended.** Say plainly: counters measure cycling, not Dublinbikes |
| B. Replace Dublin with another cold-climate city that has trips | Measured trips in every city | The owner lives in Dublin; loses the local angle | Not needed: Oslo can be added next to Dublin, not instead of it |
| C. Drop Dublin | Simplest | Loses the local relevance and the only 5-minute history source | No |

### Candidate replacement or extra cities

| City | Trip data | Period and cadence | Licence | Station ids vs GBFS | Verdict |
|---|---|---|---|---|---|
| **Oslo Bysykkel** | Monthly CSV and JSON at `https://data.urbansharing.com/oslobysykkel.no/trips/v1/YYYY/MM.csv`, [listed here](https://oslobysykkel.no/en/open-data/historical). Fields: `started_at, ended_at` (UTC, `+00:00`), `duration` (s), `start/end_station_id`, name, description, latitude, longitude. No trip id, no user type, no bike type | April 2019 to now; the current month is "Updated daily" (December 2026 page entry). 2025: 12 files, 230.6 MB total (2.1 MB in January, 36.7 MB in August). Dec 2025 has 24 317 trips (I downloaded that file, 4.6 MB) | [NLOD 2.0](https://data.norge.no/nlod/en/2.0) (the history page links it). Any use, including commercial, with attribution `Contains data under the Norwegian licence for Open Government data (NLOD) distributed by [licensor]`, a link to the licence and the source, and a note if changed. NLOD 2.0 allows relicensing combined works under CC BY 4.0 | Match for 97.3 percent of station references in Dec 2025 (47 304 of 48 634; 2 of the 246 station ids in the trips are no longer in the live GBFS) | **Add.** Cold, wet, trips in winter too (every day of Dec 2025 had at least 87 trips), clear licence, daily updates, small |
| Bergen Bysykkel | Same format and licence (`bergenbysykkel.no/en/open-data/historical`, 2018 to now) | **Bergen City Bike ceased operations on 1 November 2026** (banner on the page, checked 2026-12-12), so there is no live feed to pair with | NLOD 2.0 | not checked | History only; skip |
| Helsinki (HSL city bikes) | Monthly CSV `dev.hsl.fi/citybikes/od-trips-<year>/<year>-<month>.csv`: `Departure, Return` (local ISO, no offset), station id and name, distance (m), duration (s). Rows are in reverse time order | **April to October only** (winter closure), 2016 to 2025. 2025: 221.6 MB over 7 months. The 2026 files returned 404 on 2026-12-12; the 2025 files appeared on 2025-12-18, so it is released after the season | [HSL's open data page](https://www.hsl.fi/en/hsl/open-data): CC BY 4.0, with the note that the OD data is owned by City Bike Finland. Cite the owner and the delivery time | I found no public GBFS feed (the Digitransit API answered 401 without a key). Station ids are 3-digit codes. Not joined | No winter data, so it cannot show the cold effect; skip |
| Boston Bluebikes | Monthly zip at `s3.amazonaws.com/hubway-data/YYYYMM-bluebikes-tripdata.zip`. Fields: `ride_id, rideable_type, started_at, ended_at, start/end station name and id, lat/lng, member_casual`. 2025: 194 MB of zips for 12 months; Jan 2026 to Nov 2026 are published (latest 2026-12-07) | 2011 to now, monthly, about 4 to 7 million trips a year (estimate) | [Data License Agreement](https://www.bluebikes.com/data-license-agreement): free, perpetual, but you may not "host, stream, publish, distribute, sublicense, or sell the Data as a stand-alone dataset" (analyses and reports for non-commercial purposes are allowed); no implying endorsement | Match through `short_name` (9 379 of 9 386 references in a sample). The GBFS `station_id` is a different numeric string | Good data, but a public repo must not carry raw trips. Possible as an extra, not now |
| Chicago Divvy | Monthly zip at `divvy-tripdata.s3.amazonaws.com/YYYYMM-divvy-tripdata.zip`, same columns as Bluebikes; 2025: 214 MB of zips; published to Nov 2026 | 2013 to now, monthly | [Same agreement text](https://divvybikes.com/data-license-agreement) | **About half the rows in my sample (2 699 of 5 450) have no station id** (electric bikes left outside stations), so station-level facts are weak | Skip |
| Minneapolis | I could not reach it: `niceridemn.com/system-data` redirected to `niceridemn.com`, which currently serves an unrelated gambling page | | | | Not assessed |

## 3. Weather: one source for every city

### Why not mix national services

What the repo uses today and what the probes found:

| Source | Used for | Licence | Problem found |
|---|---|---|---|
| Met Éireann observations API | Dublin | CC BY 4.0 for most data, custom terms for some live data (not confirmed for this API) | Only the last 48 hours; the history file (`hly532.zip`) timed out in every probe per STATUS.md |
| ECCC `climate-hourly` | Toronto, Montreal | Open Government Licence - Canada | `PRECIP_AMOUNT` null for all of November 2026 at both airports (per STATUS.md); no snow field |
| Open-Meteo archive | Gap fill | CC BY 4.0 | Reanalysis, not a gauge |

Oslo would add a fourth service (MET Norway's Frost API needs a client id; I did not probe it).
Four national sources means four parsers, four unit conventions and four patterns of gaps, and the
"best source per column" merge in `int_weather_hourly` would decide the result city by city.

### Open-Meteo archive vs Meteostat

| | Open-Meteo archive | Meteostat |
|---|---|---|
| What it is | Reanalysis on a grid (ERA5 about 25 km; the response gives the grid cell, for example Dublin 53.392, -6.171, 11 m) | Station data merged from NOAA, DWD, Environment Canada and others, plus model fill |
| Access | `https://archive-api.open-meteo.com/v1/archive`, no key, JSON. The service answers for 1940-01-01 (normal response; I did not check the values) | `https://data.meteostat.net/hourly/<year>.parquet`: one Parquet per year **for all stations**: 2019 477 MB, 2024 992 MB, 2025 1.07 GB, 2026 860 MB (modified 2026-12-12). No key. DuckDB can read single stations with HTTP range requests (I did this) |
| Licence | [CC BY 4.0 for the data](https://open-meteo.com/en/licence); [free API only for non-commercial use](https://open-meteo.com/en/terms), under 10 000 calls a day. A link to Open-Meteo is required next to where the data is displayed | [CC BY 4.0, "even commercially"](https://meteostat.net/docs/license), credit Meteostat and its providers |
| Latency | `models=era5`: last value was 6 days behind (2026-12-06 when I asked on 2026-12-12). Default `best_match` has no gap to the current day, because it switches to ECMWF IFS for recent days (so the model changes silently inside the series). `era5_land` returned no precipitation at all for the window I tried | Daily to monthly files, updated the same day (2026 file 12 hours old) |
| Precipitation | Complete, modelled | **Present for 95 to 99 percent of hours, but not measured at Dublin and Toronto**: see next paragraph |
| Same method everywhere | Yes | No: the source differs per station and per hour |

The Meteostat check, run with DuckDB against the 2025 and 2026 files for Dublin Airport (03969),
Toronto Pearson (71624), Montreal Trudeau (71627), Oslo Blindern (01492), Helsinki-Vantaa (02974)
and Boston Logan (72509): temperature is a real observation (Toronto `eccc_hourly`, Dublin
`ghcnh`), but the precipitation column's `prcp_source` is `dwd_mosmix` for **100 percent** of the
2025 Dublin Airport hours (8 528) and Toronto Pearson hours (8 532), and for all 720 hours of
November 2026 at Toronto and Montreal. MOSMIX is, to my knowledge, a DWD forecast product, so this
is a model value, not a gauge. It also disagrees with ERA5: Toronto November 2026 total 95.3 mm in
Meteostat against 67.6 mm in ERA5 at a nearby grid point (different points, so a hint, not an error
bar). Oslo Blindern is mostly DWD observation data (6 563 hours of `dwd_poi`); Boston is
`isd_lite` plus model.

**Recommendation: Open-Meteo archive with `models=era5` for every city.**

- One method, one licence, one parser (already in the repo: `type: open_meteo`), hourly, UTC.
- Every city's precipitation has the same character. That is what a comparison between cities
  needs; a mix of gauges and forecasts would not be comparable.
- Treat the last 6 days as not yet available (the project already has `unknown` for those).
  Re-fetch with a rolling 10-day window so values that ERA5 revises are corrected.
- Choose one grid point per city (the centroid of the stations, not the airport) and record it in
  the city config.
- State on the dashboard that precipitation is modelled hourly rainfall on a grid. ERA5 is known
  to produce light rain too often and to smooth showers; I did not measure this bias here.
- Optional later check: compare ERA5 against an observation (for example Oslo Blindern or Toronto
  temperature) in a notebook. Not needed to ship.

### Licence terms that matter for a public repository

| Source | What it lets you do | What you must do | Watch out for |
|---|---|---|---|
| Open-Meteo archive | Share and adapt (CC BY 4.0), also redistribute derived data | Credit, link to the licence, say if changed, and put a link to open-meteo.com next to any display of the data | The free API is for **non-commercial** use. A public portfolio repo with no ads or subscription fits Open-Meteo's own examples, but a dashboard that later carries ads or a paid tier would not. Do not exceed 10 000 calls a day (this project needs a handful) |
| Toronto trips | Any use, including commercial, copy, modify, distribute | The attribution statement above | "Information not accessible ... personal information" are excluded; trip rows are anonymised |
| Oslo trips | Any use | NLOD attribution with link and "changed" note | None found |
| Meteostat (if ever used) | CC BY 4.0 | Credit Meteostat and its providers | Precipitation is partly a model |
| BIXI | Unclear | Written permission | The website terms say non-commercial and unmodified only |
| Bluebikes, Divvy | Analysis and non-commercial reports | Do not publish the raw trips as a dataset; do not imply endorsement | Test fixtures and sample CSVs in the repo count as distribution; keep them out |
| Smart Dublin datasets | CC BY (Dublinbikes, cycle counts) | Credit Dublin City Council and Smart Dublin | The JCDecaux GBFS feed has its own Open Licence |

The repository itself holds code only, so it is not distributing any of this. The licences start to
matter at three points: **test fixtures** (small trip excerpts are fine for Toronto and Oslo, not
for BIXI, Bluebikes or Divvy), **screenshots and published dashboards**, and **any published
Parquet or CSV export**. The README's table should list the exact attribution text for each source.
None of the above is legal advice.

## 4. What changes in the repository if trips become the fact table

Based on the files in the repository as of commit `394d018`.

### What stays

- The platform: compose, Polaris, RustFS, Trino, access control, Superset, MCP, Dockerfiles, CI.
- City as configuration (`cities/*.yaml`, `cities.py`), the dlt-to-Polaris path, `incremental.py`
  (completed-months state is what Toronto and Oslo need, the same as Dublin history),
  `dlt_config.py`, `http.py`.
- `WeatherHourly`, the Open-Meteo parser, `stg_weather_hourly`, `fct_weather_hourly`, `dim_city`,
  `dim_station`'s shape, the weather bands and `precipitation_category`.
- The Dublin availability chain (`stg_station_status`, `int_station_status_deduped`,
  `int_station_usage`, `int_covered_city_days`, `int_station_bounds`), now used by one city only.

### What changes

| Area | Change |
|---|---|
| dlt sources (`src/urban_mobility/sources/`) | New `trips_csv` bike-share type with per-city column maps. Toronto: stream the yearly zip, read monthly CSVs, normalise the three date formats, user types and the float station id. Oslo: monthly CSV; no trip id, so build one from start time, end time and stations plus a row counter. BIXI later: epoch-ms times, name-based station mapping. About 3 small modules. |
| `models.py` | New `Trip` model and column hints: `city, source, trip_id, started_at, ended_at (UTC), start_station_id, end_station_id, duration_s, user_type, bike_type` (nullable where a feed lacks them). |
| City configs | `toronto.yaml`: add the trips source, drop ECCC and the GBFS usage role. New `oslo.yaml`. `dublin.yaml`: weather becomes Open-Meteo only; mark the bike source `measurement: estimated`. `montreal.yaml`: unchanged and still excluded. A pydantic variant for the trips source type. |
| Weather sources | Remove the ECCC and Met Éireann parsers, their fixtures and tests, and `weather_source_priority.csv` (a single source needs no priority). `int_weather_hourly` shrinks to a pass-through. |
| dbt | New `stg_trip`, `int_trip_hourly` (starts, ends, minutes ridden, by hour and station, by user type). `fct_station_activity_hourly` is rebuilt as a union of trips (Toronto, Oslo) and the availability proxy (Dublin) with a `measurement` column (`trips` or `estimated_from_availability`). `mart_usage_vs_weather` switches to `trips_per_station`; its dry-hour baseline should also be fixed per city and month, because systems grow year over year. |
| Tests | New parser tests with small real excerpts for Toronto and Oslo (including the old Toronto layouts), config tests for the new type, dbt tests (unique `trip_id`, `ended_at >= started_at`, duration matches times within tolerance, hourly starts reconcile with raw rows, trip stations exist in `dim_station`). `tests/test_weather.py`, ECCC and Met Éireann fixtures are removed. `test_dbt_project.py` counts change. |
| Docs | README (the "usage is a proxy" and "Limits" sections), STATUS.md, `docs/data-sources.md`. |

Size, my estimate and not measured: roughly 500 to 800 new lines of Python, 150 to 250 lines of
removed Python and fixtures, about 6 dbt models touched or added, about 400 new lines of tests. Two
to three working days including a first real run, since the stack has never been run end to end.

### What the question can honestly claim afterwards

With trips as the fact table for Toronto and Oslo, and ERA5 for all cities:

- It can say how **hourly trip starts** move with temperature, rain and wind **within each city**,
  after allowing for hour of day, weekday, month and year, and compare those effects between
  Toronto and Oslo. That is a measured outcome against a modelled weather variable.
- It can say whether the two cities differ **in size and shape of the response** (for example the
  drop per millimetre of rain, or the temperature below which trips collapse), and by member type
  in Toronto only (Oslo has no user type).
- It can show Dublin's estimated bike-share series and the measured cycle counters side by side,
  and report how well the proxy tracks the counters.

It cannot claim:

- **Causation.** This is observational. Events, holidays, transit disruption, school terms and
  system growth sit behind both weather and trips. 2020 and 2021 should be excluded.
- **Demand.** Trips are demand that was met. An empty station suppresses rides, and rain also
  affects whether bikes are rebalanced.
- **Point weather.** ERA5 is a grid cell and smooths showers; precipitation is modelled everywhere.
- **A general statement about "cities".** Two measured cities (three with BIXI) is a comparison of
  two systems with different fleets, prices, e-bike shares and seasons, not a sample of cities.
- **Dublin on the same footing.** Dublin stays labelled as estimated.

## 5. Volumes for a laptop run

Estimates from file sizes. Toronto and Oslo rows come from a measured sample row length; the others
are rougher.

| Source | Rows per year (est.) | Download per year | Unzipped / on disk |
|---|---|---|---|
| Toronto trips | about 7.8 million (2025); 2026 to date 6.8 million | 227 MB zip (2025) | 1.07 GB CSV |
| Oslo trips | about 1.2 million (2025; 230.6 MB at about 195 bytes a row; Dec 2025 counted exactly: 24 317) | 231 MB (plain CSV, no zip) | 231 MB |
| BIXI trips (if allowed) | 14 to 17 million | 317 MB zip (2025) | 2.8 GB CSV |
| Helsinki (not recommended) | about 2.5 million (221.6 MB, April to October) | 222 MB | 222 MB |
| Bluebikes (not recommended) | about 4 to 7 million | 194 MB zips | about 1.1 GB |
| Divvy (not recommended) | about 6 million | 214 MB zips | about 1.1 GB |
| Dublin availability history | about 12 million (115 stations x 288 snapshots a day x 365; per STATUS.md about 1 million a month, 70 to 80 MB a month) | about 0.9 GB | |
| Dublin cycle counters | about 8 760 rows a year (wide), ~0.6 to 0.8 MB | | |
| Weather, per city | 8 760 hourly rows a year per source | one request a year | |

**A two-year run (2024 and 2025) for Toronto and Oslo:** about 17 million raw trip rows, a download
of around 0.9 GB (Oslo 2024 not checked; assumed similar to 2025), against the stack's 10 GB budget.
Raw trips as Parquet in Iceberg should be a few hundred MB (not measured). The hourly facts are
bounded by stations times hours: Oslo at most about 250 x 8 760 = 2.2 million per year, Toronto at
most about 1 100 x 8 760 = 9.6 million per year but much fewer in practice because many stations are
idle at night. Adding Dublin's 5-minute history for the same two years adds about 24 million rows,
which is the largest table and already in the plan.

Memory: the existing 2 GB ingest limit is fine if CSV is streamed (read the zip member in chunks,
write per month). Do not load a 1 GB CSV with pandas.

An option that would also help with licences: aggregate to hourly station counts in Python at the
edge and land only those. That cuts rows by a factor of 10 to 20 and removes any redistribution
question for Bluebikes or Divvy, but gives up the raw-trip dbt tests and any later question about
trip length or origin-destination pairs. I would land raw trips for Toronto and Oslo (the licences
allow it) so dbt can test them.

## What I could not verify

- **Whole files.** I read file listings, headers, byte ranges and first rows. Only Oslo's December
  2025 file was downloaded in full. All row counts are estimates. (One probe also pulled about 55 MB
  of the Toronto 2025 zip by mistake, because of a malformed byte range, before timing out.)
- **BIXI:** how many rows across a whole year lack an end time; whether the open-data CSVs fall
  under the website terms; what BIXI would permit. I did not contact BIXI. The 2014 to 2021 files
  were not opened.
- **Toronto:** the time zone of the trip times (assumed local Eastern; the clock change in November
  makes one hour ambiguous); the 2020 and 2021 layouts (my probe of the 2020 zip failed to parse);
  which months the 2026 file ends with; whether the Parking Authority removes short or staff trips.
- **Oslo:** whether trips shorter than a threshold are removed; behaviour in months when the system
  pauses (none seen in 2025, every month had trips).
- **Helsinki:** the live feed; station id mapping; the ownership terms behind the CC BY statement.
- **Fingal bike share figures:** the content of the CSV.
- **Minneapolis, MET Norway Frost, FMI:** not assessed (the Minneapolis site is unreachable or
  hijacked; the other two were not probed).
- **Meteostat:** only nine stations and two years were sampled, and I assume `dwd_mosmix` is the
  DWD forecast product from its name.
- **Open-Meteo:** accuracy against gauges is untested; I did not read the 1940 values; the
  non-commercial rule is as the terms page states it and I did not ask them about this project.
- **Licences:** read as published, not reviewed by a lawyer. The Bluebikes and Divvy agreements
  were read in full on their pages; the BIXI website terms only in Article 4.
- **Dublin station ids** between the history CSV and GBFS were not re-checked here (the repo already
  uses them).

## Decisions for the owner

1. **Fact table.** Move Toronto and Oslo to measured trips, keep Dublin as estimated? (Recommended.)
2. **Dublin measured series.** Add the DCC cycle counters as a measured Dublin series and a check on
   the proxy? (Recommended; it is a different grain and measures cycling, not bike-share.)
3. **Montreal.** Hold until BIXI answers in writing, ask them now, or drop it from the plan? BIXI
   has the best data volume but no station id and no licence.
4. **Oslo.** Add as the second trip city (NLOD 2.0, daily updates, cold)? Alternative: stay with
   Toronto only, and have a one-city claim.
5. **Weather.** Accept Open-Meteo ERA5 for every city, including modelled precipitation, and drop
   ECCC and Met Éireann? (Recommended.) Or keep the national sources where they are measured
   (temperature) and use ERA5 only for precipitation?
6. **Raw or aggregated.** Land raw trips for Toronto and Oslo, or only hourly station counts?
7. **Scope.** Which years: 2024 and 2025 complete years only, or from 2022? Exclude 2020 and 2021.
8. **Dashboard text.** Agree the attribution wording and the "estimated" label for Dublin.

## Probe log

All requests were plain GETs or HEADs with a generic user agent, no credentials. Main endpoints:
Toronto CKAN `package_show`, the three Toronto zips (byte ranges), `bixi.com/en/open-data` and the
BIXI zips on `cdn.bixi.com` (HEAD and byte ranges), `bixi.com/en/website-terms/`, Smart Dublin and
data.gov.ie CKAN search and `package_show`, the Smart Dublin cycle-count CSVs, `oslobysykkel.no`
and `bergenbysykkel.no` history pages, `data.urbansharing.com/.../trips/v1/...csv` (HEAD and one
full file), `gbfs.urbansharing.com/oslobysykkel.no`, `dev.hsl.fi/citybikes/...` (HEAD), the Bluebikes
and Divvy S3 listings and licence pages, the Toronto, BIXI, Bluebikes and Divvy GBFS station lists,
`archive-api.open-meteo.com/v1/archive` for seven cities, `open-meteo.com` licence and terms,
`meteostat.net` docs and `data.meteostat.net/hourly/<year>.parquet` (HEAD and DuckDB range reads).

---

# Follow-up, 2026-12-13: Vancouver, Calgary and a sunny city

Question from the owner: does Vancouver or Calgary have open bike-share trips, and is there a sunny
city with open trips, so the project can contrast a cold or rainy city with a sunny one? Same method
as above: light probes (headers, listings, byte ranges, first rows, SODA and CKAN API queries), no
large downloads, no code changes, no containers. Row counts are again estimates unless marked
"exact". Climate numbers are one year (2025) of ERA5 and indicative only.

## 6. Short answer

- **Vancouver (Mobi)** publishes trip files, but they are the weakest of the clean-looking
  candidates: hours are rounded, the licence forbids publishing any part of the data, the files sit
  on Google Drive, and I could not reach the GBFS feed. Worth adding only as an optional fifth city.
- **Calgary has no bike share.** The city's open data holds scooter locations from Lime and Bird,
  and only the latest 15-minute snapshot, not trips.
- **Best sunny city: Buenos Aires (Ecobici)**, on data quality and licence: CC BY 2.5 AR, trip files
  with end times, about 3.6 to 4.2 million trips a year, station ids that match the live GBFS feed.
  **Austin is the runner-up** with the cleanest licence (public domain) and an API, but only about
  370 000 trips a year and ids that do not match GBFS.
- **Los Angeles is the sunniest** (11.1 hours a day in ERA5) but states no data licence and has
  about 0.4 to 0.5 million trips a year. **Mexico City and Guadalajara** have large, current files
  but no stated licence and personal columns. **Madrid and Barcelona** have no usable trip files.
  **Australia** has none.
- **Open-Meteo ERA5 covers all of them equally** in availability and licence (complete hourly
  series for 2025 in all ten cities I tested), but not equally in accuracy: see section 7.
- **Final set (four cities): Toronto, Oslo, Dublin, Buenos Aires.** Vancouver optional later;
  Austin as the swap for Buenos Aires if a northern-hemisphere city matters more than volume.

## 7. Candidates

All trip files below are CSV unless stated. "Match" means the trip file's station id was checked
against the live GBFS `station_information`.

| City / system | Trip-level? | Fields | Period, cadence | Rows per year (est.) | Station ids vs GBFS | Licence, raw republish |
|---|---|---|---|---|---|---|
| **Vancouver, Mobi** ([system data](https://www.mobibikes.ca/en/system-data)) | Yes, monthly CSV, hosted on Google Drive (107 files linked) | `Departure`, `Return` (**rounded to the hour**), bike, electric flag, departure and return station as `0103 Stanley Park - ...`, plan name, distance (m), duration (s), operator's departure and return temperature (°C), stopover duration and count | January 2018 to November 2026, monthly (the November 2026 file is up) | About 1.2 million (2025: 168.5 MB over 12 files, 143 bytes a row in a 2 092-row sample) | **Not verified.** The 4-digit code at the start of the station string looks like a station code. The GBFS URL I found (`vancouver-gbfs.smoove.pro/gbfs/2/gbfs.json`) answered "only POST method is allowed" to a GET and has a certificate for another host | [Data License Agreement](https://storage.googleapis.com/mobibikes-customer-website/VBS_Data_License_Agreement_00478531x_C0163_docx_9fb90865c5/VBS_Data_License_Agreement_00478531x_C0163_docx_9fb90865c5.pdf): may not "host, stream, publish, distribute, sublicense, or sell the Data or any part thereof", except as source material in analyses for **non-commercial** purposes. **Raw trips may not be republished** |
| **Calgary** | **No.** No docked system. The city's [Micromobility Locations](https://data.calgary.ca/d/8mci-3bzr) dataset is a 15-minute extract of the Lime and Bird `free_bike_status` feeds | `vendor, timestamp, instance_id, point, battery_pct, is_reserved, is_disabled, latitude, longitude` plus city districts | Continuous, "updated every 15 minutes". It holds **only the latest snapshot**: 396 Lime rows with one timestamp (2026-12-12 17:51) and one Bird placeholder row dated 1969 | not applicable (scooter positions, no trips; history exists only if we poll) | not applicable | Open Calgary Terms of Use (I did not read them in full) |
| **Los Angeles, Metro Bike Share** ([data page](https://bikeshare.metro.net/about/data/)) | Yes, quarterly zip | `trip_id, duration` (minutes), `start_time, end_time` (local, `10/1/2025 0:00`), start and end station id, lat/lon, `bike_id, plan_duration, trip_route_category, passholder_type, bike_type` | July 2016 to 2026 Q3; a new quarter appears about 5 weeks after it ends | About 0.4 to 0.5 million (2025 zips total 8.8 MB; Q4 2025 CSV 13.1 MB, about 96 000 rows) | **Match after stripping a prefix**: trip `4245` is GBFS `bcycle_lametro_4245` (6 of 7 ids found) | **No licence stated** on the data page or in the user agreement text I searched. Treat as unlicensed |
| **Austin, MetroBike** ([dataset](https://data.austintexas.gov/d/tyfh-5r8s), Socrata) | Yes, via API or CSV export | `trip_id, membership_type, bicycle_id, bike_type, checkout_datetime, checkout_kiosk_id, checkout_kiosk, return_kiosk_id, return_kiosk, trip_duration_minutes, month, year`. **No end time**: derive it from duration | 2013-12 to 2026-08-31, 2 916 660 rows; updated irregularly (last 2026-09-04) | **Exact:** 2023 283 965, 2024 252 498, 2025 372 389 | **No match** on ids: trips use `10010`, GBFS uses `1`, `10`, `100`. Names match for 86 percent of 2025 trips (321 259 of 372 389) | **Public Domain** in the dataset metadata. Raw republish fine |
| **Mexico City, Ecobici** ([open data](https://ecobici.cdmx.gob.mx/en/open-data/)) | Yes, monthly CSV | `Genero_Usuario, Edad_Usuario, Bici, Ciclo_Estacion_Retiro, Fecha_Retiro, Hora_Retiro, Ciclo_EstacionArribo, Fecha_Arribo, Hora_Arribo` (`dd/mm/yyyy`, local) | 2010 to 2026-11, monthly (2026-11 file posted in December) | About 20 million (2025: about 1.2 GB over 11 files I listed plus February, 61 bytes a row) | **Match on `short_name`**, not `station_id`: 13 006 of 13 006 station references match `short_name`, only 9 395 happen to match `station_id` (a silent wrong join) | **None stated** on the data page; the terms page I opened is the user contract. Treat as unlicensed |
| **Guadalajara, MiBici** ([open data](https://www.mibici.net/en/open-data/)) | Yes, monthly CSV | `Viaje_Id, Usuario_Id` (a user id), `Genero`, birth year, `Inicio_del_viaje, Fin_del_viaje` (local), `Origen_Id, Destino_Id` | 2014-12 to 2026-10, monthly; 40.6 million trips in total per the page | About 4.5 million (2025: 391 MB over 12 files, 87 bytes a row) | **Match on `station_id`**: 9 218 of 9 218 references (GBFS at `guadalajara.publicbikesystem.net`, the same platform as Toronto) | **None stated.** The terms page has no data clause |
| **Buenos Aires, Ecobici** ([dataset](https://data.buenosaires.gob.ar/dataset/bicicletas-publicas), CKAN) | Yes, one zip per year (2010 onward) | `id_recorrido, duracion_recorrido` (s), `fecha_origen_recorrido, id_estacion_origen`, station name, address, long, lat, `fecha_destino_recorrido, id_estacion_destino`, name, address, long, lat, `id_usuario, modelo_bicicleta` (`FIT`...), `genero` | 2010 to 2025. The 2025 zip is 207.8 MB, last modified 2026-01-14; **updated once a year**, so no 2026 data until about January 2027 | 2024 about 3.6 million (802 MB CSV, 225 bytes a row); 2025 about 4.2 million (zip 207.8 MB against 176.3 MB for 2024) | **Match**: trip `513`, `498`, `460` are GBFS `station_id` values (`buenosaires.publicbikesystem.net/customer/gbfs/v2`, 390 stations); only 3 ids tried | **CC BY 2.5 AR** in the dataset metadata (licence text not opened). Republish allowed with attribution; drop `id_usuario` and `genero` |
| **Madrid, BiciMAD** | **No for recent years.** Trip-level files stop at 2023 ([historicos 2017-2023](https://datos.emtmadrid.es/dataset/historicos-de-bicimad-2017_2023), ODC-By). From 2024-02-01 only a **daily total** of trips (`BiciMadViajesDia.csv`, `FECHA;VIAJES`, ODbL, updated 2026-11-15) | | | about 10 million trips in 2024 per the 2025 service charter | not checked | ODbL for the daily totals; the BiciMAD GBFS is tagged CC-NC |
| **Barcelona, Bicing** | **No.** The CKAN "Bicing service use" dataset is a system-wide count of bikes in use every 5 minutes (`bikesInUsage, electricalBikesInUsage, mechanicalBikesInUsage`), for 2018 only; the station-status 7z files for 2026 are availability snapshots, like Dublin | | | | | CC BY 4.0 |
| **Seville, Valencia** | I did not find trip files; I only checked by search, not on their portals | | | | | not assessed |
| **Australia** | **No.** Melbourne Bike Share closed in 2019 and its open data is dock availability for 2011 to 2017; Brisbane CityCycle has monthly trip *counts*; NSW has a monthly patronage summary. Searched, not opened | | | | | not assessed |

### Data quality traps found

- **Vancouver:** times are rounded to the hour, which suits hourly weather but removes trip length
  from the times (use the duration column). File layout drifts: the July 2025 file has
  `Membership type`, `Stopover duration`; the November 2026 file has `Formula`, `Lock duration`,
  `Number of bike locks`, and date strings change (`2025-07-21 18:00` against
  `2026-07-31 21:00:00`). In the November 2026 file the first rows include trips with a departure
  in July or October and a return of 2026-11-06 with duration 0 (open trips closed at month end).
  The Drive links have to be scraped from the page and are rate-limited by Google.
- **Austin:** the service was **unavailable from 24 May 2026 to 11 August 2026** (dataset note), so
  2026 has no June or July. All 2025 trips are electric (`EFIT`). Traffic is concentrated around the
  University of Texas campus (the top return kiosk takes 38 498 of 372 389 trips in 2025), so the
  academic calendar competes with the weather. Trips under 2 minutes are removed.
- **Los Angeles:** `M/D/YYYY H:MM` local strings, minute resolution; trips under 1 minute are
  removed and lengths capped at 24 hours; a "Virtual Station" is used by staff.
- **Mexico City:** files are ordered by **arrival** time, so the July file starts with trips that
  left on 30 June. Station ids are padded strings (`009`); joining them as integers or on
  `station_id` is wrong. The file has gender and age of every rider.
- **Guadalajara:** the header is not UTF-8 (`A\xf1o_de_nacimiento`), so decode as Latin-1; every
  row carries a `Usuario_Id`.
- **Buenos Aires:** station name strings carry a prefix (`308 - SAN MARTIN II`) and long float
  coordinates; `id_usuario` is written as a float (`992557.0`); `genero` is `MALE` or `FEMALE`.
  Seasons are reversed (December to February is summer). Annual update only.
- **Madrid:** older GBFS and station files are on different licences from the trips; do not mix.

### What Open-Meteo ERA5 does for these cities

I requested one year (2025-01-01 to 2025-12-31, `models=era5`, UTC) for each city centre. Every
city returned all 8 760 hours for every variable (temperature, precipitation, snowfall, wind,
cloud cover, sunshine duration, shortwave radiation). Licence and terms are the same as in section 3.

| City | Grid cell used | Cell height | Rain 2025 | Hours with 0.1 mm or more | Mean temp | Sunshine (ERA5) | Snow |
|---|---|---|---|---|---|---|---|
| Dublin | 53.25, -6.25 | 11 m | 952 mm | 1 946 | 11.6 °C | 7.9 h/day | 0 cm |
| Oslo | 60.00, 10.75 | 9 m | 1 050 mm | 2 109 | 8.9 °C | 7.7 h/day | 37 cm |
| Toronto | 43.75, -79.50 | 87 m | 694 mm | 1 420 | 9.0 °C | 8.9 h/day | 116 cm |
| Vancouver | 49.25, -123.00 | 37 m | 2 101 mm | 2 787 | 11.5 °C | 8.5 h/day | 8 cm |
| Los Angeles | 34.00, -118.25 | 90 m | 446 mm | 582 | 18.3 °C | 11.1 h/day | 0 cm |
| Austin | 30.25, -97.75 | 164 m | 776 mm | 1 071 | 22.0 °C | 9.8 h/day | 1 cm |
| Mexico City | 19.50, -99.25 | 2 238 m | 1 223 mm | 2 171 | 17.3 °C | 10.4 h/day | 0 cm |
| Guadalajara | 20.75, -103.25 | 1 546 m | 946 mm | 1 354 | 21.7 °C | 10.7 h/day | 0 cm |
| Buenos Aires | -34.50, -58.50 | 29 m | 989 mm | 1 122 | 18.0 °C | 9.9 h/day | 0 cm |
| Madrid | 40.50, -3.75 | 667 m | 628 mm | 1 297 | 15.5 °C | 10.1 h/day | 0 cm |

Read this as follows. Availability and licence are equal everywhere. **Accuracy is not**:

- The ERA5 grid is 0.25 degrees (about 25 to 30 km). The API snapped each request to the cells in
  the table, which are up to 10 km from the city centre (Oslo's cell is about 10 km north).
- Reanalysis places short convective storms badly, and those are what rain means in Austin, Mexico
  City and Guadalajara. I expect the rain effect to be **weaker and noisier** there than in the
  frontal rain of Dublin, Oslo or Vancouver. This is a known limitation of reanalysis that I did
  not measure here. Say it on the dashboard if a sunny city is included.
- Vancouver and Los Angeles sit beside mountains and sea; a 25 km cell smooths sharp gradients.
- Mexico City and Guadalajara are at 1.5 to 2.2 km; ERA5 temperature there is a cell value and was
  not checked against a station.
- "Sunny" here means ERA5's modelled sunshine, not measured sunshine.

## 8. Recommendation

**Best sunny city: Buenos Aires.**

| Criterion | Buenos Aires | Austin | Los Angeles |
|---|---|---|---|
| Licence, raw republish | CC BY 2.5 AR, allowed | Public domain, allowed | Not stated |
| Trips per year | 3.6 to 4.2 million | 0.37 million | 0.4 to 0.5 million |
| End time | Yes | No (duration only) | Yes |
| Station ids vs GBFS | Match | No match (86 percent by name) | Match with a prefix |
| Most recent full year | 2025 | 2025 (2026 has a 2.5-month outage) | 2025 |
| ERA5 sun / wet hours | 9.9 h / 1 122 | 9.8 h / 1 071 | 11.1 h / 582 |
| Cost | Southern hemisphere (flip seasons); annual updates; drop user columns | Small counts per station-hour, campus-driven | Licence needed first |

I rank Buenos Aires first for volume, completeness and a clean licence, and because its reversed
seasons help separate temperature from calendar. It is "sunny" only in the sense of about 10 hours
a day and 1 100 wet hours (like Austin); Los Angeles is the truly dry, sunny case but fails the
licence test today. Austin is the safer choice if you want a northern-hemisphere city and zero
licence questions, at the price of about a tenth of the data.

**Vancouver: not now.** It is the only measured *rainy and mild* candidate (2 101 mm and 2 787 wet
hours in ERA5, against Dublin's 952 and 1 946), and about 1.2 million trips a year is workable.
But raw trips may not be published, the files must be scraped from Google Drive, the layout drifts,
the GBFS match is unverified, and Dublin already fills the "rainy, mild" slot (as an estimate).
Add it later, behind a per-city flag, if the owner wants a measured rainy city and accepts that no
Vancouver sample goes into the repo. Fixtures would have to be invented.

**Final city set (four), ordered cold to sunny:**

| City | Role | Data | Licence | Status |
|---|---|---|---|---|
| Toronto | Cold, snowy, continental | Measured trips, 7.8 million a year | OGL - Toronto | Recommended in section 1 |
| Oslo | Cold, wet, northern | Measured trips, 1.2 million a year | NLOD 2.0 | Recommended in section 2 |
| Dublin | Mild and rainy, the owner's city | Estimated usage from availability, plus measured cycle counters | CC BY | Labelled estimated |
| Buenos Aires | Warm and sunny, reversed seasons | Measured trips, 3.6 to 4.2 million a year | CC BY 2.5 AR | New |

Common period: 2024 and 2025 are complete for all four. Weather: ERA5 for all four, as in section
3. Montreal, Vancouver, Austin, Los Angeles, Mexico City and Guadalajara stay out of the default
run; Montreal, Mexico City and Guadalajara could come in if their operators confirm a licence in
writing.

**What this lets the project say:** the response of hourly trips to rain, temperature and wind in
a cold, a rainy-mild (estimated) and a sunny city. The caveats from section 4 still hold, plus:
four systems with different operators, fleets and fare rules; Dublin on a different footing; rain
is modelled and likely worse in the sunny city's convective storms; a single sunny city is a case,
not a class.

**Size of the change on top of section 4:** one more trips source (yearly zip, Latin station names,
float user id), one more city file, a hemisphere-aware season column in the weather mart. About
150 to 250 lines of Python and a few dbt tests. Volumes: Buenos Aires adds 3.6 to 4.2 million raw
trips a year and a download of 176 MB (2024) plus 208 MB (2025). Four cities for 2024 and 2025 come
to about 25 million raw trips and 1.3 GB of downloads (Toronto and Oslo from section 5).

## 9. Not verified in this follow-up

- Whole files: I read zip directories, headers and first rows. Row counts are estimates except
  Austin (exact, from the API) and the other ones marked exact.
- Vancouver: the GBFS feed; whether the station code matches; the 2018 to 2024 file layouts; the
  time zone of the rounded hours; Google Drive's behaviour for repeated downloads.
- Buenos Aires: only 3 station ids checked against GBFS; the CC BY 2.5 AR text; time zone of the
  trip times (assumed local, no offset); whether the 2025 file is complete to 31 December.
- Los Angeles and Mexico City, Guadalajara: whether any licence exists elsewhere on the operators'
  or governments' sites; I searched the pages and terms I could reach, not the contracts with the
  cities.
- Madrid's 2017 to 2023 trip files were not opened; Barcelona, Seville, Valencia and Australia
  were checked by listing or search only.
- Calgary's Open Calgary Terms of Use were not read.
- Rain accuracy of ERA5 in convective climates (stated from general knowledge, not measured).
- Licences are read as published, not reviewed by a lawyer.

## 10. Decisions for the owner (additions)

9. **Sunny city:** Buenos Aires (recommended), or Austin if a northern-hemisphere city with a
   public-domain licence matters more than volume?
10. **Vancouver:** skip, or add later as an optional measured rainy city with no raw data or
    fixtures in the repo?
11. **Final set:** accept Toronto, Oslo, Dublin (estimated) and Buenos Aires?
12. **Licence requests:** worth emailing BIXI, MiBici and Ecobici for a written licence, so that
    Montreal, Guadalajara or Mexico City can join later?
13. **Years:** fix the analysis window at 2024 and 2025, the only two years complete in all four
    cities.

## Probe log (follow-up)

`mobibikes.ca/en/system-data` (page, licence PDF, Google Drive file headers and ranges),
`data.calgary.ca` (Socrata catalog, view metadata, SODA queries), `bikeshare.metro.net` (data page,
zip headers and ranges, terms), `gbfs.bcycle.com/bcycle_lametro`, `data.austintexas.gov` (SODA
queries on `tyfh-5r8s` and `qd73-bsdg`), `austin.publicbikesystem.net` GBFS, `ecobici.cdmx.gob.mx`
and `mibici.net` (pages, HEAD requests, 400 KB byte ranges, terms pages), the two GBFS feeds,
`data.buenosaires.gob.ar` CKAN, its zips (HEAD and ranges) and GBFS, `opendata-ajuntament.barcelona.cat`
CKAN, `datos.emtmadrid.es` CKAN and the daily-totals CSV, Melbourne's open-data catalogue, three web
searches (Mobi GBFS, BiciMAD, Australia) and ten `archive-api.open-meteo.com` requests, one year each.

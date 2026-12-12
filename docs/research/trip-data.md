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

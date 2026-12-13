# Data sources, probes and licences

Probed on 2026-12-11 to 2026-12-13 with plain HTTP requests: headers, listings, byte ranges and
first rows. The full trip files (about 1.3 GB) were **not** downloaded. Parsers are tested on
synthetic files shaped like the real ones (`tests/fixtures/`). The research behind the choice of
sources, with the cities that were rejected and why, is in
[research/trip-data.md](research/trip-data.md); the licence review and the attribution each source
requires are in the README. "Verified" means the endpoint answered with the shape described; it does
not mean a lawyer reviewed the licence.

Common window for every city: 2024-01-01 to 2025-12-31.

| City | Data | Endpoint | Licence | Status |
|---|---|---|---|---|
| Toronto | Trips, one zip per year with monthly CSVs inside | `https://opendata.toronto.ca/toronto.parking.authority/bike-share-toronto-ridership-data/bikeshare-ridership-{year}.zip` (2024: 206 MB, 2025: 227 MB) | Open Government Licence - Toronto | URLs answer 200 with those sizes (HEAD). Columns, schema drift and quirks from the research probe; files not read in full. Times are local without an offset (assumed Eastern). |
| Toronto | Station list (GBFS) | `https://tor.publicbikesystem.net/ube/gbfs/v1/` | The feed states none; unconfirmed | Verified. Station ids in trips match it. Used for station metadata only. |
| Oslo | Trips, one CSV per month | `https://data.urbansharing.com/oslobysykkel.no/trips/v1/{year}/{month}.csv` (2024-01: 1.7 MB, 2025-12: 4.6 MB) | NLOD 2.0 | URLs answer 200. December 2025 was read in full in the research (24 317 trips). UTC with offset; no trip id, no user type. |
| Oslo | Station list (GBFS 2.3) | `https://gbfs.urbansharing.com/oslobysykkel.no/gbfs.json` (language block `nb`) | NLOD 2.0 | Verified. 244 of the 246 station ids in December 2025 trips are in it. |
| Buenos Aires | Trips, one zip per year | `https://cdn.buenosaires.gob.ar/datosabiertos/datasets/transporte-y-obras-publicas/bicicletas-publicas/recorridos-realizados-{year}.zip` (2024: 176 MB, 2025: 208 MB) | CC BY 2.5 AR | URLs answer 200. Header and first rows read from a partial download. Rider columns are never read. Updated once a year. |
| Buenos Aires | Station list (GBFS) | `https://buenosaires.publicbikesystem.net/customer/gbfs/v2/gbfs.json` (language block `pt`) | Terms not reviewed for the live feed | Verified. Three trip station ids checked against it. |
| Dublin | Availability history, 5-minute station status, one CSV per month | CKAN `https://data.smartdublin.ie/api/3/action/package_show?id=dublinbikes-api` lists 74 resources (July 2018 to June 2026, 70 to 80 MB each); this project loads 2024-01 to 2025-12 | CC BY | Verified (listing and first rows). Timezone of `last_reported` is not documented; see STATUS.md. |
| Dublin | Live availability (GBFS 2.3, JCDecaux) | `https://api.cyclocity.fr/contracts/dublin/gbfs/gbfs.json` | JCDecaux Open Licence | Verified. The discovery document lists only the `fr` language block; the parser falls back to it. Polled only for Dublin. |
| Dublin | Cycle counters, one wide CSV per year | `.../cycle-counts-1-jan-31-december-2024.csv` and `...2025.csv` on `data.smartdublin.ie` (766 KB and 758 KB) | CC BY | URLs answer 200. Header layout read from the 2026 file (26 counter columns, all parsed). Counts all cyclists, not bike share. Names change when a counter is replaced. |
| All | Weather, hourly ERA5 reanalysis | `https://archive-api.open-meteo.com/v1/archive?models=era5&timezone=UTC&wind_speed_unit=kmh` | CC BY 4.0, free API for non-commercial use | Verified for the fields used. Reanalysis on a 0.25 degree grid: precipitation is modelled. Trails real time by about six days. |

Grid points (an approximate centre of each station network, not an airport): Toronto
43.66, -79.39; Oslo 59.92, 10.75; Dublin 53.35, -6.26; Buenos Aires -34.60, -58.42. Open-Meteo
snaps each request to its ERA5 cell.

## What changed from the first version

The first version used only availability snapshots for every city and national weather services
(Met Eireann, ECCC). Both were dropped: availability snapshots are an estimate, and the weather
services differed in units, gaps and licence (ECCC's precipitation was null for a whole month,
Met Eireann's history file never answered). Montreal (BIXI has no licence and no station ids in its
trip files), Vancouver, Calgary, Austin and the systems without a stated licence are out; see the
research note.

## What none of these sources give you

Trips (Toronto, Oslo, Buenos Aires) have no weather, route or GPS track. Dublin has no trips at all:
its usage is derived from drops in the number of bikes at a station and is an estimate. See "Limits"
in the README.

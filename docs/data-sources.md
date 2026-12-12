# Data sources, probes and licences

Probed on 2026-12-11 and 2026-12-12 with a few plain HTTP requests each. Small samples are saved in
`tests/fixtures/` and drive the parser tests. "Verified" means the endpoint answered with the shape
described; it does not mean the licence text was reviewed by a lawyer.

| City | Data | Endpoint | Licence / terms found | Status |
|---|---|---|---|---|
| Dublin | Dublinbikes live availability (GBFS 2.3, JCDecaux) | `https://api.cyclocity.fr/contracts/dublin/gbfs/gbfs.json`, then `v2/station_status.json`, `v2/station_information.json` | `system_information.license_url` points to the JCDecaux Open Licence (`developer.jcdecaux.com/files/Open-Licence-fr.pdf`) | Verified. The discovery document lists only the `fr` language block; the parser falls back to it. |
| Dublin | Dublinbikes history, 5-minute station status, one CSV per month | CKAN `https://data.smartdublin.ie/api/3/action/package_show?id=dublinbikes-api` lists 74 resources, Jul 2018 to Jun 2026 (about 70 to 80 MB each) | `license_id: cc-by` on the dataset | Verified (listing and the first rows). Timezone of `last_reported` is not documented; see the limits. |
| Dublin | Weather observations, last 48 hours | `https://prodapi.metweb.ie/observations/{station}/{yesterday\|today}` (`dublin` is Dublin Airport, `phoenix-park` also answers) | Met Eireann: most datasets CC BY 4.0, with a custom licence for some live data ([met.ie open data](https://www.met.ie/about-us/specialised-services/open-data)). The licence for this API is not stated on the endpoint. | Verified. Hourly rows with padded string values and `-` or `NA` for missing. Only about 48 hours are available, so history accumulates by polling. |
| Dublin | Weather history, Met Eireann hourly station file | `https://cli.fusio.net/cli/climate_data/webdata/hly532.zip` | Same Met Eireann terms | Not usable. Connection timed out in two probes, the second with a 150 s limit and a single request (connect failed after about 134 s). No parser is shipped for it because its layout was never seen. |
| Dublin | Weather history, fallback | Open-Meteo archive `https://archive-api.open-meteo.com/v1/archive` | CC BY 4.0, free for non-commercial use ([open-meteo.com/en/license](https://open-meteo.com/en/license)); the licence page was fetched but its text could not be extracted automatically, so the terms above are as Open-Meteo documents them elsewhere | Verified for the fields used. ERA5-based reanalysis on a grid, not a station reading, and it trails real time by a few days. |
| Toronto | Bike Share Toronto live availability (GBFS) | Discovery `https://tor.publicbikesystem.net/ube/gbfs/v1/` lists `https://toronto.publicbikesystem.net/customer/ube/gbfs/v1/en/station_status` and `.../station_information` | The feed has no licence field. The ridership dataset on open.toronto.ca is under the Open Government Licence - Toronto; the live feed's terms are unconfirmed. | Verified. No `version` field; flags are 0/1. |
| Toronto, Montreal | Hourly weather (ECCC) | `https://api.weather.gc.ca/collections/climate-hourly/items?CLIMATE_IDENTIFIER=6158731` (Toronto Intl A) and `7025251` (Montreal Intl A) | Environment and Climate Change Canada open data, Open Government Licence - Canada | Verified. `PRECIP_AMOUNT` was null for every hour of November 2026 at both stations, so precipitation is filled from Open-Meteo. The `datetime` filter applies to local date, so queries are widened by a day and trimmed on `UTC_DATE`. `WIND_DIRECTION` is in tens of degrees and pressure in kPa; both are converted. No snow field. |
| Montreal | BIXI live availability (GBFS 2.2) | `https://gbfs.velobixi.com/gbfs/2-2/gbfs.json` (`gbfs.bixi.com` does not resolve) | `license_url` is empty. BIXI's terms and conditions apply; they were not reviewed. | Verified. Includes `num_ebikes_available`. Montreal is marked second wave and excluded from the default ingest. |

## What none of these feeds give you

All three bike feeds are availability snapshots, not trips. Usage is derived from drops in the
number of bikes at a station and is a proxy. See "Limits" in the README.

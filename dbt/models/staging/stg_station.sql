-- One row per city, source and station, with naive UTC timestamps.
select
    city,
    source,
    station_id,
    name,
    lat,
    lon,
    cast(capacity as integer) as capacity,
    address,
    {{ to_utc('observed_at') }} as observed_at_utc
from {{ source('bronze', 'station') }}
where station_id is not null

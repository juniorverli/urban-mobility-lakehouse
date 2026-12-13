select
    city || '-' || station_id as station_key,
    city,
    station_id,
    coalesce(name, 'Station ' || station_id) as station_name,
    lat,
    lon,
    capacity,
    address,
    in_live_feed,
    first_seen_utc,
    last_seen_utc
from {{ ref('int_station_bounds') }}

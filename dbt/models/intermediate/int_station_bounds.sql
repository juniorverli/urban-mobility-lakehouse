-- First and last time each station appears in the status data, and its latest known metadata.
with seen as (

    select
        city,
        station_id,
        min(reported_at_utc) as first_seen_utc,
        max(reported_at_utc) as last_seen_utc
    from {{ ref('int_station_status_deduped') }}
    group by 1, 2

),

latest_info as (

    select
        *,
        row_number() over (
            partition by city, station_id order by observed_at_utc desc, source
        ) as rn
    from {{ ref('stg_station') }}

)

select
    s.city,
    s.station_id,
    i.name,
    i.lat,
    i.lon,
    i.capacity,
    i.address,
    s.first_seen_utc,
    s.last_seen_utc
from seen as s
left join latest_info as i
    on s.city = i.city and s.station_id = i.station_id and i.rn = 1

-- First and last time each station shows any activity (a status snapshot, a trip start or a trip
-- end), and its latest known metadata. The live GBFS feed is preferred for name, location and
-- capacity; stations that no longer exist there (retired, renamed) fall back to what the trip files
-- say about them. Trip files carry no capacity, and Toronto's carry no coordinates.
with activity as (

    select city, station_id, reported_at_utc as seen_utc
    from {{ ref('int_station_status_deduped') }}

    union all

    select city, start_station_id as station_id, started_at_utc as seen_utc
    from {{ ref('stg_trip') }}
    where start_station_id is not null

    union all

    select city, end_station_id as station_id, ended_at_utc as seen_utc
    from {{ ref('stg_trip') }}
    where end_station_id is not null
      and ended_at_utc is not null

),

seen as (

    select
        city,
        station_id,
        min(seen_utc) as first_seen_utc,
        max(seen_utc) as last_seen_utc
    from activity
    group by 1, 2

),

latest_info as (

    select
        *,
        row_number() over (
            partition by city, station_id order by observed_at_utc desc, source
        ) as rn
    from {{ ref('stg_station') }}

),

trip_sides as (

    select
        city,
        start_station_id as station_id,
        start_station_name as name,
        start_lat as lat,
        start_lon as lon,
        started_at_utc as seen_utc
    from {{ ref('stg_trip') }}
    where start_station_id is not null

    union all

    select
        city,
        end_station_id as station_id,
        end_station_name as name,
        end_lat as lat,
        end_lon as lon,
        ended_at_utc as seen_utc
    from {{ ref('stg_trip') }}
    where end_station_id is not null
      and ended_at_utc is not null

),

trip_info as (

    select
        *,
        row_number() over (
            partition by city, station_id
            order by case when lat is not null then 0 else 1 end, seen_utc desc
        ) as rn
    from trip_sides

)

select
    s.city,
    s.station_id,
    coalesce(g.name, t.name) as name,
    coalesce(g.lat, t.lat) as lat,
    coalesce(g.lon, t.lon) as lon,
    g.capacity,
    g.address,
    g.station_id is not null as in_live_feed,
    s.first_seen_utc,
    s.last_seen_utc
from seen as s
left join latest_info as g
    on s.city = g.city and s.station_id = g.station_id and g.rn = 1
left join trip_info as t
    on s.city = t.city and s.station_id = t.station_id and t.rn = 1

-- Measured trips per station and UTC hour, only for hours that have at least one trip start or end.
-- A trip counts as started at its start station in the hour of its start time, and as ended at its
-- end station in the hour of its end time. The fact table adds the quiet hours (zero activity).
with starts as (

    select
        city,
        start_station_id as station_id,
        date_trunc('hour', started_at_utc) as hour_utc,
        count(*) as trips_started,
        sum(coalesce(duration_s, 0)) / 60.0 as minutes_ridden,
        count_if(user_type = 'member') as member_trips_started,
        count_if(user_type = 'casual') as casual_trips_started
    from {{ ref('stg_trip') }}
    where start_station_id is not null
    group by 1, 2, 3

),

ends as (

    select
        city,
        end_station_id as station_id,
        date_trunc('hour', ended_at_utc) as hour_utc,
        count(*) as trips_ended
    from {{ ref('stg_trip') }}
    where end_station_id is not null
      and ended_at_utc is not null
    group by 1, 2, 3

)

select
    coalesce(s.city, e.city) as city,
    coalesce(s.station_id, e.station_id) as station_id,
    coalesce(s.hour_utc, e.hour_utc) as hour_utc,
    coalesce(s.trips_started, 0) as trips_started,
    coalesce(e.trips_ended, 0) as trips_ended,
    coalesce(s.minutes_ridden, 0) as minutes_ridden,
    coalesce(s.member_trips_started, 0) as member_trips_started,
    coalesce(s.casual_trips_started, 0) as casual_trips_started
from starts as s
full outer join ends as e
    on s.city = e.city
   and s.station_id = e.station_id
   and s.hour_utc = e.hour_utc

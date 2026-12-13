-- One row per city, source and trip, with naive UTC timestamps. A period that failed half way
-- through ingest and was loaded again can leave exact duplicates in bronze; they are dropped here.
with ranked as (

    select
        *,
        row_number() over (
            partition by city, source, trip_id order by started_at
        ) as dup_rank
    from {{ source('bronze', 'trip') }}
    where trip_id is not null
      and started_at is not null

)

select
    city,
    source,
    trip_id,
    {{ to_utc('started_at') }} as started_at_utc,
    {{ to_utc('ended_at') }} as ended_at_utc,
    cast(duration_s as integer) as duration_s,
    start_station_id,
    end_station_id,
    start_station_name,
    end_station_name,
    start_lat,
    start_lon,
    end_lat,
    end_lon,
    user_type,
    bike_type
from ranked
where dup_rank = 1

-- City-agnostic. One snapshot per city, station and reported time.
--
-- When history files and the live feed cover the same station and UTC day, keep only the
-- history rows: their fixed cadence makes snapshot-to-snapshot differences comparable, while the
-- live series is event driven. The two are never mixed within a station-day.
with ranked as (

    select
        *,
        case snapshot_kind when 'history' then 1 else 2 end as kind_rank,
        row_number() over (
            partition by city, station_id, reported_at_utc
            order by case snapshot_kind when 'history' then 1 else 2 end, fetched_at_utc desc nulls last
        ) as dup_rank
    from {{ ref('stg_station_status') }}

),

unique_snapshots as (

    select * from ranked where dup_rank = 1

),

best_kind_per_day as (

    select
        *,
        min(kind_rank) over (
            partition by city, station_id, date(reported_at_utc)
        ) as best_kind_rank
    from unique_snapshots

)

select
    city,
    source,
    station_id,
    reported_at_utc,
    fetched_at_utc,
    snapshot_kind,
    bikes_available,
    ebikes_available,
    docks_available,
    bikes_disabled,
    is_installed,
    is_renting,
    is_returning
from best_kind_per_day
where kind_rank = best_kind_rank

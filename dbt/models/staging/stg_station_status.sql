-- Availability snapshots with naive UTC timestamps and a snapshot_kind:
--   live    polled from a GBFS feed (event driven: a row exists when the station reported again)
--   history batch file at a fixed 5 minute cadence
select
    city,
    source,
    station_id,
    {{ to_utc('reported_at') }} as reported_at_utc,
    {{ to_utc('fetched_at') }} as fetched_at_utc,
    case when fetched_at is null then 'history' else 'live' end as snapshot_kind,
    cast(bikes_available as integer) as bikes_available,
    cast(ebikes_available as integer) as ebikes_available,
    cast(docks_available as integer) as docks_available,
    cast(bikes_disabled as integer) as bikes_disabled,
    coalesce(is_installed, true) as is_installed,
    coalesce(is_renting, true) as is_renting,
    coalesce(is_returning, true) as is_returning
from {{ source('bronze', 'station_status') }}
where station_id is not null
  and reported_at is not null
  and bikes_available is not null

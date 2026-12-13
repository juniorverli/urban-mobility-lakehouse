-- City-agnostic usage derivation from availability snapshots.
--
-- delta = bikes_available now minus the previous snapshot of the same station. A drop is counted
-- as bikes taken and a rise as bikes returned. This is a proxy for trips, not a trip count:
--   * changes inside one snapshot interval are netted (a rental and a return cancel out);
--   * deltas across a gap longer than the cadence are discarded for fixed-cadence history;
--   * deltas of `rebalancing_threshold` bikes or more are treated as operator rebalancing;
--   * deltas where the station was not installed, renting and returning at both ends are ignored.
with ordered as (

    select
        city,
        station_id,
        snapshot_kind,
        reported_at_utc,
        bikes_available,
        is_installed and is_renting and is_returning as in_service,
        lag(bikes_available) over (
            partition by city, station_id order by reported_at_utc
        ) as prev_bikes_available,
        lag(reported_at_utc) over (
            partition by city, station_id order by reported_at_utc
        ) as prev_reported_at_utc,
        lag(is_installed and is_renting and is_returning) over (
            partition by city, station_id order by reported_at_utc
        ) as prev_in_service
    from {{ ref('int_station_status_deduped') }}

),

deltas as (

    select
        *,
        bikes_available - prev_bikes_available as delta,
        date_diff('minute', prev_reported_at_utc, reported_at_utc) as gap_minutes
    from ordered
    where prev_bikes_available is not null

)

select
    city,
    station_id,
    snapshot_kind,
    reported_at_utc,
    bikes_available,
    delta,
    gap_minutes,
    case
        when not (in_service and prev_in_service) then false
        when snapshot_kind = 'history' and gap_minutes > {{ var('max_snapshot_gap_minutes') }} then false
        when abs(delta) >= {{ var('rebalancing_threshold') }} then false
        else true
    end as is_usable_delta,
    case
        when not (in_service and prev_in_service) then 0
        when snapshot_kind = 'history' and gap_minutes > {{ var('max_snapshot_gap_minutes') }} then 0
        when abs(delta) >= {{ var('rebalancing_threshold') }} then 0
        else greatest(-delta, 0)
    end as bikes_taken,
    case
        when not (in_service and prev_in_service) then 0
        when snapshot_kind = 'history' and gap_minutes > {{ var('max_snapshot_gap_minutes') }} then 0
        when abs(delta) >= {{ var('rebalancing_threshold') }} then 0
        else greatest(delta, 0)
    end as bikes_returned
from deltas

-- For cities whose usage is estimated from availability, a station-hour cannot take more bikes than
-- the rebalancing threshold times the number of snapshots in the hour; a violation means a
-- de-duplication or rebalancing rule is broken.
select station_key, hour_utc, trips_started, snapshots
from {{ ref('fct_station_activity_hourly') }}
where measurement = 'estimated_from_availability'
  and trips_started > greatest(snapshots, 1) * {{ var('rebalancing_threshold') }}

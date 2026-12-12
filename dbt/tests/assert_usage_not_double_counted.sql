-- A station-hour cannot take more bikes than the biggest plausible dock count times the number of
-- snapshots in the hour; a violation means a de-duplication or rebalancing rule is broken.
select station_key, hour_utc, bikes_taken, snapshots
from {{ ref('fct_station_activity_hourly') }}
where bikes_taken > greatest(snapshots, 1) * {{ var('rebalancing_threshold') }}

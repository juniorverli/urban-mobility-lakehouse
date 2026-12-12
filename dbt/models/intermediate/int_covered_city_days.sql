-- A city-day is covered when its feed delivered enough snapshots for the day to be analysed.
-- Live feeds are event driven, so quiet hours have no rows; coverage is therefore judged per day
-- and the fact table zero-fills the quiet hours of a covered day.
select
    city,
    date(reported_at_utc) as covered_date,
    count(*) as snapshots
from {{ ref('int_station_status_deduped') }}
group by 1, 2
having count(*) >= {{ var('min_snapshots_per_covered_day') }}

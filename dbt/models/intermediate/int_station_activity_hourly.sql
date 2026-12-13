-- Estimated station activity (availability drops and rises) per UTC hour, only for hours that have at least one snapshot. The fact table
-- adds the hours without snapshots (zero activity) on top of this.
select
    city,
    station_id,
    date_trunc('hour', reported_at_utc) as hour_utc,
    sum(bikes_taken) as bikes_taken,
    sum(bikes_returned) as bikes_returned,
    count(*) as snapshots,
    avg(cast(bikes_available as double)) as avg_bikes_available
from {{ ref('int_station_usage') }}
group by 1, 2, 3

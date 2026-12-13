-- A trip cannot end before it starts. The ambiguous autumn clock hour in Toronto and Buenos Aires
-- local times can put a short trip an hour off, so a small share is tolerated; more than 0.05
-- percent of a city's trips means the timestamps are being read in the wrong zone.
select
    city,
    count(*) as trips,
    count_if(ended_at_utc < started_at_utc) as ends_before_start
from {{ ref('stg_trip') }}
group by 1
having count_if(ended_at_utc < started_at_utc) > 0.0005 * count(*)

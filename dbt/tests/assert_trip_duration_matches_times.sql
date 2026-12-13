-- The published duration should match end minus start to within a minute. Cities where more than
-- 1 percent of trips disagree have a wrong time zone or a wrong unit in the duration column.
select
    city,
    count(*) as trips,
    count_if(abs(date_diff('second', started_at_utc, ended_at_utc) - duration_s) > 60) as mismatched
from {{ ref('stg_trip') }}
where ended_at_utc is not null
  and duration_s is not null
group by 1
having count_if(abs(date_diff('second', started_at_utc, ended_at_utc) - duration_s) > 60)
    > 0.01 * count(*)

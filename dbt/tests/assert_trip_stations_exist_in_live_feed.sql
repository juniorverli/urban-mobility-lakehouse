-- Trip files and the live GBFS feed must use the same station ids. Stations that were retired or
-- renamed are expected to be missing (Oslo: 2 of 246), but a city where more than 10 percent of
-- the stations seen in trips are absent from the feed has an id mismatch (for example padded ids
-- or a different id column).
select
    city,
    count(*) as stations,
    count_if(not in_live_feed) as missing_from_live_feed
from {{ ref('dim_station') }}
where city in (select city from {{ ref('dim_city') }} where measurement = 'trips')
group by 1
having count_if(not in_live_feed) > 0.1 * count(*)

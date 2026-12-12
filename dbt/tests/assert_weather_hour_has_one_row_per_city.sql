select city, hour_utc, count(*) as n
from {{ ref('int_weather_hourly') }}
group by 1, 2
having count(*) > 1

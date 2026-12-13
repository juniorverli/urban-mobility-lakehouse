-- Grain: one row per counter site and UTC hour. Measured cyclists passing a Dublin City Council
-- counter, all cyclists on the route, NOT bike-share users. Only site totals are kept; the
-- per-direction columns would count the same cyclists twice. Hours a counter did not report are
-- absent, not zero.
select
    c.city,
    c.source,
    c.site,
    c.hour_utc,
    {{ to_local('c.hour_utc', 'd.timezone') }} as hour_local,
    c.cyclists
from {{ ref('stg_cycle_count') }} as c
inner join {{ ref('dim_city') }} as d
    on c.city = d.city
where c.direction is null

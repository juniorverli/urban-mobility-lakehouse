-- Hourly cyclist counts per counter column, with naive UTC hours. Re-loaded files are de-duplicated.
with ranked as (

    select
        *,
        row_number() over (
            partition by city, source, counter_name, observed_at order by cyclists desc
        ) as dup_rank
    from {{ source('bronze', 'cycle_count_hourly') }}
    where observed_at is not null
      and cyclists is not null

)

select
    city,
    source,
    counter_name,
    site,
    direction,
    {{ to_utc('observed_at') }} as hour_utc,
    cast(cyclists as integer) as cyclists
from ranked
where dup_rank = 1

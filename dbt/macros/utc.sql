{#- Bronze timestamps are `timestamp(6) with time zone`. Downstream models carry naive UTC
    `timestamp(6)` values and say so in the column name (`*_utc`). -#}
{% macro to_utc(column) -%}
    cast(at_timezone({{ column }}, 'UTC') as timestamp(6))
{%- endmacro %}

{#- Local wall-clock time in a city's timezone, from a naive UTC timestamp. -#}
{% macro to_local(column_utc, timezone_column) -%}
    at_timezone(with_timezone({{ column_utc }}, 'UTC'), {{ timezone_column }})
{%- endmacro %}

{#- Meteorological season from a month number (1 to 12) and a hemisphere ('north' or 'south').
    December to February is winter in the north and summer in the south, and so on. -#}
{% macro season(month_column, hemisphere_column) -%}
    case
        when {{ month_column }} in (12, 1, 2) then
            case when {{ hemisphere_column }} = 'north' then 'winter' else 'summer' end
        when {{ month_column }} in (3, 4, 5) then
            case when {{ hemisphere_column }} = 'north' then 'spring' else 'autumn' end
        when {{ month_column }} in (6, 7, 8) then
            case when {{ hemisphere_column }} = 'north' then 'summer' else 'winter' end
        else
            case when {{ hemisphere_column }} = 'north' then 'autumn' else 'spring' end
    end
{%- endmacro %}

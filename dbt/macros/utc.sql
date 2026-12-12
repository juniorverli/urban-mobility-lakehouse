{#- Bronze timestamps are `timestamp(6) with time zone`. Downstream models carry naive UTC
    `timestamp(6)` values and say so in the column name (`*_utc`). -#}
{% macro to_utc(column) -%}
    cast(at_timezone({{ column }}, 'UTC') as timestamp(6))
{%- endmacro %}

{#- Local wall-clock time in a city's timezone, from a naive UTC timestamp. -#}
{% macro to_local(column_utc, timezone_column) -%}
    at_timezone(with_timezone({{ column_utc }}, 'UTC'), {{ timezone_column }})
{%- endmacro %}

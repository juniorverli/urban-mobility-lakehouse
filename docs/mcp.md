# Asking questions and building dashboards through MCP

Two MCP servers, with separate jobs. Neither one gets a write path to the warehouse.

| Server | Job | Talks to | Can write? |
|---|---|---|---|
| `trino-readonly` ([mcp-trino](https://github.com/tuannvm/mcp-trino) v4.3.1) | Answer questions with SQL over the marts | Trino as user `bi_reader` | No: Trino rejects it |
| `dbt` ([dbt-mcp](https://github.com/dbt-labs/dbt-mcp) 2.10.4) | Model context: what models exist, columns, lineage, tests, compiled SQL | The local dbt project in `dbt/` | Allowlist excludes `build`, `run`, `test`, `show`, `clone` |
| `superset` (Superset 6.1.0 built-in) | Create charts and dashboards from the marts | Superset, as user `mcp_agent` | Only inside Superset, only its own charts and dashboards |

Copy `.mcp.json.example` to `.mcp.json` (git-ignored). It holds no secrets: the local `bi_reader`
user has no password, and access is decided by Trino's rules file.

## Setup

1. Start the stack and run dbt (see the README quickstart). The marts must exist.
2. `make up-bi` for Superset and its MCP server on `127.0.0.1:5008`.
3. Install the Trino MCP binary (`brew install tuannvm/mcp/mcp-trino`, or download the release),
   and `uv sync --group dbt` so the `dbt` executable the dbt MCP server calls is at `.venv/bin/dbt`.
4. Start your MCP client in this directory so `${PWD}` resolves.

## Example prompts

Questions (use `trino-readonly`, with `dbt` for context):

- "How much does usage drop when it rains more than 2.5 mm per hour in Oslo compared with
  Toronto?" The model should read `mart_usage_vs_weather`, filter `precipitation_mm > 2.5` and
  `precipitation_category <> 'unknown'`, and compare `usage_index` per city. It should say that
  precipitation is modelled (ERA5) and that Dublin's usage is an estimate (`measurement`).
- "Which weekday morning hours are most sensitive to rain in each city?"
- "Is the temperature effect on usage different in Toronto and Oslo below 5 degrees?"
- "Compare summer in Buenos Aires with summer in Toronto." (`season` is flipped for the southern
  hemisphere; comparing calendar months across hemispheres is wrong.)
- "How many hours of data do we have per city, and how many have unknown precipitation?" (a data
  quality question; do this before trusting any comparison.)
- "What does `trips_started` mean for Dublin, and how is it different from Toronto?" (answered from dbt model descriptions.)

Dashboards (use `superset`):

- "Build a dashboard of usage by city and weather: a line chart of daily average
  `trips_per_station` per city, a bar chart of `usage_index` by `precipitation_category` per
  city, and a heatmap of `usage_index` by `local_hour` and `temperature_band` for Oslo."
- "Add a filter for city and a date range to that dashboard."

## Guardrails, and where each one is enforced

| Guardrail | Enforced by | Notes |
|---|---|---|
| Read-only warehouse access | Trino file-based access control (`trino/etc/rules.json`) | `bi_reader` has catalog `read-only` and `SELECT` on schema `marts` only; it cannot see bronze, staging or intermediate. This holds no matter what the MCP server or the model sends. |
| Only curated tables are visible | Same rules | The marts are the contract. |
| Row limits | Superset `ROW_LIMIT`/`SQL_MAX_ROW` = 10 000; mcp-trino's own limits; ask for aggregates | Trino itself does not cap rows for a user. Prefer aggregated questions. |
| No dbt write tools | `DBT_MCP_ENABLE_TOOLS` allowlist plus `DISABLE_TOOLS` | `show` is blocked too: it executes SQL as the dbt connection user. The `dbt` MCP server here uses `bi_reader` anyway. |
| Superset agent cannot administer | A dedicated role `MCP Dashboard Builder` and user `mcp_agent` (`superset/bootstrap_superset.py`); `MCP_RBAC_ENABLED = True` | Role contains chart and dashboard read/write, dataset and database read, and access to the registered marts only. The MCP server runs as that user because `MCP_DEV_USERNAME` pins it. |
| Superset's database connection is read-only | The Trino URI uses `bi_reader`; `allow_dml = False` | Superset cannot write to the warehouse even from SQL Lab. |
| Network exposure | Compose binds every port to `127.0.0.1` | There is no authentication on the MCP endpoint in local mode. Do not publish the port. |

## What is not covered

- The local setup has no authentication on Trino or on the Superset MCP endpoint. Anyone on the
  machine can claim the `bi_reader` user. A real deployment needs Trino authentication (so the user
  cannot be chosen by the client) and JWT auth on the Superset MCP server
  (`MCP_AUTH_ENABLED`, see the Superset MCP deployment docs).
- Superset's permission names changed between releases. The role is created from a list in
  `superset/bootstrap_superset.py`; names that are not found are logged and skipped. Inspect the
  role in Superset (Settings, List Roles) after the first bootstrap.
- None of this has been run end to end yet. See `STATUS.md`.

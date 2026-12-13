"""Superset configuration for the local lakehouse stack. LOCAL DEVELOPMENT ONLY.

Everything secret-like comes from environment variables set in compose.yaml; the defaults there
are public demo values for a stack that listens on localhost.
"""

import os

SECRET_KEY = os.environ["SUPERSET_SECRET_KEY"]

SQLALCHEMY_DATABASE_URI = os.environ["SUPERSET_DATABASE_URI"]

# Charts and dashboards are built on the read-only Trino user; nothing here writes to the warehouse.
PREVENT_UNSAFE_DB_CONNECTIONS = True
WTF_CSRF_ENABLED = True
TALISMAN_ENABLED = False  # plain HTTP on localhost

# Row limit applied to every query Superset (and therefore the MCP server) runs.
ROW_LIMIT = 10_000
SQL_MAX_ROW = 10_000
DISPLAY_MAX_ROW = 10_000

# --- Built-in MCP server (superset mcp run) --------------------------------------------------
# Option names are taken from the Superset 6.1.0 source (superset/mcp_service/mcp_config.py) and the
# MCP server deployment guide. Unverified against a running instance: see STATUS.md.
MCP_SERVICE_HOST = "0.0.0.0"  # inside the container; compose publishes it on 127.0.0.1 only
MCP_SERVICE_PORT = 5008
# No JWT in local mode: every MCP call runs as this Superset user. It is a dedicated account
# whose role (created by the bootstrap script) can build charts and dashboards on the marts and
# nothing else. Never point this at an admin user.
MCP_DEV_USERNAME = os.environ.get("MCP_SUPERSET_USER", "mcp_agent")
# Keep Superset's role-based checks switched on for every MCP tool call.
MCP_RBAC_ENABLED = True

SUPERSET_WEBSERVER_ADDRESS = os.environ.get("SUPERSET_PUBLIC_URL", "http://localhost:8088")
WEBDRIVER_BASEURL = "http://superset:8088/"
WEBDRIVER_BASEURL_USER_FRIENDLY = SUPERSET_WEBSERVER_ADDRESS

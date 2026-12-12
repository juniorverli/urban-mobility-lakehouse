# Apache Superset with the Trino driver, the Postgres driver and the optional fastmcp dependency
# that the built-in MCP server needs (it is not part of the base image).
FROM apache/superset:6.1.0
USER root
RUN uv pip install --python /app/.venv/bin/python \
        "trino>=0.328.0" \
        "psycopg2-binary>=2.9,<3" \
        "fastmcp>=3.1.0,<4.0"
USER superset

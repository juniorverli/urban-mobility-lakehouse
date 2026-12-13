# Python jobs. Two targets built from the same lockfile:
#   ingest  dlt pipeline + bootstrap CLI           docker build --target ingest .
#   dbt     dbt-core + dbt-trino and the project   docker build --target dbt .
ARG PYTHON_VERSION=3.12
FROM python:${PYTHON_VERSION}-slim-bookworm AS base
COPY --from=ghcr.io/astral-sh/uv:0.13.14 /uv /uvx /bin/
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1
WORKDIR /app

FROM base AS ingest
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY cities ./cities
RUN uv sync --frozen --no-dev
ENV PATH="/app/.venv/bin:${PATH}" \
    CITIES_DIR=/app/cities
RUN useradd --create-home --uid 10001 app && mkdir -p /app/.dlt && chown -R app /app/.dlt
USER app
ENTRYPOINT ["lakehouse"]
CMD ["--help"]

FROM base AS dbt
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project --only-group dbt
ENV PATH="/app/.venv/bin:${PATH}" \
    DBT_PROFILES_DIR=/app/dbt \
    DBT_PROJECT_DIR=/app/dbt
COPY dbt ./dbt
# Install dbt packages at build time so the job needs no internet at run time.
RUN dbt deps
RUN useradd --create-home --uid 10001 app && mkdir -p /app/dbt/target /app/dbt/logs && chown -R app /app/dbt
USER app
ENTRYPOINT ["dbt"]
CMD ["build"]

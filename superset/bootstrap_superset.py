"""Idempotent Superset bootstrap, run inside the Superset image after `superset init`.

1. Registers the Trino database with the read-only `bi_reader` user (DML disabled).
2. Registers the marts as datasets so charts can be built straight away.
3. Creates a limited role for the MCP agent and a user that holds only that role.

Run: python /app/bootstrap/bootstrap_superset.py
Written against Superset 6.1.0 internals (superset.app.create_app, security_manager, SqlaTable).
It has not been run end to end; see STATUS.md for the verification steps.
"""

from __future__ import annotations

import logging
import os

from superset.app import create_app

log = logging.getLogger("bootstrap_superset")
logging.basicConfig(level=logging.INFO)

DATABASE_NAME = "Lakehouse (Trino, read-only)"
TRINO_URI = os.environ.get("TRINO_BI_URI", "trino://bi_reader@trino:8080/lakehouse")
MARTS_SCHEMA = "marts"
MARTS = [
    "dim_city",
    "dim_station",
    "fct_station_activity_hourly",
    "fct_cycle_count_hourly",
    "fct_weather_hourly",
    "mart_usage_vs_weather",
    "mart_dublin_proxy_vs_counters",
]
MCP_ROLE = "MCP Dashboard Builder"
MCP_USER = os.environ.get("MCP_SUPERSET_USER", "mcp_agent")
MCP_PASSWORD = os.environ.get("MCP_SUPERSET_PASSWORD", "mcp-local-only")

# (permission, view menu). Names follow Flask-AppBuilder conventions in Superset 6. Missing ones are
# logged and skipped rather than fatal, so the role can be inspected and corrected in the UI.
MCP_PERMISSIONS = [
    ("can_read", "Chart"),
    ("can_write", "Chart"),
    ("can_read", "Dashboard"),
    ("can_write", "Dashboard"),
    ("can_read", "Dataset"),
    ("can_read", "Database"),
    ("can_read", "Explore"),
    ("can_read", "Explore"),
    ("can_dashboard", "Superset"),
    ("can_explore_json", "Superset"),
    ("can_explore", "Superset"),
    ("can_csrf_token", "SecurityRestApi"),
    ("can_read", "SecurityRestApi"),
    ("can_read", "Tag"),
    ("can_read", "Annotation"),
]


def register_database(db, Database):
    database = db.session.query(Database).filter_by(database_name=DATABASE_NAME).one_or_none()
    if database is None:
        database = Database(database_name=DATABASE_NAME)
        db.session.add(database)
        log.info("creating database %s", DATABASE_NAME)
    database.set_sqlalchemy_uri(TRINO_URI)
    database.allow_dml = False
    database.allow_file_upload = False
    database.allow_ctas = False
    database.allow_cvas = False
    database.expose_in_sqllab = True
    db.session.commit()
    return database


def register_datasets(db, database):
    from superset.connectors.sqla.models import SqlaTable

    for table_name in MARTS:
        existing = (
            db.session.query(SqlaTable)
            .filter_by(database_id=database.id, schema=MARTS_SCHEMA, table_name=table_name)
            .one_or_none()
        )
        if existing is not None:
            continue
        dataset = SqlaTable(table_name=table_name, schema=MARTS_SCHEMA, database=database)
        db.session.add(dataset)
        try:
            db.session.commit()
            dataset.fetch_metadata()
            db.session.commit()
            log.info("registered dataset %s.%s", MARTS_SCHEMA, table_name)
        except Exception as exc:  # the mart may not exist yet; dbt has to run first
            db.session.rollback()
            log.warning("could not register %s.%s yet: %s", MARTS_SCHEMA, table_name, exc)


def ensure_mcp_role(sm, database):
    role = sm.find_role(MCP_ROLE) or sm.add_role(MCP_ROLE)
    for permission, view in MCP_PERMISSIONS:
        pvm = sm.find_permission_view_menu(permission, view)
        if pvm is None:
            log.warning("permission %s on %s not found; skipping", permission, view)
            continue
        sm.add_permission_role(role, pvm)
    access = sm.find_permission_view_menu("database_access", database.perm)
    if access is not None:
        sm.add_permission_role(role, access)
    else:
        log.warning("database_access permission for %s not found", database.perm)
    # Dataset access for the registered marts only (not all_datasource_access).
    from superset.connectors.sqla.models import SqlaTable
    from superset.extensions import db

    for dataset in db.session.query(SqlaTable).filter_by(database_id=database.id).all():
        pvm = sm.find_permission_view_menu("datasource_access", dataset.perm)
        if pvm is not None:
            sm.add_permission_role(role, pvm)
    return role


def ensure_mcp_user(sm, role):
    user = sm.find_user(username=MCP_USER)
    if user is None:
        sm.add_user(
            username=MCP_USER,
            first_name="MCP",
            last_name="Agent",
            email=f"{MCP_USER}@example.invalid",
            role=role,
            password=MCP_PASSWORD,
        )
        log.info("created user %s", MCP_USER)
    else:
        user.roles = [role]
        sm.get_session.commit()


def main() -> None:
    app = create_app()
    with app.app_context():
        from superset.extensions import db, security_manager
        from superset.models.core import Database

        database = register_database(db, Database)
        register_datasets(db, database)
        role = ensure_mcp_role(security_manager, database)
        ensure_mcp_user(security_manager, role)
    log.info("superset bootstrap finished")


if __name__ == "__main__":
    main()

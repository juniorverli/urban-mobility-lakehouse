-- Runs once, on first start of the postgres volume. LOCAL DEVELOPMENT ONLY.
-- Polaris does not create its own schema; the default it looks for is POLARIS_SCHEMA, created
-- here the way Polaris' JDBC guide does it. Superset gets its own database.
CREATE SCHEMA IF NOT EXISTS polaris_schema;
CREATE DATABASE superset;

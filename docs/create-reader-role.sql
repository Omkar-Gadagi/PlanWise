-- Creates the read-only role PlanWise connects as, in YOUR database (not the demo one).
-- Run as a superuser or the database owner, connected to the database to analyze:
--
--   psql "<admin connection>" -v reader_password="'<a long random password>'" -f docs/create-reader-role.sql
--
-- Needs PostgreSQL 14+ (16+ for queries with $1 placeholders).

\set ON_ERROR_STOP on

CREATE ROLE planwise_reader LOGIN PASSWORD :reader_password CONNECTION LIMIT 10;

-- EXPLAIN checks SELECT permission even when it only plans.
-- pg_read_all_data covers every schema and table, present and future. To let PlanWise see
-- less, delete this line and grant SELECT on chosen schemas instead, for example:
--   GRANT USAGE ON SCHEMA sales TO planwise_reader;
--   GRANT SELECT ON ALL TABLES IN SCHEMA sales TO planwise_reader;
GRANT pg_read_all_data TO planwise_reader;

-- Safety nets inside the database, independent of PlanWise's own code.
ALTER ROLE planwise_reader SET default_transaction_read_only = on;
ALTER ROLE planwise_reader SET statement_timeout = '10s';
ALTER ROLE planwise_reader SET lock_timeout = '1s';
ALTER ROLE planwise_reader SET idle_in_transaction_session_timeout = '30s';
